import httpx
import urllib.parse

from backend.app.config import PushSettings
from backend.app.push.base import PushMessage
from backend.app.push.ntfy import NtfyChannel


def test_ntfy_encodes_chinese_title_and_link(monkeypatch):
    """中文标题放入 HTTP 头必须 URL 编码，否则 httpx 报 ascii 编码错误。"""
    captured = {}

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, content, headers):
            captured["url"] = url
            captured["body"] = content
            captured["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    settings = PushSettings(ntfy_server="https://ntfy.sh", ntfy_topic="测试话题")
    message = PushMessage(
        title="清流简报 · AI 前沿",
        body="标题一\n标题二",
        link="/digest/5",
    )
    result = NtfyChannel.send(settings, message)
    assert result["ok"] is True
    # 头必须是可 ASCII 编码的（URL 编码后）
    for value in captured["headers"].values():
        value.encode("ascii")
    assert captured["headers"]["Title"] == urllib.parse.quote("清流简报 · AI 前沿", safe="")
    assert captured["headers"]["Click"] == urllib.parse.quote("/digest/5", safe="")
    # body 保持 UTF-8 原文
    assert captured["body"] == "标题一\n标题二".encode("utf-8")


def test_ntfy_missing_topic_raises():
    import pytest

    settings = PushSettings(ntfy_topic="")
    with pytest.raises(ValueError):
        NtfyChannel.send(settings, PushMessage(title="t", body="b"))
