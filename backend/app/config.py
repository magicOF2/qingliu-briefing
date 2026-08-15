from __future__ import annotations

import contextlib
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

from .secret_box import protect, unprotect


def get_project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def get_data_dir() -> Path:
    env = os.getenv("QINGLIU_DATA_DIR")
    if env:
        return Path(env).expanduser().resolve()
    return get_project_root() / "data"


class LLMSettings(BaseModel):
    provider: str = "deepseek"
    base_url: str = "https://api.deepseek.com/v1"
    api_key: str = ""
    model: str = "deepseek-chat"
    fallback_model: str = ""
    temperature: float = 0.2
    max_tokens: int = 1200
    timeout_seconds: int = 60
    daily_call_limit: int = 100
    fallback_enabled: bool = True
    score_include_content: bool = True
    score_topic_context: bool = True


class SchedulerSettings(BaseModel):
    enabled: bool = True
    times: list[str] = Field(default_factory=lambda: ["08:00", "20:00"])
    run_on_startup: bool = True

    @field_validator("times", mode="before")
    @classmethod
    def parse_times(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            return [item.strip() for item in value.replace("，", ",").split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item) for item in value]
        return ["08:00", "20:00"]


class PushSettings(BaseModel):
    ntfy_server: str = "https://ntfy.sh"
    ntfy_topic: str = ""
    feishu_app_id: str = ""
    feishu_app_secret: str = ""
    feishu_recipient_type: str = "mobile"  # mobile | email
    feishu_recipient: str = ""
    email_enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = ""
    email_to: str = ""
    email_use_tls: bool = True  # True=SSL(465), False=STARTTLS(587)
    # 推送消息中的链接前缀（如 http://192.168.1.100:8765），
    # 供手机端点击推送直达简报；留空则用相对路径（仅本机浏览器可用）
    public_base_url: str = ""
    enabled: bool = False


class SecuritySettings(BaseModel):
    lan_mode: bool = False
    access_token: str = ""


class DigestSettings(BaseModel):
    """简报生成与展示配置。

    display_mode 决定简报以哪种形式呈现：
    - "topic"：话题模式 —— 每个主题生成最多 max_stories_per_digest 个话题，
      每个话题都有 AI 生成的中文标题与详细中文概括（story_clusters）。
    - "article"：文章模式 —— 传统列表，每个主题最多 max_articles_per_digest 篇，
      其中最多 deep_summary_count 篇生成 AI 重点解读（deep_summaries）。
    """

    display_mode: str = "topic"  # topic | article
    # 话题模式：每个主题最多生成的话题数
    max_stories_per_digest: int = Field(default=10, ge=1, le=30)
    # 文章模式：每个主题最多展示的文章数
    max_articles_per_digest: int = Field(default=20, ge=5, le=100)
    # 文章模式：AI 重点解读篇数（0 表示不生成）
    deep_summary_enabled: bool = True
    deep_summary_count: int = Field(default=3, ge=0, le=10)
    # 兼容历史字段：话题模式即 story group 开启；保留以便旧配置不报错
    story_group_enabled: bool = True

    @field_validator("display_mode")
    @classmethod
    def validate_display_mode(cls, value: Any) -> str:
        mode = str(value or "topic").strip().lower()
        if mode in {"topic", "story", "stories"}:
            return "topic"
        if mode in {"article", "articles", "list"}:
            return "article"
        return "topic"


class AppearanceSettings(BaseModel):
    font_family: str = "system"
    language: str = "zh"  # zh | en
    font_size: str = "medium"  # small | medium | large | xlarge
    theme: str = "system"  # light | dark | system


class AppSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8765
    auto_open_browser: bool = True
    app_name: str = "清流简报"
    rsshub_url: str = ""
    onboarding_completed: bool = False
    llm: LLMSettings = Field(default_factory=LLMSettings)
    digest: DigestSettings = Field(default_factory=DigestSettings)
    appearance: AppearanceSettings = Field(default_factory=AppearanceSettings)
    scheduler: SchedulerSettings = Field(default_factory=SchedulerSettings)
    push: PushSettings = Field(default_factory=PushSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)


class SettingsStore:
    def __init__(self, data_dir: Path | None = None):
        self.data_dir = data_dir or get_data_dir()
        self.path = self.data_dir / "settings.json"
        self._settings: AppSettings | None = None

    @property
    def settings(self) -> AppSettings:
        if self._settings is None:
            self._settings = self.load()
        return self._settings

    def load(self) -> AppSettings:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        data: dict[str, Any] = {}
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                data = {}
        settings = AppSettings.model_validate(data)
        settings.llm.api_key = unprotect(settings.llm.api_key)
        settings.push.feishu_app_secret = unprotect(settings.push.feishu_app_secret)
        settings.push.smtp_password = unprotect(settings.push.smtp_password)
        settings.security.access_token = unprotect(settings.security.access_token)

        host = os.getenv("QINGLIU_HOST")
        port = os.getenv("QINGLIU_PORT")
        token = os.getenv("QINGLIU_ACCESS_TOKEN")
        if host:
            settings.host = host
        if port:
            with contextlib.suppress(ValueError):
                settings.port = int(port)
        if token:
            settings.security.access_token = token

        if not settings.security.access_token:
            settings.security.access_token = secrets.token_urlsafe(32)
            self.save(settings)
        return settings

    def save(self, settings: AppSettings | None = None) -> AppSettings:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        current = settings or self.settings
        tmp = self.path.with_suffix(".tmp")
        payload = current.model_dump(exclude_none=True)
        payload.setdefault("llm", {})["api_key"] = protect(payload.get("llm", {}).get("api_key") or "")
        payload.setdefault("push", {})["feishu_app_secret"] = protect(
            payload.get("push", {}).get("feishu_app_secret") or ""
        )
        payload.setdefault("push", {})["smtp_password"] = protect(
            payload.get("push", {}).get("smtp_password") or ""
        )
        payload.setdefault("security", {})["access_token"] = protect(
            payload.get("security", {}).get("access_token") or ""
        )
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
        self._settings = current
        return current

    def update(self, patch: dict[str, Any]) -> AppSettings:
        current = self.settings
        updated = AppSettings.model_validate(
            {**current.model_dump(), **patch}
        )
        return self.save(updated)

    def reload(self) -> AppSettings:
        self._settings = None
        return self.settings


store = SettingsStore()
