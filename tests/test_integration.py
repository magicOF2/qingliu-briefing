from backend.app.config import AppSettings, SettingsStore
from backend.app.db import Database
from backend.app.pipeline.models import RawArticle
from backend.app.runner import run_pipeline
from tests.conftest import sample_raw, seed_test_source
import json


def test_pipeline_end_to_end_with_fallback(tmp_path):
    store = SettingsStore(tmp_path)
    db = Database(tmp_path)
    db.seed_defaults()
    assert len(db.query("SELECT id FROM sources")) >= 40
    source_id = seed_test_source(db)
    settings = store.settings
    settings.llm.api_key = ""
    store.save(settings)
    result = run_pipeline(db, settings, collect=False, push=False, raw_articles=sample_raw(source_id))
    assert result["collected"] == 3
    assert result["candidates"] >= 2
    assert result["selected"] >= 1
    assert result["digests"] >= 1
    articles = db.query("SELECT * FROM articles")
    assert articles
    assert any(a.get("takeaway") for a in articles)
    digests = db.query("SELECT * FROM digests")
    assert digests
    assert any(d.get("overview") for d in digests)
    assert any(json.loads(d.get("story_clusters") or "[]") for d in digests)


def test_pipeline_stores_independent_topic_scores(tmp_path):
    store = SettingsStore(tmp_path)
    db = Database(tmp_path)
    db.seed_defaults()
    source_id = seed_test_source(db)
    settings = store.settings
    settings.llm.api_key = ""
    store.save(settings)
    raw = RawArticle(
        source_id=source_id,
        source_name="测试源",
        url="https://example.com/ai-company",
        title="OpenAI 与谷歌发布新模型",
        summary="AI 与科技公司动态",
        content="OpenAI 和谷歌今天各自发布了新模型。",
        published_at="2026-08-13T08:00:00+00:00",
    )
    result = run_pipeline(db, settings, collect=False, push=False, raw_articles=[raw])
    assert result["selected"] >= 2
    rows = db.query(
        "SELECT topic_id, score, reason FROM articles WHERE title=? ORDER BY topic_id",
        ("OpenAI 与谷歌发布新模型",),
    )
    assert len(rows) == 2
    assert rows[0]["topic_id"] != rows[1]["topic_id"]
    assert rows[0]["score"] != rows[1]["score"]
    assert rows[0]["reason"] != rows[1]["reason"]
