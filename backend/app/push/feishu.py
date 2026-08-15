from __future__ import annotations

import time
from typing import Any

import httpx

from ..config import PushSettings
from .base import PushChannel, PushMessage, register

TOKEN_CACHE: dict[str, tuple[str, float]] = {}


@register
class FeishuChannel(PushChannel):
    name = "feishu"

    def _token(self, settings: PushSettings) -> str:
        key = settings.feishu_app_id
        cached = TOKEN_CACHE.get(key)
        if cached and cached[1] > time.time() + 120:
            return cached[0]
        resp = httpx.post(
            "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": settings.feishu_app_id, "app_secret": settings.feishu_app_secret},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(f"获取飞书 token 失败: {data}")
        token = data["tenant_access_token"]
        expires = data.get("expire", 7200) - 120
        TOKEN_CACHE[key] = (token, time.time() + max(expires, 60))
        return token

    def _lookup_open_id(self, token: str, settings: PushSettings) -> str:
        """通过手机号或邮箱查询飞书 open_id（batch_get_id 接口返回 ou_ 开头的 open_id）。"""
        if settings.feishu_recipient_type == "email":
            payload = {"emails": [settings.feishu_recipient]}
        else:
            mobile = settings.feishu_recipient
            if mobile and mobile.isdigit() and not mobile.startswith("+"):
                mobile = f"+86{mobile}"
            payload = {"mobiles": [mobile]}
        resp = httpx.post(
            "https://open.feishu.cn/open-apis/contact/v3/users/batch_get_id",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(f"查询飞书 open_id 失败: {data.get('msg') or data}")
        items = data.get("data", {}).get("user_list", [])
        if not items or not items[0].get("user_id"):
            raise RuntimeError("未找到匹配的飞书用户，请检查手机号/邮箱")
        return items[0]["user_id"]

    def send(self, settings: PushSettings, message: PushMessage) -> dict[str, Any]:
        if not settings.feishu_app_id or not settings.feishu_app_secret or not settings.feishu_recipient:
            raise ValueError("飞书推送配置不完整")
        token = self._token(settings)
        open_id = self._lookup_open_id(token, settings)
        text = f"{message.title}\n\n{message.body}"
        if message.link:
            text += f"\n\n{message.link}"
        payload = {
            "receive_id": open_id,
            "msg_type": "text",
            "content": json_dumps_compact({"text": text}),
        }
        last_error = ""
        for _attempt in range(3):
            try:
                resp = httpx.post(
                    "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=open_id",
                    headers={"Authorization": f"Bearer {token}"},
                    json=payload,
                    timeout=15,
                )
                resp.raise_for_status()
                data = resp.json()
                if data.get("code") == 0:
                    return {"channel": self.name, "ok": True, "message_id": data.get("data", {}).get("message_id")}
                last_error = str(data)
            except Exception as exc:
                last_error = str(exc)
        return {"channel": self.name, "ok": False, "error": last_error}


def json_dumps_compact(obj: dict[str, Any]) -> str:
    import json

    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
