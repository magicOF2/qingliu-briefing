from __future__ import annotations

import logging
import re
import urllib.parse
from typing import Any

import feedparser
import httpx

from ..config import AppSettings
from ..db import DEFAULT_SOURCES, DEFAULT_TOPIC_SOURCES, Database
from .dedup import canonicalize_url
from .filter import parse_keywords
from .scorer import LLMScorer, parse_llm_json
from .url_safety import validate_public_url

logger = logging.getLogger("qingliu.source_suggest")


def _catalog_rows(db: Database) -> list[dict[str, Any]]:
    rows = [dict(row) for row in db.query("SELECT id, name, url, category, weight FROM sources")]
    known = {str(row["url"]).strip().lower() for row in rows}
    for name, url, category, _enabled, weight in DEFAULT_SOURCES:
        key = url.strip().lower()
        if key not in known:
            rows.append({"id": None, "name": name, "url": url, "category": category, "weight": weight})
            known.add(key)
    return rows


def _catalog_match_score(topic: dict[str, Any], source: dict[str, Any]) -> float:
    haystack = " ".join(
        [
            str(source.get("name") or ""),
            str(source.get("category") or ""),
            str(source.get("url") or ""),
        ]
    ).lower()
    score = 0.0
    for keyword in parse_keywords(topic.get("keywords") or ""):
        plain = keyword[6:].strip() if keyword.startswith("regex:") else keyword
        if plain and plain.lower() in haystack:
            score += 2.0
    topic_text = (
        str(topic.get("name") or "") + " " + str(topic.get("description") or "")
    ).lower()
    source_name = str(source.get("name") or "").lower()
    category = str(source.get("category") or "").lower()
    if source_name and (source_name in topic_text or topic_text in source_name):
        score += 3.0
    if category and category in topic_text:
        score += 1.0
    return score


def _default_weight(topic: dict[str, Any], source: dict[str, Any]) -> int:
    mapped = DEFAULT_TOPIC_SOURCES.get(str(topic.get("name") or ""), [])
    for name, weight in mapped:
        if name == source.get("name"):
            return int(weight)
    return int(source.get("weight") or 1)


def _llm_candidates(settings: AppSettings, topic: dict[str, Any]) -> list[dict[str, Any]]:
    if not settings.llm.api_key:
        return []
    scorer = LLMScorer(settings)
    limit = settings.llm.daily_call_limit
    if not scorer.usage.can_call(limit):
        return []
    system = (
        "你是 RSS 源发现助手。根据主题输出最多 10 个相关 RSS/Atom 源或 RSSHub 路径。"
        '只输出 JSON：{"sources":[{"name":"源名称","url":"https://example.com/feed","reason":"为什么相关"}]}。'
        "URL 必须是可直接访问的 feed 地址；没有把握时给出 RSSHub 相对路径。"
    )
    user = (
        f"主题：{topic.get('name') or ''}\n"
        f"描述：{topic.get('description') or ''}\n"
        f"关键词：{topic.get('keywords') or ''}"
    )
    payload = {
        "model": settings.llm.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "max_tokens": 800,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {settings.llm.api_key}",
        "Content-Type": "application/json",
    }
    try:
        scorer.usage.increment(limit)
        with httpx.Client(timeout=settings.llm.timeout_seconds) as client:
            resp = client.post(scorer._chat_completions_url(), headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        content = data["choices"][0]["message"]["content"]
        parsed = parse_llm_json(content)
        results = []
        for entry in parsed:
            name = str(entry.get("name") or "").strip()
            url = str(entry.get("url") or "").strip()
            if name and url:
                results.append(
                    {
                        "name": name,
                        "url": url,
                        "reason": str(entry.get("reason") or "").strip(),
                    }
                )
        return results[:10]
    except Exception as exc:
        logger.warning("LLM 源推荐失败: %s", exc)
        return []


def _validate_feed(url: str, rsshub_url: str = "", timeout: float = 15.0) -> bool:
    raw_url = str(url or "").strip()
    if not raw_url:
        return False
    if not re.match(r"^https?://", raw_url, re.IGNORECASE):
        base = str(rsshub_url or "").strip()
        if not base:
            return False
        raw_url = f"{base.rstrip('/')}/{urllib.parse.quote(raw_url.lstrip('/'), safe='')}"
    try:
        validate_public_url(raw_url)
    except ValueError:
        return False
    headers = {"User-Agent": "QingliuBrief/0.3 (+https://github.com/magicOF2/qingliu-briefing)"}
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
            resp = client.get(raw_url)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.content)
        return bool(parsed.entries or parsed.feed.get("title"))
    except Exception:
        return False


def suggest_sources_for_topic(
    db: Database,
    settings: AppSettings,
    topic: dict[str, Any],
    limit: int = 20,
) -> list[dict[str, Any]]:
    topic_id = int(topic["id"])
    associated = {
        int(row["source_id"])
        for row in db.query("SELECT source_id FROM topic_sources WHERE topic_id=?", (topic_id,))
    }
    catalog_matches = []
    for row in _catalog_rows(db):
        score = _catalog_match_score(topic, row)
        if score <= 0:
            continue
        source_id = row.get("id")
        catalog_matches.append(
            {
                "source_id": source_id,
                "name": row["name"],
                "url": row["url"],
                "weight": _default_weight(topic, row),
                "reason": f"内置目录匹配（得分 {score:.1f}）",
                "already_associated": bool(source_id and int(source_id) in associated),
            }
        )
    catalog_matches.sort(key=lambda item: (item["reason"] != "", item["name"]), reverse=True)

    llm_matches = []
    seen_urls = {canonicalize_url(item["url"]) for item in catalog_matches}
    for entry in _llm_candidates(settings, topic):
        url = str(entry.get("url") or "").strip()
        if not _validate_feed(url, settings.rsshub_url):
            continue
        key = canonicalize_url(url)
        if key in seen_urls:
            continue
        seen_urls.add(key)
        llm_matches.append(
            {
                "source_id": None,
                "name": entry.get("name") or url,
                "url": url,
                "weight": 1,
                "reason": entry.get("reason") or "LLM 推荐，已通过 feed 验证",
                "already_associated": False,
            }
        )

    return (catalog_matches + llm_matches)[: max(1, int(limit))]
