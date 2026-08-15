from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .config import get_data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    weight INTEGER NOT NULL DEFAULT 1,
    rsshub_url TEXT NOT NULL DEFAULT '',
    etag TEXT NOT NULL DEFAULT '',
    last_modified TEXT NOT NULL DEFAULT '',
    last_fetch_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    keywords TEXT NOT NULL DEFAULT '',
    threshold REAL NOT NULL DEFAULT 0.5,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topic_sources (
    topic_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    weight INTEGER NOT NULL DEFAULT 1,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (topic_id, source_id),
    FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE CASCADE,
    FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER,
    url TEXT NOT NULL,
    url_hash TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    content_snippet TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL DEFAULT '',
    published_at TEXT,
    collected_at TEXT NOT NULL,
    topic_id INTEGER,
    relevance REAL NOT NULL DEFAULT 0,
    significance REAL NOT NULL DEFAULT 0,
    score REAL NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT '',
    takeaway TEXT NOT NULL DEFAULT '',
    source_count INTEGER NOT NULL DEFAULT 1,
    source_names TEXT NOT NULL DEFAULT '[]',
    confidence TEXT NOT NULL DEFAULT 'single-source',
    status TEXT NOT NULL DEFAULT 'candidate',
    dedup_of INTEGER,
    raw TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE SET NULL,
    FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_articles_topic_date ON articles(topic_id, collected_at);
CREATE INDEX IF NOT EXISTS idx_articles_hash ON articles(url_hash);

CREATE TABLE IF NOT EXISTS digests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    topic_id INTEGER,
    title TEXT NOT NULL,
    content_md TEXT NOT NULL,
    overview TEXT NOT NULL DEFAULT '',
    deep_summaries TEXT NOT NULL DEFAULT '{}',
    story_clusters TEXT NOT NULL DEFAULT '[]',
    story_clusters_en TEXT NOT NULL DEFAULT '[]',
    article_ids TEXT NOT NULL DEFAULT '[]',
    article_key TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'published',
    FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_digests_date ON digests(date);

CREATE TABLE IF NOT EXISTS read_state (
    article_id INTEGER PRIMARY KEY,
    state TEXT NOT NULL DEFAULT 'read',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (article_id) REFERENCES articles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS article_feedback (
    article_id INTEGER NOT NULL,
    feedback TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (article_id, feedback),
    FOREIGN KEY (article_id) REFERENCES articles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS favorites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_type TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(item_type, item_id)
);

CREATE TABLE IF NOT EXISTS source_stats (
    source_id INTEGER PRIMARY KEY,
    last_success_at TEXT NOT NULL DEFAULT '',
    last_error_at TEXT NOT NULL DEFAULT '',
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    total_success INTEGER NOT NULL DEFAULT 0,
    total_failures INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS background_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    progress INTEGER NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    duration_seconds REAL NOT NULL DEFAULT 0,
    collected INTEGER NOT NULL DEFAULT 0,
    candidates INTEGER NOT NULL DEFAULT 0,
    scored_candidates INTEGER NOT NULL DEFAULT 0,
    selected INTEGER NOT NULL DEFAULT 0,
    digests INTEGER NOT NULL DEFAULT 0,
    push_ok INTEGER NOT NULL DEFAULT 0,
    push_failed INTEGER NOT NULL DEFAULT 0,
    push_errors TEXT NOT NULL DEFAULT '[]',
    llm_calls INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'success',
    error TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class Database:
    def __init__(self, data_dir: Path | None = None):
        self.data_dir = data_dir or get_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "qingliu.db"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        self._ensure_column("articles", "takeaway", "TEXT NOT NULL DEFAULT ''")
        self._ensure_column("articles", "source_count", "INTEGER NOT NULL DEFAULT 1")
        self._ensure_column("articles", "source_names", "TEXT NOT NULL DEFAULT '[]'")
        self._ensure_column("articles", "confidence", "TEXT NOT NULL DEFAULT 'single-source'")
        self._ensure_column("articles", "full_text", "TEXT NOT NULL DEFAULT ''")
        self._ensure_column("sources", "etag", "TEXT NOT NULL DEFAULT ''")
        self._ensure_column("sources", "last_modified", "TEXT NOT NULL DEFAULT ''")
        self._ensure_column("sources", "last_fetch_at", "TEXT NOT NULL DEFAULT ''")
        self._ensure_column("digests", "overview", "TEXT NOT NULL DEFAULT ''")
        self._ensure_column("digests", "deep_summaries", "TEXT NOT NULL DEFAULT '{}'")
        self._ensure_column("digests", "story_clusters", "TEXT NOT NULL DEFAULT '[]'")
        self._ensure_column("digests", "story_clusters_en", "TEXT NOT NULL DEFAULT '[]'")
        self._ensure_column("digests", "article_key", "TEXT NOT NULL DEFAULT ''")
        self.migrate()
        self.prune_duplicate_digests()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _ensure_column(self, table: str, column: str, definition: str) -> None:
        columns = {row["name"] for row in self.query(f"PRAGMA table_info({table})")}
        if column not in columns:
            with self._lock:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                self._conn.commit()

    def article_key(self, article_ids: list[int]) -> str:
        """Content fingerprint for a digest based on the article URL set."""
        ids = [int(item) for item in (article_ids or [])]
        if not ids:
            return ""
        placeholders = ",".join("?" for _ in ids)
        rows = self.query(
            f"SELECT url_hash FROM articles WHERE id IN ({placeholders})",
            ids,
        )
        hashes = sorted({str(row["url_hash"]) for row in rows})
        if not hashes:
            return ""
        return hashlib.sha256("|".join(hashes).encode("utf-8")).hexdigest()

    def migrate(self) -> None:
        from importlib import import_module

        from .config import get_project_root

        migrations_dir = get_project_root() / "backend" / "migrations"
        if not migrations_dir.exists():
            return
        applied = {row["version"] for row in self.query("SELECT version FROM schema_migrations")}
        for path in sorted(migrations_dir.glob("*.py")):
            if path.name == "__init__.py":
                continue
            version = path.stem
            if version in applied:
                continue
            module = import_module(f"backend.migrations.{version}")
            module.upgrade(self)
            self.execute(
                "INSERT INTO schema_migrations(version,applied_at) VALUES (?,?)",
                (version, self._now()),
            )

    def prune_duplicate_digests(self) -> None:
        """Keep only the newest digest for identical topic/date/article sets."""
        with self._lock:
            rows = self.query(
                "SELECT id, topic_id, date, article_ids, article_key FROM digests ORDER BY date DESC, id DESC"
            )
            seen: dict[tuple[Any, Any, Any], int] = {}
            stale: list[int] = []
            for row in rows:
                try:
                    ids = [int(item) for item in json.loads(row.get("article_ids") or "[]")]
                except Exception:
                    ids = []
                content_key = str(row.get("article_key") or self.article_key(ids))
                key = (row.get("topic_id"), row.get("date"), content_key)
                if key in seen:
                    stale.append(int(row["id"]))
                else:
                    seen[key] = int(row["id"])
            for row_id in stale:
                self._conn.execute("DELETE FROM digests WHERE id=?", (row_id,))
            if stale:
                self._conn.commit()

    def _now(self) -> str:
        return time.strftime("%Y-%m-%d %H:%M:%S")

    def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            self._conn.commit()
            return cur.lastrowid or 0

    def executemany(self, sql: str, rows: Iterable[Iterable[Any]]) -> None:
        with self._lock:
            self._conn.executemany(sql, rows)
            self._conn.commit()

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            return [dict(row) for row in cur.fetchall()]

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def seed_defaults(self) -> None:
        now = self._now()
        topics = self.query("SELECT COUNT(*) AS c FROM topics")[0]["c"]
        if topics == 0:
            self.executemany(
                "INSERT INTO topics(name,description,keywords,threshold,enabled,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                [
                    ("AI 前沿", "大模型、AI 产品与研究进展", "AI,人工智能,大模型,LLM,GPT,Claude,Gemini,OpenAI,DeepSeek", 0.5, 1, now, now),
                    ("科技公司", "主流科技公司与硬件动态", "苹果,Apple,谷歌,Google,微软,Microsoft,英伟达,NVIDIA,特斯拉,Tesla,Meta,芯片", 0.5, 1, now, now),
                    ("财经市场", "宏观经济与金融市场", "美联储,央行,利率,通胀,A股,港股,美股,IPO,财报", 0.5, 1, now, now),
                    ("开源与开发者", "开源工具、编程语言与开发者生态", "开源,GitHub,Python,JavaScript,Rust,Go,开发者,编程", 0.5, 1, now, now),
                ],
            )

        sources = self.query("SELECT COUNT(*) AS c FROM sources")[0]["c"]
        if sources == 0:
            self.executemany(
                "INSERT INTO sources(name,url,category,enabled,weight,rsshub_url,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)",
                default_sources_rows(now),
            )

        associations = self.query("SELECT COUNT(*) AS c FROM topic_sources")[0]["c"]
        if associations == 0:
            topic_ids = {row["name"]: int(row["id"]) for row in self.query("SELECT id, name FROM topics")}
            source_ids = {row["name"]: int(row["id"]) for row in self.query("SELECT id, name FROM sources")}
            rows = []
            for topic_name, entries in DEFAULT_TOPIC_SOURCES.items():
                topic_id = topic_ids.get(topic_name)
                if not topic_id:
                    continue
                for source_name, weight in entries:
                    source_id = source_ids.get(source_name)
                    if not source_id:
                        continue
                    rows.append((topic_id, source_id, int(weight), 1, now, now))
            if rows:
                self.executemany(
                    "INSERT INTO topic_sources(topic_id,source_id,weight,enabled,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                    rows,
                )


DEFAULT_SOURCES: list[tuple[str, str, str, int, int]] = [
    ("少数派", "https://sspai.com/feed", "科技", 1, 2),
    ("36氪", "https://36kr.com/feed", "科技", 1, 2),
    ("虎嗅", "https://www.huxiu.com/rss/0.xml", "科技", 1, 2),
    ("爱范儿", "https://www.ifanr.com/feed", "科技", 1, 2),
    ("机器之心", "https://www.jiqizhixin.com/rss", "AI", 1, 3),
    ("量子位", "https://www.qbitai.com/feed", "AI", 1, 3),
    ("极客公园", "https://www.geekpark.net/rss", "科技", 1, 2),
    ("IT之家", "https://www.ithome.com/rss/", "科技", 1, 2),
    ("InfoQ 中文", "https://www.infoq.cn/feed", "开发者", 1, 2),
    ("阮一峰的网络日志", "https://www.ruanyifeng.com/blog/atom.xml", "开发者", 1, 2),
    ("Hacker News", "https://hnrss.org/frontpage", "科技", 1, 2),
    ("TechCrunch", "https://techcrunch.com/feed/", "科技", 1, 2),
    ("The Verge", "https://www.theverge.com/rss/index.xml", "科技", 1, 2),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index", "科技", 1, 2),
    ("Wired", "https://www.wired.com/feed/rss", "科技", 1, 2),
    ("ZDNet", "https://www.zdnet.com/news/rss.xml", "科技", 1, 2),
    ("Engadget", "https://www.engadget.com/rss.xml", "科技", 1, 2),
    ("CNET", "https://www.cnet.com/rss/news/", "科技", 1, 2),
    ("9to5Mac", "https://9to5mac.com/feed/", "科技", 1, 1),
    ("Daring Fireball", "https://daringfireball.net/feeds/main", "科技", 1, 1),
    ("CNBC Technology", "https://www.cnbc.com/id/19854910/device/rss/rss.html", "科技", 1, 2),
    ("MIT Technology Review", "https://www.technologyreview.com/feed/", "AI", 1, 2),
    ("Google AI Blog", "https://blog.google/technology/ai/rss/", "AI", 1, 3),
    ("OpenAI Blog", "https://openai.com/blog/rss.xml", "AI", 1, 3),
    ("DeepMind", "https://deepmind.google/blog/rss.xml", "AI", 1, 3),
    ("Hugging Face Blog", "https://huggingface.co/blog/feed.xml", "AI", 1, 3),
    ("NVIDIA Blog", "https://blogs.nvidia.com/feed/", "AI", 1, 3),
    ("MarkTechPost", "https://www.marktechpost.com/feed/", "AI", 1, 2),
    ("VentureBeat AI", "https://venturebeat.com/category/ai/feed/", "AI", 1, 2),
    ("Wired AI", "https://www.wired.com/feed/tag/ai/latest/rss", "AI", 1, 2),
    ("TLDR AI", "https://tldr.tech/api/rss/ai", "AI", 1, 3),
    ("The Rundown AI", "https://rss.beehiiv.com/feeds/2R3C6Bt5wj.xml", "AI", 1, 3),
    ("arXiv AI", "https://rss.arxiv.org/rss/cs.AI", "AI", 1, 1),
    ("Stratechery", "https://stratechery.com/feed/", "科技", 1, 2),
    ("GitHub Blog", "https://github.blog/feed/", "开发者", 1, 2),
    ("The GitHub Blog Changelog", "https://github.blog/changelog/feed/", "开发者", 1, 1),
    ("PyCoder's Weekly", "https://pycoders.com/feed", "开发者", 1, 2),
    ("JavaScript Weekly", "https://javascriptweekly.com/rss/", "开发者", 1, 2),
    ("Golang Weekly", "https://golangweekly.com/rss/", "开发者", 1, 2),
    ("This Week in Rust", "https://this-week-in-rust.org/atom.xml", "开发者", 1, 2),
    ("ByteByteGo", "https://blog.bytebytego.com/feed", "开发者", 1, 2),
    ("Product Hunt", "https://www.producthunt.com/feed", "产品", 1, 1),
    ("Simon Willison's Weblog", "https://simonwillison.net/atom/everything/", "开发者", 1, 2),
    ("FT Chinese", "https://www.ftchinese.com/rss/news", "财经", 1, 2),
    ("华尔街见闻", "https://wallstreetcn.com/rss.xml", "财经", 1, 2),
    ("MarketWatch Top Stories", "https://feeds.content.dowjones.io/public/rss/mw_topstories", "财经", 1, 2),
    ("Reuters Technology", "https://feeds.reuters.com/reuters/technologyNews", "科技", 1, 1),
    ]


DEFAULT_TOPIC_SOURCES: dict[str, list[tuple[str, int]]] = {
    "AI 前沿": [
        ("机器之心", 3), ("量子位", 3), ("OpenAI Blog", 3), ("Google AI Blog", 3),
        ("DeepMind", 3), ("Hugging Face Blog", 3), ("NVIDIA Blog", 3),
        ("TLDR AI", 3), ("The Rundown AI", 3), ("MarkTechPost", 2),
        ("VentureBeat AI", 2), ("Wired AI", 2), ("MIT Technology Review", 2),
        ("Simon Willison's Weblog", 2), ("arXiv AI", 1), ("36氪", 1), ("虎嗅", 1),
        ("极客公园", 1), ("TechCrunch", 1), ("The Verge", 1), ("Ars Technica", 1), ("Wired", 1),
    ],
    "科技公司": [
        ("少数派", 2), ("36氪", 2), ("虎嗅", 2), ("爱范儿", 2), ("极客公园", 2),
        ("IT之家", 2), ("TechCrunch", 2), ("The Verge", 2), ("Ars Technica", 2),
        ("Wired", 2), ("ZDNet", 2), ("Engadget", 2), ("CNET", 2),
        ("CNBC Technology", 2), ("Stratechery", 2), ("机器之心", 1), ("量子位", 1),
        ("OpenAI Blog", 1), ("Hacker News", 1), ("9to5Mac", 1), ("Daring Fireball", 1),
        ("Reuters Technology", 1),
    ],
    "财经市场": [
        ("FT Chinese", 2), ("华尔街见闻", 2), ("MarketWatch Top Stories", 2),
        ("CNBC Technology", 1), ("Reuters Technology", 1), ("Stratechery", 1),
        ("36氪", 1), ("虎嗅", 1), ("极客公园", 1),
    ],
    "开源与开发者": [
        ("InfoQ 中文", 2), ("阮一峰的网络日志", 2), ("GitHub Blog", 2),
        ("PyCoder's Weekly", 2), ("JavaScript Weekly", 2), ("Golang Weekly", 2),
        ("This Week in Rust", 2), ("ByteByteGo", 2), ("Simon Willison's Weblog", 2),
        ("Hacker News", 2), ("The GitHub Blog Changelog", 1), ("Product Hunt", 1),
        ("arXiv AI", 1), ("少数派", 1), ("IT之家", 1),
    ],
}


def default_sources_rows(now: str) -> list[tuple[Any, ...]]:
    return [(*row, "", now, now) for row in DEFAULT_SOURCES]


_db: Database | None = None


def get_db() -> Database:
    global _db
    if _db is None:
        _db = Database()
        _db.seed_defaults()
    return _db
