from __future__ import annotations

import re
from typing import Any

from .dedup import normalize_title, title_similarity


GENERIC_TOKENS = {
    "ai",
    "app",
    "apps",
    "best",
    "for",
    "gpt",
    "how",
    "launch",
    "launches",
    "llm",
    "new",
    "news",
    "of",
    "report",
    "review",
    "the",
    "top",
    "what",
    "why",
    "with",
}


def _story_tokens(title: str) -> set[str]:
    text = (title or "").lower()
    tokens = set(re.findall(r"[a-z0-9][a-z0-9.\-+]*", text))
    return {token for token in tokens if len(token) >= 2} - GENERIC_TOKENS


def _story_score(left: dict[str, Any], right: dict[str, Any]) -> float:
    if left.get("id") == right.get("id"):
        return 1.0
    ratio = title_similarity(str(left.get("title") or ""), str(right.get("title") or ""))
    left_tokens = _story_tokens(str(left.get("title") or ""))
    right_tokens = _story_tokens(str(right.get("title") or ""))
    union = left_tokens | right_tokens
    if not union:
        return ratio
    common = left_tokens & right_tokens
    token_score = len(common) / len(union)
    if len(common) < 2 or token_score < 0.25:
        return ratio
    return max(ratio, 0.6 * ratio + 0.4 * token_score)


def cluster_articles(
    articles: list[dict[str, Any]],
    threshold: float = 0.36,
) -> list[dict[str, Any]]:
    """Group articles that report the same news event into story clusters."""
    clusters: list[dict[str, Any]] = []
    for article in articles:
        best_cluster = None
        best_score = 0.0
        for cluster in clusters:
            score = _story_score(article, cluster["representative"])
            if score > best_score:
                best_cluster = cluster
                best_score = score
        if best_cluster is not None and best_score >= threshold:
            best_cluster["articles"].append(article)
            if (article.get("score") or 0) > (best_cluster["representative"].get("score") or 0):
                best_cluster["representative"] = article
        else:
            clusters.append({"representative": article, "articles": [article]})
    return clusters


def _source_names(members: list[dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for member in members:
        for name in [member.get("source_name"), *list(member.get("source_names") or [])]:
            if name and str(name) not in names:
                names.append(str(name))
    return names


def unique_source_names(members: list[dict[str, Any]]) -> list[str]:
    return _source_names(members)


def _fallback_story_summary(members: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for member in members:
        text = str(member.get("takeaway") or member.get("summary") or "").strip()
        text = re.sub(r"\s+", " ", text)
        if text and text not in parts:
            parts.append(text[:120])
        if len(parts) >= 3:
            break
    if parts:
        return "；".join(parts)
    return str(members[0].get("title") or "暂无标题")


def fallback_story_clusters(clusters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, cluster in enumerate(clusters):
        members = cluster["articles"]
        representative = cluster["representative"]
        names = _source_names(members)
        result.append(
            {
                "story_id": index,
                "story_title": str(representative.get("title") or "未命名话题")[:120],
                "summary": _fallback_story_summary(members),
                "article_ids": [int(member["id"]) for member in members],
                "representative_id": int(representative["id"]),
                "source_names": names,
                "source_count": len(names),
            }
        )
    return result


def top_story_clusters(
    clusters: list[dict[str, Any]],
    max_stories: int,
) -> list[dict[str, Any]]:
    """Sort clusters by representative score and keep the top ones.

    Members of dropped clusters are merged into the closest kept cluster so no
    article is lost; every kept cluster then gets a dedicated AI summary.
    """
    if max_stories <= 0:
        return []
    if len(clusters) <= max_stories:
        return clusters
    ranked = sorted(
        clusters,
        key=lambda cluster: float(cluster["representative"].get("score") or 0),
        reverse=True,
    )
    kept = ranked[:max_stories]
    dropped: list[dict[str, Any]] = ranked[max_stories:]
    for cluster in dropped:
        members = list(cluster["articles"])
        best_kept = None
        best_score = 0.0
        for target in kept:
            score = _story_score(members[0], target["representative"])
            if score > best_score:
                best_kept = target
                best_score = score
        if best_kept is not None:
            best_kept["articles"].extend(members)
            if best_kept["representative"].get("score", 0) < members[0].get("score", 0):
                best_kept["representative"] = members[0]
        else:
            kept.append(cluster)
    return kept
