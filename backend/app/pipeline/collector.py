from __future__ import annotations

import calendar
import hashlib
import logging
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any

import feedparser
import httpx

from ..config import AppSettings, store
from ..db import Database
from .models import RawArticle
from .url_safety import validate_public_url

logger = logging.getLogger("qingliu.collector")


def record_source_success(db: Database, source_id: int) -> None:
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        "INSERT INTO source_stats(source_id,last_success_at,consecutive_failures,total_success,total_failures) "
        "VALUES (?,?,0,1,0) "
        "ON CONFLICT(source_id) DO UPDATE SET last_success_at=excluded.last_success_at, "
        "consecutive_failures=0, total_success=total_success+1",
        (source_id, now),
    )


def record_source_failure(db: Database, source_id: int, error: str) -> None:
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        "INSERT INTO source_stats(source_id,last_error_at,consecutive_failures,total_success,total_failures,last_error) "
        "VALUES (?,?,1,0,1,?) "
        "ON CONFLICT(source_id) DO UPDATE SET last_error_at=excluded.last_error_at, "
        "consecutive_failures=consecutive_failures+1, total_failures=total_failures+1, "
        "last_error=excluded.last_error",
        (source_id, now, str(error)[:500]),
    )
    row = db.query_one(
        "SELECT consecutive_failures FROM source_stats WHERE source_id=?",
        (source_id,),
    )
    if row and int(row["consecutive_failures"]) >= 3:
        db.execute(
            "UPDATE sources SET enabled=0, updated_at=? WHERE id=?",
            (now, source_id),
        )


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def strip_html(value: str) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(value or "")
    except Exception:
        return value or ""
    return " ".join(" ".join(parser.parts).split())


def parse_feed_date(entry: Any) -> str:
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        value = getattr(entry, attr, None)
        if value:
            try:
                return datetime(*value[:6], tzinfo=timezone.utc).isoformat()
            except Exception:
                pass
    for attr in ("published", "updated"):
        value = getattr(entry, attr, None)
        if value:
            try:
                return parsedate_to_datetime(value).astimezone(timezone.utc).isoformat()
            except Exception:
                pass
    return datetime.now(timezone.utc).isoformat()


class DomainRateLimiter:
    """Limits requests per domain to 2 requests in 5 seconds."""

    def __init__(self, max_requests: int = 2, window_seconds: float = 5.0):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._global_lock = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._timestamps: dict[str, list[float]] = {}

    def _lock_for(self, domain: str) -> threading.Lock:
        with self._global_lock:
            return self._locks.setdefault(domain, threading.Lock())

    def wait(self, domain: str) -> None:
        lock = self._lock_for(domain)
        with lock:
            now = time.monotonic()
            stamps = [t for t in self._timestamps.get(domain, []) if now - t < self.window_seconds]
            if len(stamps) >= self.max_requests:
                wait_for = self.window_seconds - (now - stamps[0]) + 0.05
                time.sleep(max(0, wait_for))
                now = time.monotonic()
                stamps = [t for t in stamps if now - t < self.window_seconds]
            stamps.append(now)
            self._timestamps[domain] = stamps


class Collector:
    def __init__(self, db: Database, settings: AppSettings | None = None, timeout: float = 20.0):
        self.db = db
        self.settings = settings or store.settings
        self.timeout = timeout
        self.rate_limiter = DomainRateLimiter()

    def collect(self, sources: list[dict[str, Any]] | None = None) -> list[RawArticle]:
        rows = sources if sources is not None else self._enabled_sources()
        articles: list[RawArticle] = []
        workers = min(8, len(rows) or 1)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(self._collect_one, row): row for row in rows}
            for future in as_completed(futures):
                row = futures[future]
                try:
                    articles.extend(future.result())
                    record_source_success(self.db, int(row["id"]))
                except Exception as exc:
                    # One bad feed should not abort the whole run.
                    logger.warning("collector failed %s: %s", row.get("name"), exc)
                    record_source_failure(self.db, int(row["id"]), str(exc))
        return articles

    def _enabled_sources(self) -> list[dict[str, Any]]:
        has_topics = self.db.query("SELECT COUNT(*) AS c FROM topics")[0]["c"] > 0
        if not has_topics:
            return self.db.query("SELECT * FROM sources WHERE enabled=1 ORDER BY id")
        return self.db.query(
            """
            SELECT DISTINCT s.*
            FROM sources s
            JOIN topic_sources ts ON ts.source_id = s.id
            WHERE s.enabled=1 AND ts.enabled=1
            ORDER BY s.id
            """
        )

    def _collect_one(self, source: dict[str, Any]) -> list[RawArticle]:
        url = self._effective_url(source)
        validate_public_url(url)
        domain = urllib.parse.urlparse(url).netloc or "unknown"
        self.rate_limiter.wait(domain)
        headers = {"User-Agent": "QingliuBrief/1.0 (+https://github.com/yourname/qingliu)"}
        if source.get("etag"):
            headers["If-None-Match"] = str(source["etag"])
        if source.get("last_modified"):
            headers["If-Modified-Since"] = str(source["last_modified"])
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with httpx.Client(timeout=self.timeout, follow_redirects=True, headers=headers) as client:
            resp = client.get(url)
            if resp.status_code == 304:
                self.db.execute(
                    "UPDATE sources SET last_fetch_at=? WHERE id=?",
                    (now, int(source["id"])),
                )
                return []
            resp.raise_for_status()
            parsed = feedparser.parse(resp.content)
        self.db.execute(
            "UPDATE sources SET etag=?, last_modified=?, last_fetch_at=? WHERE id=?",
            (
                str(resp.headers.get("ETag") or source.get("etag") or ""),
                str(resp.headers.get("Last-Modified") or source.get("last_modified") or ""),
                now,
                int(source["id"]),
            ),
        )
        if getattr(parsed, "bozo", False) and not parsed.entries:
            raise RuntimeError(f"feed 解析失败: {getattr(parsed, 'bozo_exception', 'unknown')}")
        result: list[RawArticle] = []
        for entry in parsed.entries[:80]:
            link = entry.get("link") or ""
            title = strip_html(entry.get("title") or "")
            if not link or not title:
                continue
            summary = strip_html(entry.get("summary") or entry.get("description") or "")
            content_parts: list[str] = []
            for item in entry.get("content", []) or []:
                value = item.get("value")
                if isinstance(value, str):
                    content_parts.append(value)
            content = strip_html(" ".join(content_parts)) if content_parts else summary
            if not content:
                content = summary
            result.append(
                RawArticle(
                    source_id=int(source["id"]),
                    source_name=str(source.get("name") or "未命名源"),
                    url=link.strip(),
                    title=title,
                    summary=summary,
                    content=content,
                    published_at=parse_feed_date(entry),
                    raw={"source": source.get("name"), "feed": url},
                )
            )
        return result

    def _effective_url(self, source: dict[str, Any]) -> str:
        base = self.settings.rsshub_url.strip()
        configured = str(source.get("rsshub_url") or "").strip()
        base = configured or base
        url = str(source["url"]).strip()
        if base:
            return f"{base.rstrip('/')}/{urllib.parse.quote(url, safe='')}"
        return url
