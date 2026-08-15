from backend.app.pipeline import source_suggest
from backend.app.pipeline.source_suggest import suggest_sources_for_topic


def test_suggest_returns_catalog_matches(db, settings):
    settings.settings.llm.api_key = ""
    topic = db.query_one("SELECT * FROM topics WHERE name='AI 前沿'")
    result = suggest_sources_for_topic(db, settings.settings, topic)
    assert result
    assert all(row["url"] for row in result)
    assert any(row.get("source_id") for row in result)
    assert any(row["name"] == "机器之心" and row["already_associated"] for row in result)


def test_suggest_filters_invalid_llm_candidates(db, settings, monkeypatch):
    settings.settings.llm.api_key = "sk-test"
    settings.settings.llm.daily_call_limit = 100
    monkeypatch.setattr(
        source_suggest,
        "_llm_candidates",
        lambda settings, topic: [
            {"name": "AI 测试源", "url": "https://example.com/feed", "reason": "test"},
            {"name": "坏源", "url": "https://example.com/broken", "reason": "bad"},
        ],
    )
    monkeypatch.setattr(
        source_suggest,
        "_validate_feed",
        lambda url, rsshub_url="", timeout=15.0: url.endswith("/feed"),
    )
    topic = db.query_one("SELECT * FROM topics WHERE name='AI 前沿'")
    result = suggest_sources_for_topic(db, settings.settings, topic)
    assert any(row["name"] == "AI 测试源" for row in result)
    assert not any(row["name"] == "坏源" for row in result)
