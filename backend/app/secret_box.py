"""敏感配置加密。

- Windows：使用系统 DPAPI（CryptProtectData），无需配置。
- 其他平台（Linux/macOS/Docker）：使用 Fernet 对称加密，
  密钥由环境变量 QINGLIU_SECRET_KEY 派生（任意长度字符串）。
  未设置密钥时回退明文存储并记录警告（保持可用性）。
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import logging
import os
import sys
from ctypes import wintypes

logger = logging.getLogger("qingliu.secret_box")

DPAPI_PREFIX = "dpapi:"
FERNET_PREFIX = "fernet:"

_fernet = None


class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _make_blob(data: bytes) -> DATA_BLOB:
    buf = ctypes.create_string_buffer(data, len(data))
    return DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _win_crypt(data: bytes, protect: bool) -> bytes:
    crypt32 = ctypes.windll.crypt32
    blob_in = _make_blob(data)
    blob_out = DATA_BLOB()
    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(blob_out),
        )
    else:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(blob_out),
        )
    if not ok:
        raise OSError(ctypes.get_last_error())
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _get_fernet():
    """构建 Fernet 实例（惰性、带缓存）。密钥缺失返回 None。"""
    global _fernet
    if _fernet is not None:
        return _fernet
    secret = os.getenv("QINGLIU_SECRET_KEY", "").strip()
    if not secret:
        return None
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        logger.warning("未安装 cryptography，无法加密敏感配置")
        return None
    # 任意长度密钥 -> 32 字节 urlsafe base64 密钥
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    _fernet = Fernet(base64.urlsafe_b64encode(digest))
    return _fernet


def _plain_fallback(value: str) -> str:
    logger.warning(
        "敏感配置未加密存储：请设置 QINGLIU_SECRET_KEY 环境变量（Docker/Linux 部署建议）。"
    )
    return value


def protect(value: str) -> str:
    if not value or value.startswith((DPAPI_PREFIX, FERNET_PREFIX)):
        return value
    # Windows 优先 DPAPI
    if sys.platform == "win32":
        try:
            encrypted = _win_crypt(value.encode("utf-8"), True)
        except Exception:
            return _plain_fallback(value)
        return DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")
    # 其他平台用 Fernet
    fernet = _get_fernet()
    if fernet is None:
        return _plain_fallback(value)
    try:
        token = fernet.encrypt(value.encode("utf-8")).decode("ascii")
    except Exception:
        return _plain_fallback(value)
    return FERNET_PREFIX + token


def unprotect(value: str) -> str:
    if not value:
        return value
    if value.startswith(DPAPI_PREFIX):
        if sys.platform != "win32":
            logger.warning("检测到 DPAPI 加密配置，但当前系统不是 Windows，无法解密")
            return ""
        try:
            raw = base64.b64decode(value[len(DPAPI_PREFIX):])
            return _win_crypt(raw, False).decode("utf-8")
        except Exception:
            return ""
    if value.startswith(FERNET_PREFIX):
        fernet = _get_fernet()
        if fernet is None:
            logger.error("检测到 Fernet 加密配置，但未设置 QINGLIU_SECRET_KEY，无法解密")
            return ""
        try:
            return fernet.decrypt(value[len(FERNET_PREFIX):].encode("ascii")).decode("utf-8")
        except Exception:
            logger.error("Fernet 解密失败：QINGLIU_SECRET_KEY 可能已变更")
            return ""
    return value
