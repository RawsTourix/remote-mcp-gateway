"""Closed argument contracts. They constrain requests, never OS authority."""

import os
import re
import stat
from pathlib import Path

_SAFE_INT = 2**53 - 1
_RESERVED = re.compile(r"(?i)(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(?:\..*)?")


def _require(condition):
    if not condition:
        raise ValueError("invalid or denied argument")


def _integer(n):
    return type(n) is int and abs(n) <= _SAFE_INT


def _path(value):
    _require(isinstance(value, str) and 0 < len(value) <= 4096)
    path = Path(value)
    _require(path.is_absolute() and str(path) == value and 1 < len(path.parts) <= 128)
    if os.name == "nt":
        _require(re.fullmatch("[a-zA-Z]:", path.drive))
    else:
        _require(path.anchor == "/")
    for part in path.parts[1:]:
        _require(
            re.fullmatch(r"[\w. ()-]+", part)
            and part == part.strip()
            and not part.endswith(".")
            and not _RESERVED.fullmatch(part)
        )
    return path


def _under(root, value):
    path = _path(value)
    # Exact component equality, including on case-sensitive Windows directories.
    _require(path.parts[: len(root.parts)] == root.parts)
    try:
        here = Path(path.anchor)
        for component in path.parts[1:]:
            here /= component
            info = here.lstat()
            _require(
                not stat.S_ISLNK(info.st_mode)
                and not (
                    getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT
                )
            )
            if len(here.parts) <= len(root.parts) or here != path:
                _require(stat.S_ISDIR(info.st_mode))
            else:
                _require(
                    stat.S_ISDIR(info.st_mode)
                    or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                )
        _require(path.resolve(strict=True).parts == path.parts)
    except (OSError, RuntimeError):
        raise ValueError("invalid or denied argument") from None


def validate_rule(rule):
    if rule in ("allow", "ask"):
        return
    _require(
        isinstance(rule, dict)
        and set(rule) == {"action", "arguments"}
        and rule["action"] in ("allow", "ask")
        and isinstance(rule["arguments"], dict)
        and len(rule["arguments"]) <= 32
    )
    for name, constraint in rule["arguments"].items():
        _require(
            isinstance(name, str)
            and re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]*", name)
            and isinstance(constraint, dict)
            and len(constraint) == 1
        )
        kind, option = next(iter(constraint.items()))
        if kind in ("under", "pathsUnder"):
            _path(option)
        elif kind == "values":
            _require(
                isinstance(option, list)
                and 1 <= len(option) <= 128
                and all(isinstance(v, (str, bool)) or _integer(v) for v in option)
            )
        elif kind == "integer":
            _require(
                isinstance(option, list)
                and len(option) == 2
                and all(map(_integer, option))
                and option[0] <= option[1]
            )
        elif kind == "maxBytes":
            _require(_integer(option) and 0 < option <= 1048576)
        else:
            raise ValueError("unknown argument rule")


def authorize(rule, args):
    if rule in ("allow", "ask"):
        return rule
    _require(isinstance(rule, dict) and args.keys() == rule["arguments"].keys())
    for key, constraint in rule["arguments"].items():
        kind, option = next(iter(constraint.items()))
        value = args[key]
        if kind == "values":
            _require(any(type(value) is type(v) and value == v for v in option))
        elif kind == "integer":
            _require(_integer(value) and option[0] <= value <= option[1])
        elif kind == "maxBytes":
            _require(
                isinstance(value, str)
                and "\x00" not in value
                and len(value.encode("utf-8")) <= option
            )
        elif kind == "under":
            _under(Path(option), value)
        elif kind == "pathsUnder":
            _require(isinstance(value, list) and 1 <= len(value) <= 16)
            for item in value:
                _under(Path(option), item)
        else:
            raise ValueError("unknown argument rule")
    return rule["action"]
