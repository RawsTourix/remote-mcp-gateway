"""Small single-directory text workspace. Only this process should mutate it."""

import hashlib
import os
from pathlib import Path
import re
import secrets
import stat

MAX_FILE = 64 * 1024
MAX_FILES = 256
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\.(txt|md|csv)")


def valid(name):
    return NAME.fullmatch(name) is not None and not re.fullmatch(
        r"CON|PRN|AUX|NUL|COM\d|LPT\d", name.split(".")[0].upper()
    )


def regular(info):
    return (
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and not reparse(info)
        and 0 <= info.st_size <= MAX_FILE
    )


def reparse(info):
    return bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


class Workspace:
    def __init__(self, root, writable=False):
        self.root = Path(root)
        if (
            not self.root.is_absolute()
            or ".." in self.root.parts
            or self.root.parent == self.root
            or str(root).startswith(("//", "\\\\"))
        ):
            raise ValueError("choose a dedicated local workspace")
        self.writable = writable
        self.identity = self._check_path()
        self.fd = None
        if os.name == "posix":
            self.fd = os.open(self.root, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
            if not os.path.samestat(os.fstat(self.fd), self.identity):
                self.close()
                raise ValueError("workspace replaced")

    def _check_path(self):
        for path in [*reversed(self.root.parents), self.root]:
            info = path.lstat()
            if not stat.S_ISDIR(info.st_mode) or reparse(info):
                raise ValueError("untrusted workspace")
        if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError("workspace must be private")
        return info

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def _path(self, name):
        if self.fd is not None:
            return name
        if not os.path.samestat(self._check_path(), self.identity):
            raise ValueError("workspace replaced")
        return self.root / name

    def info(self, name):
        if not valid(name):
            raise ValueError
        entry = os.stat(self._path(name), dir_fd=self.fd, follow_symlinks=False)
        if not regular(entry):
            raise ValueError
        return entry

    def names(self):
        names = []
        with os.scandir(self.fd if self.fd is not None else self._path(".")) as rows:
            for n, row in enumerate(rows):
                if n >= MAX_FILES:
                    raise ValueError("workspace full")
                if valid(row.name):
                    try:
                        self.info(row.name)
                    except (OSError, ValueError):
                        continue
                    names.append(row.name)
        return sorted(names)

    def directories(self):
        """Only direct, private children. Never resolve links or return absolute paths."""
        result = []
        with os.scandir(self.fd if self.fd is not None else self._path(".")) as rows:
            for index, row in enumerate(rows):
                if index >= MAX_FILES:
                    raise ValueError("workspace full")
                if not valid(row.name + ".txt"):
                    continue
                info = row.stat(follow_symlinks=False)
                if (stat.S_ISDIR(info.st_mode) and not reparse(info) and
                        (os.name != "posix" or info.st_uid == os.getuid() and not info.st_mode & 0o077)):
                    result.append(row.name)
        return sorted(result)

    def mkdir(self, name):
        if not self.writable or not valid(name + ".txt"):
            raise ValueError
        self.names()
        os.mkdir(self._path(name), mode=0o700, dir_fd=self.fd)
        return {"created": True}

    def read(self, name):
        before = self.info(name)
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        if os.name == "posix":
            flags |= os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(
            os.open(self._path(name), flags, dir_fd=self.fd), "rb"
        ) as stream:
            opened = os.fstat(stream.fileno())
            if not regular(opened) or not os.path.samestat(before, opened):
                raise ValueError
            raw = stream.read(MAX_FILE + 1)
            if len(raw) > MAX_FILE or not os.path.samestat(opened, self.info(name)):
                raise ValueError
        return {"text": raw.decode("utf-8"), "sha256": hashlib.sha256(raw).hexdigest()}

    def _store(self, name, text, expected=None):
        raw = text.encode("utf-8")
        if not self.writable or not valid(name) or len(raw) > MAX_FILE:
            raise ValueError
        if expected is None and len(self.names()) >= MAX_FILES:
            raise ValueError
        temp = ".staged-" + secrets.token_hex(16)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
        fd = os.open(self._path(temp), flags, 0o600, dir_fd=self.fd)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            kwargs = dict(src_dir_fd=self.fd, dst_dir_fd=self.fd)
            src, dst = self._path(temp), self._path(name)
            if expected is not None:
                if self.read(name)["sha256"] != expected:
                    raise ValueError
                os.replace(src, dst, **kwargs)
            elif os.name == "nt":
                os.rename(src, dst)  # Windows refuses an existing destination.
            else:
                os.link(src, dst, follow_symlinks=False, **kwargs)
        finally:
            try:
                os.unlink(self._path(temp), dir_fd=self.fd)
            except FileNotFoundError:
                pass
        return {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}

    def create(self, name, text):
        return self._store(name, text)

    def edit(self, name, expected_sha256, old, new):
        if not self.writable or not old:
            raise ValueError
        data = self.read(name)
        text = data["text"]
        if (
            data["sha256"] != expected_sha256
            or old not in text
            or text.find(old) != text.rfind(old)
        ):
            raise ValueError
        return self._store(name, text.replace(old, new, 1), expected_sha256)
