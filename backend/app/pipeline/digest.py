from __future__ import annotations

import json
import time
from datetime import date
from typing import Any

from ..db import Database


def article_markdown(article: dict[str, Any]) -> str:
    title = article.get("title") or "无标题"
    link = article.get("url") or ""
    summary = (article.get("summary") or "").strip()
    reason = (article.get("reason") or "").strip()
    takeaway = (article.get("takeaway") or article.get("summary") or "").strip()
    score = article.get("score", 0)
    source_count = int(article.get("source_count") or 1)
    source_names = article.get("source_names") or []
    header = f"### [{title}]({link})" if link else f"### {title}"
    lines = [header, ""]
    lines.append(f"- 来源：{article.get('source_name') or '未知'} | 分数：{score:.2f}")
    confidence_label = {
        "verified": "多源证实",
        "cross-referenced": "交叉参考",
        "single-source": "单源首发",
        "opinion": "观点分享",
    }.get(article.get("confidence"), "")
    if confidence_label:
        lines.append(f"- 可信度：{confidence_label}")
    if source_count > 1 and source_names:
        lines.append(f"- 多源验证：{source_count} 个来源（{'、'.join(str(n) for n in source_names[:5])}）")
    if reason:
        lines.append(f"- 推荐理由：{reason}")
    if takeaway and takeaway != (article.get("summary") or "").strip():
        lines.append(f"- 核心摘要：{takeaway}")
    if summary:
        lines.append(f"- 摘要：{summary}")
    lines.append("")
    return "\n".join(lines)


def generate_markdown(
    topic_name: str,
    articles: list[dict[str, Any]],
    overview: str = "",
    deep_summaries: dict[str, str] | None = None,
    story_clusters: list[dict[str, Any]] | None = None,
    generated_date: str | None = None,
) -> str:
    deep_summaries = deep_summaries or {}
    story_clusters = story_clusters or []
    today = generated_date or date.today().isoformat()
    lines = [f"# {topic_name} · 清流简报", "", f"> 生成日期：{today}，共 {len(articles)} 篇", ""]
    if overview:
        lines.extend(["## 今日速览", "", overview, ""])
    if not articles:
        lines.append("今日暂无符合阈值的资讯。")
        return "\n".join(lines)
    if story_clusters:
        lines.extend(["## 话题解读", ""])
        for story in story_clusters:
            story_title = str(story.get("story_title") or "未命名话题")
            lines.extend([f"### {story_title}", "", str(story.get("summary") or ""), ""])
            source_names = story.get("source_names") or []
            if source_names:
                lines.append(f"- 来源：{'、'.join(str(name) for name in source_names)}")
                lines.append("")
            member_ids = {int(item) for item in story.get("article_ids") or []}
            members = [article for article in articles if int(article["id"]) in member_ids]
            lines.append("相关原文：")
            for member in members:
                link = member.get("url") or ""
                title = member.get("title") or "无标题"
                lines.append(f"- [{title}]({link})" if link else f"- {title}")
            lines.append("")
        lines.extend(["## 原文列表", ""])
    for article in articles:
        lines.append(article_markdown(article))
        deep = deep_summaries.get(str(article.get("id")), "")
        if deep:
            lines.append("**要点**")
            lines.append(deep)
            lines.append("")
    lines.append("---")
    lines.append("由「清流简报」自动生成。")
    return "\n".join(lines)


def create_digest(
    db: Database,
    topic_id: int | None,
    topic_name: str,
    articles: list[dict[str, Any]],
    overview: str = "",
    deep_summaries: dict[str, str] | None = None,
    story_clusters: list[dict[str, Any]] | None = None,
    story_clusters_en: list[dict[str, Any]] | None = None,
) -> int:
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    today = date.today().isoformat()
    deep_summaries = deep_summaries or {}
    story_clusters = story_clusters or []
    story_clusters_en = story_clusters_en or []
    content = generate_markdown(topic_name, articles, overview, deep_summaries, story_clusters)
    ids_list = [int(a["id"]) for a in articles]
    ids = json.dumps(ids_list, ensure_ascii=False)
    deep_json = json.dumps(deep_summaries, ensure_ascii=False)
    story_json = json.dumps(story_clusters, ensure_ascii=False)
    story_json_en = json.dumps(story_clusters_en, ensure_ascii=False)
    article_key = db.article_key(ids_list)
    return db.execute(
        "INSERT INTO digests(date,topic_id,title,content_md,overview,deep_summaries,story_clusters,story_clusters_en,article_ids,article_key,created_at,status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (today, topic_id, f"{topic_name} · {today}", content, overview, deep_json, story_json, story_json_en, ids, article_key, now, "published"),
    )


def upsert_digest(
    db: Database,
    topic_id: int | None,
    topic_name: str,
    articles: list[dict[str, Any]],
    overview: str = "",
    deep_summaries: dict[str, str] | None = None,
    story_clusters: list[dict[str, Any]] | None = None,
    story_clusters_en: list[dict[str, Any]] | None = None,
) -> tuple[int, bool]:
    """Insert a digest version, or replace today's identical one in place."""
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    today = date.today().isoformat()
    deep_summaries = deep_summaries or {}
    story_clusters = story_clusters or []
    story_clusters_en = story_clusters_en or []
    content = generate_markdown(topic_name, articles, overview, deep_summaries, story_clusters)
    ids_list = [int(a["id"]) for a in articles]
    ids = json.dumps(ids_list, ensure_ascii=False)
    deep_json = json.dumps(deep_summaries, ensure_ascii=False)
    story_json = json.dumps(story_clusters, ensure_ascii=False)
    story_json_en = json.dumps(story_clusters_en, ensure_ascii=False)
    article_key = db.article_key(ids_list)

    if topic_id is None:
        existing = db.query_one(
            "SELECT id, article_ids, article_key FROM digests WHERE topic_id IS NULL AND date=? ORDER BY id DESC LIMIT 1",
            (today,),
        )
    else:
        existing = db.query_one(
            "SELECT id, article_ids, article_key FROM digests WHERE topic_id=? AND date=? ORDER BY id DESC LIMIT 1",
            (topic_id, today),
        )
    if existing:
        try:
            existing_ids = [int(item) for item in json.loads(existing["article_ids"] or "[]")]
        except Exception:
            existing_ids = []
        existing_key = str(existing.get("article_key") or "")
        if existing_ids == ids_list or (existing_key and existing_key == article_key):
            db.execute(
                "UPDATE digests SET title=?, content_md=?, overview=?, deep_summaries=?, story_clusters=?, story_clusters_en=?, article_ids=?, article_key=?, created_at=?, status='published' WHERE id=?",
                (f"{topic_name} · {today}", content, overview, deep_json, story_json, story_json_en, ids, article_key, now, int(existing["id"])),
            )
            return int(existing["id"]), False

    digest_id = create_digest(db, topic_id, topic_name, articles, overview, deep_summaries, story_clusters, story_clusters_en)
    return digest_id, True
