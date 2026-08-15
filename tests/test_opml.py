from backend.app.opml import export_opml, import_opml


def test_export_opml_contains_sources(db):
    xml = export_opml(db)
    assert "xmlUrl=" in xml
    assert "opml" in xml


def test_import_opml_creates_sources(db, monkeypatch):
    monkeypatch.setattr("backend.app.opml.validate_public_url", lambda url: None)
    xml = (
        '<?xml version="1.0"?>'
        "<opml><body>"
        '<outline text="测试源" xmlUrl="https://example.com/feed"/>'
        "</body></opml>"
    )
    created = import_opml(db, xml)
    assert created == 1
    row = db.query_one("SELECT name FROM sources WHERE url=?", ("https://example.com/feed",))
    assert row["name"] == "测试源"
