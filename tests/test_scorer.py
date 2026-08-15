from backend.app.pipeline.scorer import _clamp, _parse_single_json_object, parse_llm_json
from backend.app.config import SettingsStore
from backend.app.pipeline.scorer import LLMScorer
from backend.app.pipeline.models import CandidateArticle
import httpx


class InMemoryCache:
    def __init__(self):
        self.data = {}

    def get(self, model, payload):
        key = self._key(model, payload)
        return self.data.get(key)

    def set(self, model, payload, response):
        self.data[self._key(model, payload)] = response

    @staticmethod
    def _key(model, payload):
        import json as _json

        return _json.dumps([model, payload.get("messages")], ensure_ascii=False, sort_keys=True)


def test_parse_llm_json_plain():
    parsed = parse_llm_json('{"results":[{"index":0,"relevance":0.8,"significance":0.9,"reason":"好"}]}')
    assert parsed[0]["index"] == 0


def test_parse_llm_json_fenced():
    parsed = parse_llm_json('```json\n{"results":[{"index":0,"relevance":0.7}]}\n```')
    assert parsed[0]["relevance"] == 0.7


def test_parse_llm_json_direct_list():
    parsed = parse_llm_json('[{"relevance":0.1,"significance":0.2}]')
    assert parsed[0]["index"] == 0


def test_clamp():
    assert _clamp("0.9") == 0.9
    assert _clamp("bad") == 0.5


def test_parse_single_json_object():
    assert _parse_single_json_object('{"title":"故事","summary":"概括"}') == {
        "title": "故事",
        "summary": "概括",
    }
    assert _parse_single_json_object('```json\n{"title":"A","summary":"B"}\n```') == {
        "title": "A",
        "summary": "B",
    }
    assert _parse_single_json_object('说明：\n{"title":"C","summary":"D"}') == {
        "title": "C",
        "summary": "D",
    }
    assert _parse_single_json_object("[1,2,3]") is None
    assert _parse_single_json_object("not json") is None
    assert _parse_single_json_object("") is None


def test_summarize_article_fallback(tmp_path):
    store = SettingsStore(tmp_path)
    settings = store.settings
    settings.llm.api_key = ""
    scorer = LLMScorer(settings)
    text = scorer.summarize_article(
        "AI 前沿",
        {"title": "测试文章", "summary": "这是摘要", "takeaway": "核心一句话", "content": "正文内容"},
    )
    assert "核心一句话" in text


def _candidate(url, title, topics, weights=None):
    return CandidateArticle(
        1,
        "测试源",
        url,
        f"hash-{url}",
        title,
        "摘要",
        "正文",
        f"fp-{url}",
        "2026-08-13T08:00:00+00:00",
        topics=topics,
        topic_weights=weights or {},
    )


def test_score_runs_per_topic_batches(tmp_path, monkeypatch):
    store = SettingsStore(tmp_path)
    settings = store.settings
    settings.llm.api_key = ""
    scorer = LLMScorer(settings)
    calls = []

    def fake_topic_batch(self, candidates, topic):
        calls.append(topic["name"])
        return [
            {"index": idx, "relevance": 0.9 - idx * 0.1, "significance": 0.8, "reason": topic["name"], "takeaway": "要点"}
            for idx in range(len(candidates))
        ]

    monkeypatch.setattr(LLMScorer, "_score_topic_batch", fake_topic_batch)
    items = [
        _candidate("https://x.com/1", "OpenAI 新模型", [1], {1: 3}),
        _candidate("https://x.com/2", "谷歌新硬件", [2], {2: 2}),
    ]
    topic_map = {
        1: {"id": 1, "name": "AI 前沿", "description": "AI", "keywords": "OpenAI"},
        2: {"id": 2, "name": "科技公司", "description": "公司", "keywords": "谷歌"},
    }
    scorer.score(items, topic_map=topic_map)
    assert set(calls) == {"AI 前沿", "科技公司"}
    assert items[0].topic_scores[1].reason == "AI 前沿"
    assert items[1].topic_scores[2].reason == "科技公司"


def test_fallback_scores_differ_per_topic(tmp_path):
    store = SettingsStore(tmp_path)
    settings = store.settings
    settings.llm.api_key = ""
    scorer = LLMScorer(settings)
    item = _candidate("https://x.com/1", "OpenAI 与谷歌发布新模型", [1, 2], {1: 3, 2: 1})
    topic_map = {
        1: {"id": 1, "name": "AI 前沿", "description": "AI", "keywords": "OpenAI,大模型"},
        2: {"id": 2, "name": "科技公司", "description": "公司", "keywords": "谷歌,硬件"},
    }
    scorer.score([item], topic_map=topic_map)
    assert item.topic_scores[1].score != item.topic_scores[2].score
    assert item.topic_scores[1].reason != item.topic_scores[2].reason


def test_llm_cache_hit_skips_request(tmp_path, monkeypatch):
    store = SettingsStore(tmp_path)
    settings = store.settings
    settings.llm.api_key = "sk-test"
    settings.llm.daily_call_limit = 100
    scorer = LLMScorer(settings)
    payload = {
        "model": "main",
        "messages": [{"role": "user", "content": "hello"}],
        "temperature": 0.2,
    }
    cache = InMemoryCache()
    cache.set("main", payload, "cached-content")
    scorer.cache = cache

    class BrokenClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            raise AssertionError("cache hit should not call the API")

    monkeypatch.setattr(httpx, "Client", BrokenClient)
    assert scorer._post_completions(payload) == "cached-content"


def test_llm_fallback_model_used_on_failure(tmp_path, monkeypatch):
    store = SettingsStore(tmp_path)
    settings = store.settings
    settings.llm.api_key = "sk-test"
    settings.llm.fallback_model = "backup-model"
    settings.llm.daily_call_limit = 100
    scorer = LLMScorer(settings)
    scorer.cache = InMemoryCache()
    calls = []

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "ok"}}]}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            calls.append(json["model"])
            if json["model"] != "backup-model":
                raise httpx.ConnectError("boom")
            return FakeResponse(json)

    monkeypatch.setattr(httpx, "Client", FakeClient)
    payload = {
        "model": "main",
        "messages": [{"role": "user", "content": "hi"}],
        "temperature": 0.2,
    }
    assert scorer._post_completions(payload) == "ok"
    assert calls == ["main", "backup-model"]
