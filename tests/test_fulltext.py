from backend.app.pipeline import fulltext


def test_fetch_full_text_extracts_body(monkeypatch):
    html = "<html><body><article><h1>标题</h1><p>正文内容" + "很长的正文内容。" * 50 + "</p></article></body></html>"

    class FakeResponse:
        text = html

        def raise_for_status(self):
            return None

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            return FakeResponse()

    monkeypatch.setattr(fulltext.httpx, "Client", FakeClient)
    monkeypatch.setattr(fulltext.trafilatura, "extract", lambda html, **kwargs: "提取后的正文内容。" * 60)
    result = fulltext.fetch_full_text("https://example.com/article/1")
    assert "提取后的正文内容" in result


def test_fetch_full_text_returns_empty_on_short_extract(monkeypatch):
    class FakeResponse:
        text = "<html>short</html>"

        def raise_for_status(self):
            return None

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            return FakeResponse()

    monkeypatch.setattr(fulltext.httpx, "Client", FakeClient)
    monkeypatch.setattr(fulltext.trafilatura, "extract", lambda html, **kwargs: "太短")
    assert fulltext.fetch_full_text("https://example.com/x") == ""


def test_fetch_full_text_rejects_private_url(monkeypatch):
    assert fulltext.fetch_full_text("http://127.0.0.1:8080/secret") == ""


def test_ensure_full_text_caches(db):
    article_id = db.execute(
        "INSERT INTO articles(url,url_hash,title,summary,content_snippet,content_hash,collected_at,status) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("https://example.com/a", "h1", "标题", "摘要", "正文", "", "2026-08-15 00:00:00", "selected"),
    )
    # full_text 为空 -> 会尝试抓取（私网地址被拒 -> 空），不报错
    row = fulltext.ensure_full_text(db, article_id)
    assert row["id"] == article_id
    assert "full_text" in row

    # 有缓存时直接返回
    db.execute("UPDATE articles SET full_text='已有正文' WHERE id=?", (article_id,))
    row = fulltext.ensure_full_text(db, article_id)
    assert row["full_text"] == "已有正文"
