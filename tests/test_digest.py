from backend.app.pipeline.digest import upsert_digest


def _article(article_id: int) -> dict:
    return {
        "id": article_id,
        "title": f"测试文章 {article_id}",
        "url": f"https://example.com/{article_id}",
        "summary": "摘要",
        "reason": "值得关注",
        "takeaway": "核心要点",
        "score": 0.85,
        "source_name": "测试源",
        "source_count": 1,
        "source_names": ["测试源"],
        "confidence": "single-source",
    }


def test_upsert_digest_replaces_identical_same_day_version(db):
    digest_id, created = upsert_digest(db, 1, "AI 前沿", [_article(1)], "第一版速览", {})
    assert created is True

    second_id, second_created = upsert_digest(db, 1, "AI 前沿", [_article(1)], "第二版速览", {})
    assert second_id == digest_id
    assert second_created is False

    row = db.query_one("SELECT overview, content_md FROM digests WHERE id=?", (digest_id,))
    assert row["overview"] == "第二版速览"
    assert "第二版速览" in row["content_md"]


def test_upsert_digest_creates_version_when_articles_change(db):
    first_id, _ = upsert_digest(db, 1, "AI 前沿", [_article(1)], "第一版", {})
    second_id, created = upsert_digest(db, 1, "AI 前沿", [_article(1), _article(2)], "第二版", {})
    assert created is True
    assert second_id != first_id


def test_prune_duplicate_digests_keeps_newest(db):
    db.execute(
        "INSERT INTO digests(date,topic_id,title,content_md,overview,deep_summaries,article_ids,created_at,status) VALUES (?,?,?,?,?,?,?,?,?)",
        ("2026-08-14", 1, "旧版本", "旧内容", "旧速览", "{}", "[1]", "2026-08-14 10:00:00", "published"),
    )
    db.execute(
        "INSERT INTO digests(date,topic_id,title,content_md,overview,deep_summaries,article_ids,created_at,status) VALUES (?,?,?,?,?,?,?,?,?)",
        ("2026-08-14", 1, "新版本", "新内容", "新速览", "{}", "[1]", "2026-08-14 11:00:00", "published"),
    )
    db.prune_duplicate_digests()
    rows = db.query("SELECT title FROM digests WHERE topic_id=1 AND date='2026-08-14'")
    assert len(rows) == 1
    assert rows[0]["title"] == "新版本"
