from __future__ import annotations

import urllib.parse
from typing import Any

import httpx

from ..config import PushSettings
from .base import PushChannel, PushMessage, register


@register
class NtfyChannel(PushChannel):
    name = "ntfy"

    def send(self, settings: PushSettings, message: PushMessage) -> dict[str, Any]:
        if not settings.ntfy_topic:
            raise ValueError("未配置 ntfy topic")
        base = settings.ntfy_server.rstrip("/")
        url = f"{base}/{urllib.parse.quote(settings.ntfy_topic, safe='')}"
        # ntfy 自定义头只接受 ASCII；中文标题/链接需 URL 编码（ntfy 服务端会解码）。
        # 链接保留 URL 保留字符（:/?#@&），只编码中文等非 ASCII 部分
        headers = {
            "Title": urllib.parse.quote(message.title[:250], safe=""),
            "Click": urllib.parse.quote(message.link, safe="/:?#[]@!$&'()*+,;=%"),
        }
        try:
            with httpx.Client(timeout=15) as client:
                resp = client.post(url, content=message.body.encode("utf-8"), headers=headers)
                resp.raise_for_status()
            return {"channel": self.name, "ok": True, "status_code": resp.status_code}
        except Exception as exc:
            return {"channel": self.name, "ok": False, "error": str(exc)}
