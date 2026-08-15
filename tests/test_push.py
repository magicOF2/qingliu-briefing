import urllib.parse

import httpx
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
    # 链接保留 URL 保留字符（/ 等），只编码非 ASCII
    assert captured["headers"]["Click"] == "/digest/5"
    # body 保持 UTF-8 原文
    assert captured["body"] == "标题一\n标题二".encode()


def test_ntfy_missing_topic_raises():
    import pytest

    settings = PushSettings(ntfy_topic="")
    with pytest.raises(ValueError):
        NtfyChannel.send(settings, PushMessage(title="t", body="b"))


def test_email_sends_via_smtp(monkeypatch):
    from backend.app.push.email import EmailChannel

    sent = {}

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            return None

        def starttls(self, **kwargs):
            return None

        def login(self, user, password):
            sent["login"] = (user, password)

        def sendmail(self, sender, recipients, message):
            sent["sender"] = sender
            sent["recipients"] = recipients
            sent["message"] = message

    monkeypatch.setattr("backend.app.push.email.smtplib.SMTP", FakeSMTP)
    monkeypatch.setattr("backend.app.push.email.smtplib.SMTP_SSL", FakeSMTP)
    settings = PushSettings(
        email_enabled=True,
        smtp_host="smtp.example.com",
        smtp_port=465,
        smtp_user="user@example.com",
        smtp_password="secret",
        email_from="清流简报",
        email_to="reader@example.com",
        email_use_tls=True,
    )
    result = EmailChannel.send(
        settings,
        PushMessage(title="清流简报 · AI 前沿", body="标题一\n标题二", link="/digest/1"),
    )
    assert result["ok"] is True
    assert sent["recipients"] == ["reader@example.com"]
    assert "Subject" in sent["message"]
    # 中文标题应通过 RFC2047 编码进 Subject 头，解码后能还原
    import email.header

    subject_line = next(
        line for line in sent["message"].splitlines() if line.lower().startswith("subject:")
    )
    raw_subject = subject_line.split(":", 1)[1].strip()
    decoded = "".join(
        part.decode(enc or "utf-8") if isinstance(part, bytes) else part
        for part, enc in email.header.decode_header(raw_subject)
    )
    assert decoded == "清流简报 · AI 前沿"


def test_email_missing_config_raises():
    import pytest
    from backend.app.push.email import EmailChannel

    settings = PushSettings(email_enabled=True)
    with pytest.raises(ValueError):
        EmailChannel.send(settings, PushMessage(title="t", body="b"))
