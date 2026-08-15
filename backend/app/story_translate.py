from __future__ import annotations

import json
from typing import Any

from .config import store
from .db import Database
from .pipeline.digest import generate_markdown
from .pipeline.scorer import LLMScorer


def _update_job(
    db: Database,
    job_id: int,
    *,
    status: str | None = None,
    progress: int | None = None,
    message: str = "",
) -> None:
    sets = []
    params: list[Any] = []
    if status is not None:
        sets.append("status=?")
        params.append(status)
    if progress is not None:
        sets.append("progress=?")
        params.append(progress)
    if message is not None:
        sets.append("message=?")
        params.append(message)
    if not sets:
        return
    params.append(job_id)
    db.execute(
        f"UPDATE background_jobs SET {', '.join(sets)} WHERE id=?",
        params,
    )


def translate_digests(
    db: Database,
    digest_id: int | None = None,
    job_id: int | None = None,
) -> list[dict[str, Any]]:
    """Regenerate bilingual story summaries for existing digests."""
    scorer = LLMScorer(store.settings)
    sql = (
        "SELECT d.*, COALESCE(t.name, '综合') AS topic_name "
        "FROM digests d LEFT JOIN topics t ON d.topic_id=t.id"
    )
    params: list[int] = []
    if digest_id:
        sql += " WHERE d.id=?"
        params = [digest_id]
    sql += " ORDER BY d.id"
    digests = db.query(sql, params)
    total = max(1, len(digests))
    done = 0
    if job_id:
        _update_job(db, job_id, status="running", progress=0, message="开始处理")
    processed: list[dict[str, Any]] = []
    for digest in digests:
        ids = json.loads(digest.get("article_ids") or "[]")
        done += 1
        if not ids or len(ids) > 30:
            processed.append(
                {
                    "digest_id": int(digest["id"]),
                    "articles": len(ids),
                    "skipped": True,
                }
            )
            if job_id:
                _update_job(
                    db,
                    job_id,
                    progress=int(done * 100 / total),
                    message=f"跳过简报 {digest['id']}",
                )
            continue
        placeholders = ",".join("?" for _ in ids)
        rows = db.query(
            "SELECT a.*, COALESCE(s.name, '未知') AS source_name "
            "FROM articles a LEFT JOIN sources s ON a.source_id=s.id "
            f"WHERE a.id IN ({placeholders})",
            ids,
        )
        articles = []
        for row in rows:
            row["source_names"] = json.loads(row.get("source_names") or "[]") or [row["source_name"]]
            articles.append(row)
        stories_zh = scorer.build_story_clusters(digest["topic_name"], articles, language="zh")
        stories_en = scorer.build_story_clusters(digest["topic_name"], articles, language="en")
        deep = json.loads(digest.get("deep_summaries") or "{}")
        content = generate_markdown(
            digest["topic_name"],
            articles,
            digest.get("overview") or "",
            deep,
            stories_zh,
            digest["date"],
        )
        db.execute(
            "UPDATE digests SET story_clusters=?, story_clusters_en=?, content_md=? WHERE id=?",
            (
                json.dumps(stories_zh, ensure_ascii=False),
                json.dumps(stories_en, ensure_ascii=False),
                content,
                int(digest["id"]),
            ),
        )
        processed.append(
            {
                "digest_id": int(digest["id"]),
                "articles": len(articles),
                "zh_stories": len(stories_zh),
                "en_stories": len(stories_en),
                "skipped": False,
            }
        )
        if job_id:
            _update_job(
                db,
                job_id,
                progress=int(done * 100 / total),
                message=f"已完成简报 {digest['id']}",
            )
    if job_id:
        _update_job(db, job_id, status="success", progress=100, message="全部完成")
    return processed
