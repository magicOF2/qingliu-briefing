import httpx

from backend.app.config import SettingsStore
from backend.app.pipeline.collector import Collector, record_source_failure, record_source_success


def test_source_auto_disables_after_three_failures(db):
    source = db.query_one("SELECT id FROM sources ORDER BY id LIMIT 1")
    source_id = source["id"]
    for _ in range(3):
        record_source_failure(db, source_id, "boom")
    row = db.query_one("SELECT enabled FROM sources WHERE id=?", (source_id,))
    assert row["enabled"] == 0
    stats = db.query_one(
        "SELECT consecutive_failures, total_failures FROM source_stats WHERE source_id=?",
        (source_id,),
    )
    assert stats["consecutive_failures"] == 3
    assert stats["total_failures"] == 3
    record_source_success(db, source_id)
    stats = db.query_one(
        "SELECT consecutive_failures, total_success FROM source_stats WHERE source_id=?",
        (source_id,),
    )
    assert stats["consecutive_failures"] == 0
    assert stats["total_success"] == 1


def test_collector_sends_conditional_headers_and_handles_304(db, monkeypatch):
    source = db.query_one("SELECT * FROM sources ORDER BY id LIMIT 1")
    db.execute(
        "UPDATE sources SET etag=?, last_modified=? WHERE id=?",
        ('"abc"', "Wed, 21 Oct 2026 07:28:00 GMT", source["id"]),
    )
    source = db.query_one("SELECT * FROM sources WHERE id=?", (source["id"],))
    captured = {}

    class FakeResponse:
        status_code = 304
        headers = {}
        content = b""

    class FakeClient:
        def __init__(self, **kwargs):
            self.headers = kwargs.get("headers") or {}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            captured["url"] = url
            captured["headers"] = dict(self.headers)
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    monkeypatch.setattr(
        "backend.app.pipeline.collector.validate_public_url",
        lambda url: None,
    )
    settings = SettingsStore(db.data_dir).settings
    collector = Collector(db, settings)
    result = collector._collect_one(source)
    assert result == []
    assert captured["headers"].get("If-None-Match") == '"abc"'
    assert captured["headers"].get("If-Modified-Since") == "Wed, 21 Oct 2026 07:28:00 GMT"
    row = db.query_one("SELECT last_fetch_at FROM sources WHERE id=?", (source["id"],))
    assert row["last_fetch_at"]
