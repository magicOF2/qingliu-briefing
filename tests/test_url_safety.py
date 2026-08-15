import pytest

from backend.app.pipeline.url_safety import validate_public_url


def test_rejects_private_and_loopback():
    with pytest.raises(ValueError):
        validate_public_url("http://127.0.0.1/feed")
    with pytest.raises(ValueError):
        validate_public_url("http://10.0.0.5/feed")
    with pytest.raises(ValueError):
        validate_public_url("http://192.168.1.10/feed")
    with pytest.raises(ValueError):
        validate_public_url("http://169.254.169.254/latest/meta-data/")


def test_rejects_non_http():
    with pytest.raises(ValueError):
        validate_public_url("ftp://example.com/feed")
    with pytest.raises(ValueError):
        validate_public_url("file:///etc/passwd")
