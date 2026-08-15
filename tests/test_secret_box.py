import json
import sys

import pytest

from backend.app.config import SettingsStore


def test_settings_roundtrip_secrets(tmp_path):
    store = SettingsStore(tmp_path)
    store.settings.llm.api_key = "sk-test-key"
    store.settings.push.feishu_app_secret = "feishu-secret"
    store.save()

    raw = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert raw["llm"]["api_key"] != "sk-test-key"
    assert raw["push"]["feishu_app_secret"] != "feishu-secret"

    reloaded = SettingsStore(tmp_path).settings
    assert reloaded.llm.api_key == "sk-test-key"
    assert reloaded.push.feishu_app_secret == "feishu-secret"


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI only on Windows")
def test_windows_secrets_are_encrypted(tmp_path):
    store = SettingsStore(tmp_path)
    store.settings.llm.api_key = "sk-test-key"
    store.save()
    raw = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert raw["llm"]["api_key"].startswith("dpapi:")
    assert "sk-test-key" not in raw["llm"]["api_key"]
