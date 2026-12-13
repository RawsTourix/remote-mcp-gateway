"""Local file boundary and user-scoped Windows DPAPI."""

import ctypes as c
import os
from pathlib import Path
import stat


def check(path: Path, *, directory=False):
    info = path.lstat()
    if not (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode):
        raise PermissionError("unexpected path type")
    if os.name == "nt":
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise PermissionError("reparse point")
    elif info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("private permissions required")


def create(path: Path, data: bytes):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def dpapi(raw: bytes, *, decrypt=False) -> bytes:
    class Blob(c.Structure):
        _fields_ = [("length", c.c_uint32), ("data", c.c_void_p)]

    crypt = c.WinDLL("crypt32", use_last_error=True)
    api = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    api.argtypes = (c.POINTER(Blob), c.c_void_p, c.c_void_p, c.c_void_p,
                    c.c_void_p, c.c_uint32, c.POINTER(Blob))
    api.restype = c.c_int
    free = c.WinDLL("kernel32").LocalFree
    free.argtypes = (c.c_void_p,)
    free.restype = c.c_void_p
    buf = c.create_string_buffer(raw)
    source = Blob(len(raw), c.addressof(buf))
    target = Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN only. Never use LOCAL_MACHINE.
        if not api(c.byref(source), None, None, None, None, 1, c.byref(target)):
            raise c.WinError(c.get_last_error())
        return c.string_at(target.data, target.length)
    finally:
        c.memset(c.addressof(buf), 0, len(raw))
        if target.data:
            c.memset(target.data, 0, target.length)
            free(target.data)


def store(path: Path, raw: bytes):
    create(path, dpapi(raw) if os.name == "nt" else raw)


def load(path: Path) -> bytes:
    check(path)
    raw = path.read_bytes()
    return dpapi(raw, decrypt=True) if os.name == "nt" else raw
