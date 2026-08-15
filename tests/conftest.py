from __future__ import annotations

import pytest

from backend.app.config import AppSettings, SettingsStore
from backend.app.db import Database
from backend.app.pipeline.models import RawArticle


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path)
    database.seed_defaults()
    yield database
    database.close()


def seed_test_source(db: Database) -> int:
    now = "2026-08-13 00:00:00"
    source_id = db.execute(
        "INSERT INTO sources(name,url,category,enabled,weight,rsshub_url,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("测试源", "https://example.com/feed", "测试", 1, 3, "", now, now),
    )
    for topic in db.query("SELECT id FROM topics"):
        db.execute(
            "INSERT INTO topic_sources(topic_id,source_id,weight,enabled,created_at,updated_at) VALUES (?,?,?,?,?,?)",
            (topic["id"], source_id, 3, 1, now, now),
        )
    return source_id


@pytest.fixture()
def test_source(db):
    return seed_test_source(db)


@pytest.fixture()
def settings(tmp_path):
    return SettingsStore(tmp_path)


def sample_raw(source_id: int = 1) -> list[RawArticle]:
    return [
        RawArticle(
            source_id=source_id,
            source_name="测试源",
            url="https://example.com/a?utm_source=x",
            title="OpenAI 发布新模型",
            summary="大模型产品进展显著",
            content="OpenAI 今天发布了新一代大模型。",
            published_at="2026-08-13T08:00:00+00:00",
        ),
        RawArticle(
            source_id=source_id,
            source_name="测试源",
            url="https://example.com/a",
            title="OpenAI 发布新模型",
            summary="重复文章",
            content="OpenAI 今天发布了新一代大模型。",
            published_at="2026-08-13T08:00:00+00:00",
        ),
        RawArticle(
            source_id=source_id,
            source_name="测试源",
            url="https://example.com/b",
            title="美联储宣布利率决定",
            summary="宏观经济新闻",
            content="美联储今天公布利率决议。",
            published_at="2026-08-13T08:00:00+00:00",
        ),
    ]
