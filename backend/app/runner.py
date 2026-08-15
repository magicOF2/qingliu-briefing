from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

from .config import AppSettings, store
from .db import Database
from .pipeline.collector import Collector
from .pipeline.dedup import deduplicate
from .pipeline.digest import upsert_digest
from .pipeline.filter import prefilter
from .pipeline.models import CandidateArticle
from .pipeline.scorer import LLMScorer
from .push import PushMessage, get_channel

logger = logging.getLogger("qingliu.pipeline")


class PipelineLock:
    """Best-effort cross-process lock so two app instances cannot run at once."""

    STALE_SECONDS = 30 * 60

    def __init__(self, db: Database):
        self.path = db.data_dir / "pipeline.lock"
        self.token = f"{os.getpid()}:{time.time()}"

    def acquire(self) -> bool:
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, self.token.encode("utf-8"))
            os.close(fd)
            return True
        except FileExistsError:
            pass
        try:
            age = time.time() - self.path.stat().st_mtime
        except OSError:
            age = 0
        if age > self.STALE_SECONDS:
            try:
                self.path.unlink()
                return self.acquire()
            except OSError:
                pass
        return False

    def release(self) -> None:
        try:
            if self.path.exists():
                self.path.unlink()
        except OSError:
            pass


def _insert_article(
    db: Database,
    item: CandidateArticle,
    topic_id: int | None,
    status: str,
    topic_score: Any | None = None,
) -> int:
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    relevance = topic_score.relevance if topic_score is not None else item.relevance
    significance = topic_score.significance if topic_score is not None else item.significance
    score = topic_score.score if topic_score is not None else item.score
    reason = topic_score.reason if topic_score is not None else item.reason
    takeaway = topic_score.takeaway if topic_score is not None else item.takeaway
    return db.execute(
        """
        INSERT INTO articles
        (source_id,url,url_hash,title,summary,content_snippet,content_hash,published_at,collected_at,topic_id,
         relevance,significance,score,reason,takeaway,source_count,source_names,confidence,status,dedup_of,raw)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            item.source_id,
            item.url,
            item.url_hash,
            item.title,
            item.summary[:1200],
            item.content[:1200],
            item.content_hash,
            item.published_at,
            now,
            topic_id,
            relevance,
            significance,
            score,
            reason,
            takeaway,
            item.source_count,
            json.dumps(item.source_names, ensure_ascii=False),
            item.confidence,
            status,
            item.dedup_of,
            json.dumps(item.raw, ensure_ascii=False),
        ),
    )


def _prelimit_candidates(
    candidates: list[CandidateArticle],
    topic_map: dict[int, dict[str, Any]],
    keep_per_topic: int,
) -> list[CandidateArticle]:
    if keep_per_topic <= 0 or not topic_map:
        return candidates
    keep_indexes: set[int] = set()
    for topic_id in topic_map:
        matched = [
            (index, item)
            for index, item in enumerate(candidates)
            if topic_id in (item.topics or [])
        ]
        matched.sort(key=lambda pair: pair[1].score, reverse=True)
        for index, _item in matched[:keep_per_topic]:
            keep_indexes.add(index)
    if not keep_indexes:
        return candidates
    return [item for index, item in enumerate(candidates) if index in keep_indexes]


def _select_for_digest(
    articles: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    articles = sorted(articles, key=lambda a: a.get("score", 0), reverse=True)
    source_cap = max(1, int(limit * 0.3))
    counts: dict[str, int] = {}
    result: list[dict[str, Any]] = []
    for article in articles:
        source = str(article.get("source_name") or "未知")
        if counts.get(source, 0) >= source_cap:
            continue
        result.append(article)
        counts[source] = counts.get(source, 0) + 1
        if len(result) >= limit:
            break
    return result


def _digest_input_limit(settings: AppSettings) -> int:
    """每主题送入简报生成的文章上限。

    话题模式需要更多素材支撑聚类（约为话题数的 3 倍），
    文章模式即展示上限本身。
    """
    if settings.digest.display_mode == "topic":
        return settings.digest.max_stories_per_digest * 3
    return settings.digest.max_articles_per_digest


def _load_disliked(db: Database) -> dict[str, set[int]]:
    rows = db.query(
        """
        SELECT DISTINCT a.source_id, a.topic_id
        FROM article_feedback f
        JOIN articles a ON a.id = f.article_id
        WHERE f.feedback = 'dislike' AND a.source_id IS NOT NULL
        """
    )
    source_ids: set[int] = set()
    topic_ids: set[int] = set()
    for row in rows:
        if row.get("source_id"):
            source_ids.add(int(row["source_id"]))
        if row.get("topic_id"):
            topic_ids.add(int(row["topic_id"]))
    return {"source_ids": source_ids, "topic_ids": topic_ids}


def _skipped_stats(reason: str) -> dict[str, Any]:
    return {
        "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "collected": 0,
        "candidates": 0,
        "scored_candidates": 0,
        "selected": 0,
        "digests": 0,
        "push_results": [],
        "llm_usage": {},
        "skipped": True,
        "reason": reason,
    }


def run_pipeline(
    db: Database,
    settings: AppSettings | None = None,
    collect: bool = True,
    push: bool = True,
    sources: list[dict[str, Any]] | None = None,
    raw_articles: list[Any] | None = None,
) -> dict[str, Any]:
    lock = PipelineLock(db)
    if not lock.acquire():
        logger.info("pipeline skipped: another run is already active")
        return _skipped_stats("另一个简报任务正在运行，本次已跳过")
    try:
        return _run_pipeline_impl(db, settings, collect, push, sources, raw_articles)
    finally:
        lock.release()


def _run_pipeline_impl(
    db: Database,
    settings: AppSettings | None = None,
    collect: bool = True,
    push: bool = True,
    sources: list[dict[str, Any]] | None = None,
    raw_articles: list[Any] | None = None,
) -> dict[str, Any]:
    settings = settings or store.settings
    started = time.time()
    logger.info("pipeline started: collect=%s push=%s", collect, push)
    stats: dict[str, Any] = {
        "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "collected": 0,
        "candidates": 0,
        "scored_candidates": 0,
        "selected": 0,
        "digests": 0,
        "push_results": [],
        "llm_usage": {},
    }

    raw_articles = raw_articles if raw_articles is not None else []
    if collect and not raw_articles:
        collector = Collector(db, settings)
        raw_articles = collector.collect(sources)
    stats["collected"] = len(raw_articles)

    candidates = prefilter(raw_articles, db)
    candidates = deduplicate(candidates, db)
    stats["candidates"] = len(candidates)

    topics = db.query("SELECT * FROM topics WHERE enabled=1 ORDER BY id")
    topic_map = {int(t["id"]): t for t in topics}
    keep_per_topic = max(30, _digest_input_limit(settings) * 2)
    candidates = _prelimit_candidates(candidates, topic_map, keep_per_topic)
    stats["scored_candidates"] = len(candidates)

    disliked = _load_disliked(db)
    stats["disliked_sources"] = len(disliked["source_ids"])
    stats["disliked_topics"] = len(disliked["topic_ids"])

    scorer = LLMScorer(settings)
    scorer.score(candidates, topic_map=topic_map)
    stats["llm_usage"] = scorer.usage.snapshot()

    for item in candidates:
        if item.source_id in disliked["source_ids"] or any(
            topic_id in disliked["topic_ids"] for topic_id in (item.topics or [])
        ):
            for topic_score in item.topic_scores.values():
                if item.source_id in disliked["source_ids"]:
                    topic_score.score = round(topic_score.score * 0.5, 4)
                if item.topics and any(
                    topic_id in disliked["topic_ids"] for topic_id in item.topics
                ):
                    topic_score.score = round(topic_score.score * 0.6, 4)
            if item.topic_scores:
                best = max(item.topic_scores.values(), key=lambda score: score.score)
                item.score = best.score
                item.relevance = best.relevance
                item.significance = best.significance
                item.reason = best.reason
                item.takeaway = best.takeaway

    selected_by_topic: dict[int | None, list[dict[str, Any]]] = {}
    for item in candidates:
        matched = item.topics if item.topics else ([0] if not topics else [])
        for topic_id in matched:
            actual_topic_id = topic_id if topic_id else None
            topic = topic_map.get(actual_topic_id) if actual_topic_id else None
            threshold = float(topic.get("threshold", 0.5)) if topic else 0.5
            topic_score = item.topic_scores.get(topic_id)
            topic_score_value = topic_score.score if topic_score is not None else item.score
            status = "selected" if topic_score_value >= threshold else "candidate"
            row_id = _insert_article(db, item, actual_topic_id, status, topic_score)
            if status == "selected":
                stats["selected"] += 1
                row = {
                    "id": row_id,
                    "source_name": item.source_name,
                    "url": item.url,
                    "title": item.title,
                    "summary": item.summary,
                    "reason": topic_score.reason if topic_score is not None else item.reason,
                    "takeaway": topic_score.takeaway if topic_score is not None else item.takeaway,
                    "content": item.content[:1200],
                    "source_count": item.source_count,
                    "source_names": list(item.source_names),
                    "confidence": item.confidence,
                    "score": topic_score_value,
                    "published_at": item.published_at,
                }
                selected_by_topic.setdefault(actual_topic_id, []).append(row)

    push_results: list[dict[str, Any]] = []
    if not topics:
        topics_display = [{"id": None, "name": "综合"}]
    else:
        topics_display = [{"id": t["id"], "name": t["name"]} for t in topics]
    digest_settings = settings.digest
    story_mode = digest_settings.display_mode == "topic"
    for topic in topics_display:
        tid = topic.get("id")
        articles = _select_for_digest(
            selected_by_topic.get(tid, []),
            _digest_input_limit(settings),
        )
        if not articles:
            continue
        overview = scorer.summarize_topic(topic["name"], articles)
        deep_summaries: dict[str, str] = {}
        story_clusters: list[dict[str, Any]] = []
        story_clusters_en: list[dict[str, Any]] = []
        if story_mode:
            # 话题模式：每个话题都有 AI 生成的中文标题与详细中文概括（zh/en 双版本）
            story_clusters = scorer.build_story_clusters(
                topic["name"], articles, language="zh", max_stories=digest_settings.max_stories_per_digest
            )
            story_clusters_en = scorer.build_story_clusters(
                topic["name"], articles, language="en", max_stories=digest_settings.max_stories_per_digest
            )
        else:
            # 文章模式：传统列表 + 重点解读
            if digest_settings.deep_summary_enabled and digest_settings.deep_summary_count > 0:
                top_articles = sorted(articles, key=lambda a: a.get("score", 0), reverse=True)[
                    : digest_settings.deep_summary_count
                ]
                for article in top_articles:
                    deep_summaries[str(article["id"])] = scorer.summarize_article(topic["name"], article)
        digest_id, _created = upsert_digest(
            db,
            tid,
            topic["name"],
            articles,
            overview,
            deep_summaries,
            story_clusters,
            story_clusters_en,
        )
        stats["digests"] += 1
        if push and settings.push.enabled:
            message = _digest_message(topic["name"], articles, digest_id, settings)
            for channel_name in ("ntfy", "feishu", "email"):
                channel = get_channel(channel_name)
                if channel and _channel_configured(channel_name, settings):
                    try:
                        result = channel.send(settings.push, message)
                    except Exception as exc:
                        result = {"channel": channel_name, "ok": False, "error": str(exc)}
                    push_results.append(result)
    stats["push_results"] = push_results
    stats["duration_seconds"] = round(time.time() - started, 2)
    _record_pipeline_run(db, stats)
    logger.info(
        "pipeline finished: collected=%s candidates=%s selected=%s digests=%s duration=%s",
        stats["collected"],
        stats["candidates"],
        stats["selected"],
        stats["digests"],
        stats["duration_seconds"],
    )
    return stats


def _record_pipeline_run(db: Database, stats: dict[str, Any]) -> None:
    """把一次管线运行写入 pipeline_runs 表，供状态看板展示。"""
    try:
        push_ok = sum(1 for item in stats.get("push_results", []) if item.get("ok"))
        push_failed = len(stats.get("push_results", [])) - push_ok
        push_errors = [
            {"channel": item.get("channel"), "error": item.get("error")}
            for item in stats.get("push_results", [])
            if not item.get("ok")
        ]
        llm_usage = stats.get("llm_usage") or {}
        db.execute(
            """
            INSERT INTO pipeline_runs
            (started_at,duration_seconds,collected,candidates,scored_candidates,selected,digests,
             push_ok,push_failed,push_errors,llm_calls,status,error)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                str(stats.get("started_at") or time.strftime("%Y-%m-%d %H:%M:%S")),
                float(stats.get("duration_seconds") or 0),
                int(stats.get("collected") or 0),
                int(stats.get("candidates") or 0),
                int(stats.get("scored_candidates") or 0),
                int(stats.get("selected") or 0),
                int(stats.get("digests") or 0),
                push_ok,
                push_failed,
                json.dumps(push_errors, ensure_ascii=False),
                int(llm_usage.get("count") or 0),
                "skipped" if stats.get("skipped") else "success",
                str(stats.get("reason") or ""),
            ),
        )
    except Exception as exc:
        logger.warning("记录管线运行失败: %s", exc)


def _digest_message(topic_name: str, articles: list[dict[str, Any]], digest_id: int, settings: AppSettings | None = None) -> PushMessage:
    top = articles[:5]
    body_lines = [f"{a['title']}（{a.get('score', 0):.2f}）" for a in top]
    if len(articles) > 5:
        body_lines.append(f"…等 {len(articles)} 篇")
    link = f"/digest/{digest_id}"
    if settings:
        base = (settings.push.public_base_url or "").rstrip("/")
        if base:
            link = f"{base}/digest/{digest_id}"
    return PushMessage(title=f"清流简报 · {topic_name}", body="\n".join(body_lines), link=link)


def _channel_configured(name: str, settings: AppSettings) -> bool:
    if name == "ntfy":
        return bool(settings.push.ntfy_topic)
    if name == "feishu":
        return bool(
            settings.push.feishu_app_id
            and settings.push.feishu_app_secret
            and settings.push.feishu_recipient
        )
    if name == "email":
        return bool(
            settings.push.email_enabled
            and settings.push.smtp_host
            and settings.push.email_from
            and settings.push.email_to
        )
    return False
