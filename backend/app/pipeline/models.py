from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class PerTopicScore:
    relevance: float = 0.0
    significance: float = 0.0
    score: float = 0.0
    reason: str = ""
    takeaway: str = ""


@dataclass
class RawArticle:
    source_id: int
    source_name: str
    url: str
    title: str
    summary: str = ""
    content: str = ""
    published_at: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class CandidateArticle:
    source_id: int
    source_name: str
    url: str
    url_hash: str
    title: str
    summary: str
    content: str
    content_hash: str
    published_at: str
    topics: list[int] = field(default_factory=list)
    topic_weights: dict[int, int] = field(default_factory=dict)
    topic_scores: dict[int, PerTopicScore] = field(default_factory=dict)
    relevance: float = 0.0
    significance: float = 0.0
    score: float = 0.0
    reason: str = ""
    takeaway: str = ""
    source_count: int = 1
    source_names: list[str] = field(default_factory=list)
    confidence: str = "single-source"
    dedup_of: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)
