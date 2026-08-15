"""SMTP 邮件推送通道。"""

from __future__ import annotations

import smtplib
import ssl
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr
from typing import Any

from ..config import PushSettings
from .base import PushChannel, PushMessage, register


@register
class EmailChannel(PushChannel):
    name = "email"

    def _configured(self, settings: PushSettings) -> bool:
        return bool(
            settings.smtp_host
            and settings.email_from
            and settings.email_to
        )

    def _connect(self, settings: PushSettings) -> smtplib.SMTP:
        if settings.email_use_tls:
            context = ssl.create_default_context()
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=20, context=context)
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
            server.ehlo()
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        return server

    def send(self, settings: PushSettings, message: PushMessage) -> dict[str, Any]:
        if not self._configured(settings):
            raise ValueError("邮件推送配置不完整（需要 SMTP 服务器、发件人、收件人）")
        title = str(message.title or "清流简报")
        body = f"{message.body}\n\n{message.link}" if message.link else message.body
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = Header(title, "utf-8")
        msg["From"] = formataddr((str(settings.email_from), settings.smtp_user or settings.email_from))
        msg["To"] = settings.email_to
        try:
            with self._connect(settings) as server:
                server.sendmail(
                    settings.smtp_user or settings.email_from,
                    [settings.email_to],
                    msg.as_string(),
                )
            return {"channel": self.name, "ok": True}
        except Exception as exc:
            return {"channel": self.name, "ok": False, "error": str(exc)}
