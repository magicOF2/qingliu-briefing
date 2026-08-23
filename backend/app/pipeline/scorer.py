from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from ..config import AppSettings, get_data_dir, store
from .filter import age_decay, parse_keywords
from .models import PerTopicScore

logger = logging.getLogger("qingliu.scorer")

# LLMCache / LLMUsageTracker 都以 JSON 文件为存储，管线与翻译任务可能在
# 不同线程同时读写，进程内共享一把锁避免读-改-写互相覆盖。
_json_store_lock = threading.Lock()


class LLMUsageTracker:
    def __init__(self, data_dir: Path | None = None):
        self.path = (data_dir or get_data_dir()) / "llm_usage.json"

    def _read(self) -> dict[str, Any]:
        with _json_store_lock:
            if self.path.exists():
                try:
                    return json.loads(self.path.read_text(encoding="utf-8"))
                except Exception:
                    pass
            return {}

    def _write(self, data: dict[str, Any]) -> None:
        with _json_store_lock:
            self._write_locked(data)

    def _write_locked(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def snapshot(self) -> dict[str, Any]:
        data = self._read()
        today = date.today().isoformat()
        return {"date": today, "count": int(data.get("count", 0)), "limit": int(data.get("limit", 0))}

    def can_call(self, limit: int) -> bool:
        data = self._read()
        today = date.today().isoformat()
        if data.get("date") != today:
            return limit > 0
        return int(data.get("count", 0)) < limit

    def increment(self, limit: int) -> None:
        today = date.today().isoformat()
        with _json_store_lock:
            data = {}
            if self.path.exists():
                try:
                    data = json.loads(self.path.read_text(encoding="utf-8"))
                except Exception:
                    data = {}
            if data.get("date") != today:
                data = {"date": today, "count": 0}
            data["count"] = int(data.get("count", 0)) + 1
            data["limit"] = limit
            self._write_locked(data)


class LLMCache:
    def __init__(self, data_dir: Path | None = None):
        self.path = (data_dir or get_data_dir()) / "llm_cache.json"

    def _read(self) -> dict[str, Any]:
        with _json_store_lock:
            if self.path.exists():
                try:
                    return json.loads(self.path.read_text(encoding="utf-8"))
                except Exception:
                    pass
            return {}

    def _write(self, data: dict[str, Any]) -> None:
        with _json_store_lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _key(model: str, payload: dict[str, Any]) -> str:
        canonical = json.dumps(
            {
                "model": model,
                "messages": payload.get("messages"),
                "temperature": payload.get("temperature"),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def get(self, model: str, payload: dict[str, Any]) -> str | None:
        entry = self._read().get(self._key(model, payload))
        return str(entry["response"]) if entry else None

    def set(self, model: str, payload: dict[str, Any], response: str) -> None:
        with _json_store_lock:
            data = self._read()
            data[self._key(model, payload)] = {
                "model": model,
                "response": response,
                "created_at": date.today().isoformat(),
            }
            if len(data) > 5000:
                data = dict(list(data.items())[-4000:])
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_llm_json(content: str) -> list[dict[str, Any]]:
    text = (content or "").strip()
    if not text:
        return []
    # Strip markdown fences if present.
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        # Find the first JSON array/object as a fallback.
        start = min([i for i in (text.find("["), text.find("{")) if i >= 0], default=-1)
        if start < 0:
            return []
        for end in range(len(text), start, -1):
            try:
                parsed = json.loads(text[start:end])
                break
            except json.JSONDecodeError:
                continue
        else:
            return []
    if isinstance(parsed, dict):
        results = parsed.get(
            "results",
            parsed.get("articles", parsed.get("sources", parsed.get("stories", []))),
        )
        return results if isinstance(results, list) else []
    if isinstance(parsed, list):
        # Support direct array of objects.
        first = parsed[0] if parsed else {}
        if isinstance(first, dict) and ("index" not in first and "relevance" in first):
            return [{"index": idx, **item} for idx, item in enumerate(parsed)]
        return parsed
    return []


def _clamp(value: Any, low: float = 0.0, high: float = 1.0) -> float:
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return 0.5


def _topic_keyword_hits(topic: dict[str, Any], item: Any) -> int:
    keywords = parse_keywords(topic.get("keywords") or "")
    if not keywords:
        return 0
    text = f"{item.title}\n{item.summary}\n{item.content[:500]}"
    lowered = text.lower()
    hits = 0
    for keyword in keywords:
        if keyword.startswith("regex:"):
            pattern = keyword[6:].strip()
            if not pattern:
                continue
            try:
                if re.search(pattern, text, re.IGNORECASE):
                    hits += 1
            except re.error:
                continue
        elif keyword.lower() in lowered:
            hits += 1
    return hits


class LLMScorer:
    def __init__(self, settings: AppSettings | None = None):
        self.settings = settings or store.settings
        self.usage = LLMUsageTracker()
        self.cache = LLMCache()

    def _post_completions(self, payload: dict[str, Any]) -> str:
        model = str(payload.get("model") or self.settings.llm.model)
        cached = self.cache.get(model, payload)
        if cached is not None:
            return cached
        limit = self.settings.llm.daily_call_limit
        headers = {
            "Authorization": f"Bearer {self.settings.llm.api_key}",
            "Content-Type": "application/json",
        }
        self.usage.increment(limit)
        try:
            with httpx.Client(timeout=self.settings.llm.timeout_seconds) as client:
                resp = client.post(self._chat_completions_url(), headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
            content = data["choices"][0]["message"]["content"]
            self.cache.set(model, payload, content)
            return content
        except Exception:
            fallback_model = str(self.settings.llm.fallback_model or "").strip()
            if not fallback_model or fallback_model == model:
                raise
            fallback_payload = {**payload, "model": fallback_model}
            cached = self.cache.get(fallback_model, fallback_payload)
            if cached is not None:
                return cached
            self.usage.increment(limit)
            with httpx.Client(timeout=self.settings.llm.timeout_seconds) as client:
                resp = client.post(
                    self._chat_completions_url(),
                    headers=headers,
                    json=fallback_payload,
                )
                resp.raise_for_status()
                data = resp.json()
            content = data["choices"][0]["message"]["content"]
            self.cache.set(fallback_model, fallback_payload, content)
            return content

    @staticmethod
    def _quality_ok(content: str | None) -> bool:
        text = (content or "").strip()
        return 20 <= len(text) <= 4000

    def _score_topic_batch(
        self,
        candidates: list[Any],
        topic: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Score one batch against one topic in a single LLM call."""
        limit = self.settings.llm.daily_call_limit
        if not self.settings.llm.api_key or not self.usage.can_call(limit):
            return self._fallback_topic_batch(candidates, topic)
        topic_name = str(topic.get("name") or "综合")
        system = (
            f"你是专业财经科技资讯编辑。当前主题是「{topic_name}」，判断每篇文章对当前主题是否值得阅读，"
            "并给出可在简报中直接使用的一句话摘要。为每篇文章输出 JSON："
            '{"results":[{"index":0,"relevance":0.0-1.0,"significance":0.0-1.0,'
            '"reason":"不超过25字，解释为什么对当前主题值得关注","takeaway":"不超过50字，概括文章核心信息"}]}。'
            "relevance 表示文章与当前主题的匹配程度，significance 表示对当前主题的重要性和时效性。只输出 JSON。"
        )
        topic_ctx = ""
        if self.settings.llm.score_topic_context:
            description = str(topic.get("description") or "").strip()
            keywords = str(topic.get("keywords") or "").strip()
            if description or keywords:
                topic_ctx = f"主题描述：{description}；主题关键词：{keywords}"
        items = []
        for idx, item in enumerate(candidates):
            content = ""
            if self.settings.llm.score_include_content:
                content = (item.content or "")[:500]
            text = f"{idx}. {item.title}（来源：{item.source_name}）\n{item.summary[:300]}"
            if content:
                text += f"\n{content}"
            items.append(text.strip())
        user = f"请为当前主题「{topic_name}」下的以下文章打分（JSON 数组中的 index 必须与编号一致）：\n"
        if topic_ctx:
            user += f"{topic_ctx}\n"
        user += "\n".join(items)
        payload = {
            "model": self.settings.llm.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.settings.llm.temperature,
            "max_tokens": self.settings.llm.max_tokens,
            "response_format": {"type": "json_object"},
        }

        try:
            content = self._post_completions(payload)
            parsed = parse_llm_json(content)
            if parsed:
                return parsed
        except Exception as exc:
            if not self.settings.llm.fallback_enabled:
                raise
            logger.warning("LLM 调用失败，使用关键词回退: %s", exc)
        return self._fallback_topic_batch(candidates, topic)

    def score(
        self,
        candidates: list[Any],
        batch_size: int = 5,
        topic_map: dict[int, dict[str, Any]] | None = None,
    ) -> list[Any]:
        if not candidates:
            return candidates
        topics_to_score: dict[int, dict[str, Any]] = topic_map or {
            0: {"id": 0, "name": "综合", "description": "", "keywords": ""}
        }
        results: dict[tuple[int, int], dict[str, Any]] = {}
        for topic_id, topic in topics_to_score.items():
            tid = int(topic_id)
            topic_items = [
                (idx, item)
                for idx, item in enumerate(candidates)
                if tid in (item.topics or [])
            ]
            if not topic_items:
                continue
            for start in range(0, len(topic_items), batch_size):
                batch = topic_items[start : start + batch_size]
                scores = self._score_topic_batch([item for _, item in batch], topic)
                for score in scores:
                    try:
                        index = int(score.get("index", -1))
                    except (TypeError, ValueError):
                        continue
                    if 0 <= index < len(batch):
                        results[(batch[index][0], tid)] = score

        for idx, item in enumerate(candidates):
            for tid in (item.topics or []):
                score_data = results.get((idx, tid), {})
                relevance = _clamp(score_data.get("relevance"), 0, 1)
                significance = _clamp(score_data.get("significance"), 0, 1)
                reason = str(score_data.get("reason") or "")[:500]
                takeaway = str(score_data.get("takeaway") or "").strip()[:500]
                if not takeaway:
                    takeaway = _fallback_takeaway(item)
                item.topic_scores[tid] = PerTopicScore(
                    relevance=relevance,
                    significance=significance,
                    score=round(0.6 * relevance + 0.4 * significance, 4),
                    reason=reason,
                    takeaway=takeaway,
                )
            if item.topic_scores:
                best = max(item.topic_scores.values(), key=lambda entry: entry.score)
                item.relevance = best.relevance
                item.significance = best.significance
                item.score = best.score
                item.reason = best.reason
                item.takeaway = best.takeaway
        return candidates

    def _fallback_topic_batch(
        self,
        candidates: list[Any],
        topic: dict[str, Any],
    ) -> list[dict[str, Any]]:
        topic_name = str(topic.get("name") or "综合")
        topic_id = int(topic.get("id") or 0)
        results: list[dict[str, Any]] = []
        for idx, item in enumerate(candidates):
            weights = getattr(item, "topic_weights", {}) or {}
            weight = int(weights.get(topic_id, 1))
            hits = _topic_keyword_hits(topic, item)
            decay = age_decay(item.published_at)
            relevance = _clamp(0.35 + 0.12 * hits + 0.15 * (weight / 3.0) + 0.2 * decay, 0.1, 0.95)
            significance = _clamp(0.35 + 0.15 * decay + 0.2 * (weight / 3.0) + 0.05 * hits, 0.1, 0.9)
            results.append(
                {
                    "index": idx,
                    "relevance": round(relevance, 3),
                    "significance": round(significance, 3),
                    "reason": f"「{topic_name}」命中 {hits} 个关键词，来源权重 {weight}",
                    "takeaway": _fallback_takeaway(item),
                }
            )
        return results

    def summarize_topic(self, topic_name: str, articles: list[dict[str, Any]]) -> str:
        """Generate a brief digest overview for a topic; falls back gracefully."""
        if not articles:
            return ""
        fallback = _topic_fallback(topic_name, articles)
        if not self.settings.llm.api_key or not self.usage.can_call(self.settings.llm.daily_call_limit):
            return fallback
        items = "\n".join(
            f"{idx + 1}. {a['title']}｜{a.get('takeaway') or a.get('summary') or ''}"
            for idx, a in enumerate(articles[:20])
        )
        if self.settings.appearance.language == "en":
            system = (
                "You are a news briefing editor. Based on the titles and one-line summaries, "
                "write a 120-200 word 'Today's Overview' in English that captures the 3-5 most "
                "important signals or trends and what readers should prioritize. Output only the "
                "body text, with no heading or list."
            )
        else:
            system = (
                "你是资讯简报编辑。根据以下标题和一句话摘要，写一段 120-200 字的「今日速览」，"
                "概括本期最重要的 3-5 个信号或趋势，并指出值得读者优先关注的内容。只输出正文，不要标题或列表。"
            )
        user = f"主题：{topic_name}\n{items}"
        payload = {
            "model": self.settings.llm.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.3,
            "max_tokens": 500,
        }
        try:
            content = self._post_completions(payload).strip()
            if not self._quality_ok(content):
                return fallback
            return content[:1200] or fallback
        except Exception as exc:
            logger.warning("LLM 生成今日速览失败，使用回退摘要: %s", exc)
            return fallback

    def summarize_article(self, topic_name: str, article: dict[str, Any]) -> str:
        """Generate key points for one article; falls back to takeaway/summary."""
        fallback = _article_fallback(article)
        if not self.settings.llm.api_key or not self.usage.can_call(self.settings.llm.daily_call_limit):
            return fallback
        title = article.get("title") or "无标题"
        summary = (article.get("summary") or "")[:500]
        content = (article.get("content") or article.get("content_snippet") or "")[:1200]
        system = (
            "你是资深科技编辑。针对单篇文章提炼 2-4 条核心要点，"
            "要求：每条不超过 40 字，突出关键事实、影响和值得读者关注的原因。"
            "只输出要点正文，每条一行，以「-」开头，不要标题。"
        )
        user = f"主题：{topic_name}\n标题：{title}\n摘要：{summary}\n正文节选：{content}"
        payload = {
            "model": self.settings.llm.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.3,
            "max_tokens": 400,
        }
        try:
            content = self._post_completions(payload).strip()
            if not self._quality_ok(content):
                return fallback
            return content[:1200] or fallback
        except Exception as exc:
            logger.warning("LLM 生成单篇要点失败，使用回退摘要: %s", exc)
            return fallback

    def build_story_clusters(
        self,
        topic_name: str,
        articles: list[dict[str, Any]],
        language: str | None = None,
        max_stories: int | None = None,
    ) -> list[dict[str, Any]]:
        """Group same-event coverage into stories; every story gets a detailed AI summary.

        Pipeline: rule-based clustering -> cap at ``max_stories`` (top by score) ->
        one LLM call per cluster producing an easy title + a 100-200 word summary
        in the requested language. Falls back to rule-based summaries on failure.
        """
        from .stories import (
            cluster_articles,
            fallback_story_clusters,
            top_story_clusters,
        )

        if not articles:
            return []
        language = language or self.settings.appearance.language
        limit = max_stories or self.settings.digest.max_stories_per_digest
        clusters = cluster_articles(articles)
        clusters = top_story_clusters(clusters, limit)
        if not clusters:
            return []
        fallback = fallback_story_clusters(clusters)
        if not self.settings.llm.api_key or not self.usage.can_call(self.settings.llm.daily_call_limit):
            return fallback
        stories: list[dict[str, Any]] = []
        for index, cluster in enumerate(clusters):
            story = self._llm_story_summary(topic_name, cluster, language)
            if story is None:
                story = fallback_story_clusters([cluster])[0]
            story["story_id"] = index
            stories.append(story)
        return stories

    def _llm_story_summary(
        self,
        topic_name: str,
        cluster: dict[str, Any],
        language: str | None = None,
    ) -> dict[str, Any] | None:
        """One LLM call per story cluster: concise title + 100-200 word summary."""
        from .stories import unique_source_names

        language = language or self.settings.appearance.language
        members = list(cluster["articles"])
        if not members:
            return None
        items = "\n".join(
            f"{idx + 1}. {article['title']}｜{article.get('takeaway') or article.get('summary') or ''}"
            for idx, article in enumerate(members[:8])
        )
        if language == "en":
            system = (
                "You are a senior news editor. The following articles cover one news story. "
                "Write a concise, easy-to-understand story title (not a verbatim article title) "
                "and a 100-200 word English summary covering core facts, key data and perspectives. "
                'Output JSON: {"title":"story title","summary":"100-200 word English summary"}. '
                "Do not include reasoning; output only JSON."
            )
        else:
            system = (
                "你是资深资讯编辑。下面几篇文章报道的是同一个新闻事件/话题。"
                "请写一个简洁易懂的中文故事标题（不要直接使用文章原标题），"
                "并写一段 100-200 字的中文详细概括，覆盖核心事实、关键数据与多方视角。"
                '输出 JSON：{"title":"故事标题","summary":"100-200字中文详细概括"}。'
                "不要输出思考过程，只输出 JSON。"
            )
        user = f"主题：{topic_name}\n报道列表：\n{items}"
        payload = {
            "model": self.settings.llm.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.2,
            "max_tokens": 1000,
            "response_format": {"type": "json_object"},
        }
        try:
            content = self._post_completions(payload)
            if not self._quality_ok(content):
                return None
            raw = _parse_single_json_object(content)
            if not isinstance(raw, dict):
                return None
        except Exception as exc:
            logger.warning("LLM 生成话题概括失败，使用回退摘要: %s", exc)
            return None
        names = unique_source_names(members)
        return {
            "story_title": str(raw.get("title") or members[0].get("title") or "未命名话题").strip()[:120],
            "summary": str(raw.get("summary") or "").strip()[:1200],
            "article_ids": [int(member["id"]) for member in members],
            "representative_id": int(
                max(members, key=lambda member: member.get("score") or 0)["id"]
            ),
            "source_names": names,
            "source_count": len(names),
        }

    def _chat_completions_url(self) -> str:
        base_url = self.settings.llm.base_url.rstrip("/")
        if base_url.endswith("/chat/completions"):
            return base_url
        if base_url.endswith("/v1"):
            return base_url + "/chat/completions"
        return base_url + "/v1/chat/completions"


def _fallback_takeaway(item: Any) -> str:
    text = (item.summary or item.title or "").strip()
    if not text:
        return "暂无摘要"
    text = re.sub(r"\s+", " ", text)
    return text[:80]


def _parse_single_json_object(content: str) -> dict[str, Any] | None:
    """Parse a single JSON object (optionally fenced) into a dict, or None."""
    text = (content or "").strip()
    if not text:
        return None
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        # Try the longest brace-balanced substring as a fallback.
        start = text.find("{")
        if start < 0:
            return None
        for end in range(len(text), start, -1):
            try:
                parsed = json.loads(text[start:end])
                break
            except json.JSONDecodeError:
                continue
        else:
            return None
    return parsed if isinstance(parsed, dict) else None


def _topic_fallback(topic_name: str, articles: list[dict[str, Any]]) -> str:
    top_titles = [a["title"] for a in articles[:5]]
    if not top_titles:
        return f"今日「{topic_name}」暂无值得优先关注的资讯。"
    joined = "；".join(top_titles)
    return f"今日「{topic_name}」值得优先关注：{joined}。"


def _article_fallback(article: dict[str, Any]) -> str:
    text = (article.get("takeaway") or article.get("summary") or "").strip()
    if not text:
        return f"- {article.get('title') or '无标题'}"
    text = re.sub(r"\s+", " ", text)
    return f"- {text[:120]}"
