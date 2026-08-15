from backend.app.pipeline.dedup import canonicalize_url, content_fingerprint, normalize_title, title_similarity, url_hash


def test_canonicalize_url_removes_tracking():
    assert canonicalize_url("HTTPS://WWW.Example.com/path/?utm_source=a&id=1") == "https://example.com/path?id=1"


def test_title_similarity_detects_duplicate():
    assert title_similarity("OpenAI 发布新模型", "OpenAI发布新模型") > 0.8


def test_url_hash_stable():
    assert url_hash("https://example.com/a?utm_source=x") == url_hash("https://example.com/a")


def test_content_fingerprint():
    assert content_fingerprint("hello world") == content_fingerprint("hello world")
