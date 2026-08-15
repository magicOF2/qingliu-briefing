import json
import sys

import pytest
from backend.app.config import SettingsStore


def test_settings_roundtrip_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("QINGLIU_SECRET_KEY", "test-secret-key-123")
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


@pytest.mark.skipif(sys.platform == "win32", reason="Fernet path used off Windows")
def test_fernet_encryption_roundtrip(tmp_path, monkeypatch):
    import backend.app.secret_box as secret_box

    monkeypatch.setenv("QINGLIU_SECRET_KEY", "my-secret")
    secret_box._fernet = None  # 清缓存
    encrypted = secret_box.protect("sk-super-secret")
    assert encrypted.startswith("fernet:")
    assert "sk-super-secret" not in encrypted
    assert secret_box.unprotect(encrypted) == "sk-super-secret"


@pytest.mark.skipif(sys.platform == "win32", reason="Fernet path used off Windows")
def test_fernet_missing_key_keeps_plaintext(tmp_path, monkeypatch):
    import backend.app.secret_box as secret_box

    monkeypatch.delenv("QINGLIU_SECRET_KEY", raising=False)
    secret_box._fernet = None
    assert secret_box.protect("sk-plain") == "sk-plain"


@pytest.mark.skipif(sys.platform == "win32", reason="Fernet path used off Windows")
def test_fernet_wrong_key_fails(tmp_path, monkeypatch):
    import backend.app.secret_box as secret_box

    monkeypatch.setenv("QINGLIU_SECRET_KEY", "key-a")
    secret_box._fernet = None
    encrypted = secret_box.protect("sk-secret")
    monkeypatch.setenv("QINGLIU_SECRET_KEY", "key-b")
    secret_box._fernet = None
    assert secret_box.unprotect(encrypted) == ""
