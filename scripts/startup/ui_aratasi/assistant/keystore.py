# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Keep the API key unreadable to other accounts.

On Windows the key is encrypted for the signed-in user (DPAPI). Elsewhere it is
stored as typed, in a settings file only the owner can read.
"""

import base64
import os
import sys

from .. import state

_PREFIX = "dpapi:"


def _dpapi(data, protect):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    result = Blob()
    crypt = ctypes.windll.crypt32
    function = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    if not function(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
        raise OSError("Windows could not {:s} the key".format("protect" if protect else "read"))
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(result.data)


def store(key):
    key = key.strip()
    if not key:
        state.put("assistant_key", "")
        return
    if sys.platform == "win32":
        state.put("assistant_key", _PREFIX + base64.b64encode(_dpapi(key.encode("utf-8"), True)).decode("ascii"))
    else:
        state.put("assistant_key", key)
        try:
            os.chmod(state.path(), 0o600)
        except OSError:
            pass


def stored():
    value = state.data["assistant_key"]
    if value.startswith(_PREFIX):
        try:
            return _dpapi(base64.b64decode(value[len(_PREFIX):]), False).decode("utf-8")
        except (OSError, ValueError):
            return ""
    return value


def api_key():
    """The key to use: the environment wins over the saved one."""
    return os.environ.get("ANTHROPIC_API_KEY", "").strip() or stored()
