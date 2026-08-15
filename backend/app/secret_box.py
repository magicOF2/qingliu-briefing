from __future__ import annotations

import base64
import ctypes
import sys
from ctypes import wintypes

PREFIX = "dpapi:"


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


def protect(value: str) -> str:
    if not value or value.startswith(PREFIX):
        return value
    if sys.platform != "win32":
        return value
    try:
        encrypted = _win_crypt(value.encode("utf-8"), True)
    except Exception:
        return value
    return PREFIX + base64.b64encode(encrypted).decode("ascii")


def unprotect(value: str) -> str:
    if not value or not value.startswith(PREFIX):
        return value
    if sys.platform != "win32":
        return value[len(PREFIX):]
    try:
        raw = base64.b64decode(value[len(PREFIX):])
        return _win_crypt(raw, False).decode("utf-8")
    except Exception:
        return value[len(PREFIX):]
