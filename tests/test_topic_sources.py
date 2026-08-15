from backend.app.topics import list_topic_sources, replace_topic_sources


def test_seed_defaults_creates_topic_source_associations(db):
    count = db.query("SELECT COUNT(*) AS c FROM topic_sources")[0]["c"]
    assert count >= 20
    topic = db.query_one("SELECT * FROM topics WHERE name='AI 前沿'")
    sources = list_topic_sources(db, topic["id"])
    assert len(sources) >= 10
    assert any(row["name"] == "机器之心" for row in sources)


def test_replace_topic_sources_replaces_membership(db):
    topic = db.query_one("SELECT id FROM topics ORDER BY id LIMIT 1")
    source_rows = db.query("SELECT id, weight FROM sources ORDER BY id LIMIT 3")
    payload = [
        {"source_id": row["id"], "weight": row["weight"], "enabled": True}
        for row in source_rows
    ]
    updated = replace_topic_sources(db, topic["id"], payload)
    assert len(updated) == 3
    rows = db.query("SELECT source_id FROM topic_sources WHERE topic_id=?", (topic["id"],))
    assert {row["source_id"] for row in rows} == {row["id"] for row in source_rows}


def test_delete_source_cascades_topic_sources(db, test_source):
    db.execute("DELETE FROM sources WHERE id=?", (test_source,))
    rows = db.query("SELECT * FROM topic_sources WHERE source_id=?", (test_source,))
    assert rows == []
