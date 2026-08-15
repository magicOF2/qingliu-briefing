from __future__ import annotations

import hashlib
import re
import unicodedata
import urllib.parse
from difflib import SequenceMatcher

from ..db import Database
from .models import CandidateArticle

_URL_RE = re.compile(r"^(https?|ftp)://", re.IGNORECASE)
_WORD_RE = re.compile(r"[\w\u4e00-\u9fff]+", re.UNICODE)

OPINION_SOURCE_HINTS = (
    "simon willison",
    "ruanyifeng",
    "daring fireball",
    "stratechery",
    "bytebytego",
    "pycoder",
    "javascript weekly",
    "golang weekly",
    "this week in rust",
)


def canonicalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return url.lower()
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = parsed.path or "/"
    path = re.sub(r"/+$", "", path) or "/"
    query = parsed.query
    if query:
        params = []
        for key, value in urllib.parse.parse_qsl(query, keep_blank_values=True):
            if key.lower() in {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "spm", "from", "ref"}:
                continue
            params.append((key, value))
        query = urllib.parse.urlencode(params)
    return urllib.parse.urlunsplit((scheme, netloc, path, query, ""))


def url_hash(url: str) -> str:
    return hashlib.sha256(canonicalize_url(url).encode("utf-8")).hexdigest()


def normalize_title(title: str) -> str:
    value = unicodedata.normalize("NFKC", (title or "").lower())
    value = re.sub(r"[\s\-_—|:：,，。.!！?？]+", " ", value)
    return " ".join(value.split())


def title_similarity(left: str, right: str) -> float:
    a = normalize_title(left)
    b = normalize_title(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def content_fingerprint(content: str, chars: int = 120) -> str:
    value = normalize_title((content or "")[:chars])
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def deduplicate(candidates: list[CandidateArticle], db: Database) -> list[CandidateArticle]:
    """Three-layer dedup: URL -> title similarity -> content fingerprint."""
    known_urls: set[str] = set()
    known_content: set[str] = set()
    try:
        rows = db.query("SELECT url_hash, content_hash FROM articles WHERE status != 'discarded'")
        known_urls = {row["url_hash"] for row in rows}
        known_content = {row["content_hash"] for row in rows if row["content_hash"]}
    except Exception:
        pass

    kept: list[CandidateArticle] = []
    for item in candidates:
        if not item.source_names:
            item.source_names = [item.source_name]
            item.source_count = 1
        if item.url_hash in known_urls:
            continue
        if item.content_hash and item.content_hash in known_content:
            continue

        duplicate = False
        for existing in kept:
            same_source = item.source_name == existing.source_name
            title_threshold = 0.92 if same_source else 0.78
            title_match = title_similarity(item.title, existing.title) >= title_threshold
            content_match = _content_overlap(item.content, existing.content) >= 0.7
            if title_match or content_match:
                # Keep the candidate with more text / later date.
                duplicate = True
                merged_names = existing.source_names[:]
                if item.source_name not in merged_names:
                    merged_names.append(item.source_name)
                merged_topics = list(dict.fromkeys([*(existing.topics or []), *(item.topics or [])]))
                merged_weights = dict(existing.topic_weights or {})
                merged_weights.update(item.topic_weights or {})
                item.dedup_of = existing.dedup_of or existing.source_id
                if len(item.content or "") > len(existing.content or ""):
                    item.source_names = merged_names
                    item.source_count = len(merged_names)
                    item.topics = merged_topics
                    item.topic_weights = merged_weights
                    idx = kept.index(existing)
                    kept[idx] = item
                    known_urls.add(item.url_hash)
                    if item.content_hash:
                        known_content.add(item.content_hash)
                else:
                    existing.source_names = merged_names
                    existing.source_count = len(merged_names)
                    existing.topics = merged_topics
                    existing.topic_weights = merged_weights
                break
        if not duplicate:
            kept.append(item)
            item.source_count = len(item.source_names)
            item.confidence = _confidence_for(item)
            known_urls.add(item.url_hash)
            if item.content_hash:
                known_content.add(item.content_hash)
    for item in kept:
        item.source_count = len(item.source_names)
        item.confidence = _confidence_for(item)
    return kept


def _confidence_for(item: CandidateArticle) -> str:
    if item.source_count >= 3:
        return "verified"
    if item.source_count == 2:
        return "cross-referenced"
    name = (item.source_name or "").lower()
    if any(hint in name for hint in OPINION_SOURCE_HINTS):
        return "opinion"
    return "single-source"


def _content_overlap(left: str, right: str) -> float:
    a = normalize_title((left or "")[:200])
    b = normalize_title((right or "")[:200])
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()
