from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

from ..db import Database
from .dedup import canonicalize_url, content_fingerprint, url_hash
from .models import CandidateArticle, RawArticle


def parse_keywords(value: str) -> list[str]:
    parts = [p.strip() for p in (value or "").replace("，", ",").split(",")]
    return [p for p in parts if p]


def matches_topic(text: str, topic: dict[str, Any]) -> bool:
    keywords = parse_keywords(topic.get("keywords") or "")
    if not keywords:
        return True
    lowered = (text or "").lower()
    for keyword in keywords:
        if keyword.startswith("regex:"):
            pattern = keyword[6:].strip()
            if not pattern:
                continue
            try:
                if re.search(pattern, text or "", re.IGNORECASE):
                    return True
            except re.error:
                continue
        elif keyword.lower() in lowered:
            return True
    return False


def age_decay(published_at: str | None) -> float:
    if not published_at:
        return 0.6
    try:
        dt = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except Exception:
        return 0.6
    age_hours = max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600)
    return 1.0 / (1.0 + age_hours / 24.0)


def prefilter(articles: list[RawArticle], db: Database) -> list[CandidateArticle]:
    topics = db.query("SELECT * FROM topics WHERE enabled=1 ORDER BY id")
    sources = {row["id"]: row for row in db.query("SELECT id, weight FROM sources")}
    links = db.query(
        """
        SELECT ts.topic_id, ts.source_id, ts.weight
        FROM topic_sources ts
        WHERE ts.enabled=1
        """
    )
    topic_source_ids: dict[int, set[int]] = {}
    topic_weights: dict[tuple[int, int], int] = {}
    for link in links:
        topic_id = int(link["topic_id"])
        source_id = int(link["source_id"])
        topic_source_ids.setdefault(topic_id, set()).add(source_id)
        topic_weights[(topic_id, source_id)] = int(link.get("weight") or 1)
    candidates: list[CandidateArticle] = []
    for raw in articles:
        if not raw.url or not raw.title:
            continue
        text = f"{raw.title}\n{raw.summary}\n{raw.content[:500]}"
        matched: list[int] = []
        if topics:
            for topic in topics:
                topic_id = int(topic["id"])
                if raw.source_id not in topic_source_ids.get(topic_id, set()):
                    continue
                if matches_topic(text, topic):
                    matched.append(topic_id)
            if not matched:
                continue
        else:
            matched = [0]

        source = sources.get(raw.source_id, {})
        matched_weights = [topic_weights.get((topic_id, raw.source_id), 1) for topic_id in matched]
        weight = max(matched_weights) if matched_weights else int(source.get("weight") or 1)
        decay = age_decay(raw.published_at)
        base_score = min(1.0, decay * (weight / 3.0))

        candidates.append(
            CandidateArticle(
                source_id=raw.source_id,
                source_name=raw.source_name,
                url=canonicalize_url(raw.url),
                url_hash=url_hash(raw.url),
                title=raw.title.strip(),
                summary=raw.summary.strip(),
                content=raw.content.strip(),
                content_hash=content_fingerprint(raw.content),
                published_at=raw.published_at,
                topics=matched,
                topic_weights={topic_id: topic_weights.get((topic_id, raw.source_id), 1) for topic_id in matched},
                score=round(base_score, 4),
                raw=raw.raw,
            )
        )
    return candidates
