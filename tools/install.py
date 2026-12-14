"""Hash-locked bootstrap. Run with a trusted base Python and -I."""

import argparse
from contextlib import contextmanager
import hashlib
import importlib.metadata
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "requirements.txt"
HOME = ROOT / ".gateway-runtime"
ENV = HOME / "env"
BACKUP = HOME / "previous"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
READY = ENV / "ready"
sys.path.insert(0, str(ROOT))
from tools.audit_lock import pins


class Failure(Exception):
    pass


def compatible():
    return (
        sys.implementation.name == "cpython"
        and sys.version_info[:2] in ((3, 12), (3, 13))
        and not sysconfig.get_config_var("Py_GIL_DISABLED")
        and sys.maxsize > 2**32
        and platform.machine().lower() in ("amd64", "x86_64")
        and (sysconfig.get_platform() == "win-amd64" if os.name == "nt" else sys.version_info[:2] == (3, 12))
    )


def child(args, *, timeout=300):
    # Keep pip's config, alternate indexes and logs out of the install.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PIP_")}
    env["PIP_CONFIG_FILE"] = os.devnull
    try:
        return subprocess.run(
            args, env=env, timeout=timeout, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def pip(*args):
    return child([PYTHON, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check",
                  "--no-input", "--no-cache-dir", *args])


def unpack(archive, target):
    # Do not extract paths, permissions or links from the artifact.
    if archive.stat().st_size > 128 << 20:
        raise Failure("Wheelhouse exceeds 128 MiB.")
    hashes = set().union(*(allowed for _, _, allowed in pins()))
    try:
        with zipfile.ZipFile(archive) as z:
            if len(z.filelist) > 128 or sum(i.file_size for i in z.filelist) > 128 << 20:
                raise Failure("Wheelhouse expands beyond limits.")
            for item in z.filelist:
                name = item.filename
                if not re.fullmatch(r"[A-Za-z0-9_]+-[A-Za-z0-9_.+-]+\.whl", name):
                    raise Failure("Expected a flat ZIP containing wheels only.")
                with z.open(item) as src, (target / name).open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                with (target / name).open("rb") as wheel:
                    if hashlib.file_digest(wheel, "sha256").hexdigest() not in hashes:
                        raise Failure("Unapproved wheel digest. Obtain the matching ZIP.")
    except (zipfile.BadZipFile, FileExistsError, RuntimeError, EOFError, zlib.error, ValueError) as exc:
        raise Failure("Invalid wheelhouse ZIP. Download a fresh copy.") from exc


def install_packages(args):
    base = ["install", "--only-binary=:all:", "--require-hashes", "-r", LOCK]
    archive = args.wheelhouse or ROOT / (
        f"wheelhouse-windows-cp3{sys.version_info.minor}-x64.zip"
    )
    if args.wheelhouse or (os.name == "nt" and archive.exists()):
        print("Verifying local wheelhouse...", flush=True)
        with tempfile.TemporaryDirectory(dir=HOME) as directory:
            unpack(archive, Path(directory))
            if pip(*base, "--no-index", "--find-links", directory):
                return
        raise Failure("Missing or incompatible wheels. Check ZIP, Python and project versions.")
    if args.offline:
        raise Failure("Offline installation requires --wheelhouse FILE.zip or matching local ZIP.")
    print("Installing locked wheels from PyPI without cache...", flush=True)
    if not pip(*base, "--retries", "2", "--timeout", "15", "--index-url", "https://pypi.org/simple"):
        raise Failure("PyPI download or wheel verification failed. Retry or use --offline --wheelhouse FILE.zip.")


async def smoke():
    from gateway.manager import Manager
    server = dict(command=sys.executable, args=["-I", str(ROOT / "tests/upstream_fixture.py")],
                  tools={"echo": "allow"})
    async with Manager({"demo": server}, None) as gateway:
        listing = await gateway.dispatch("tools/list", {})
        if [tool["name"] for tool in listing["tools"]] != ["demo__echo"]:
            raise Failure("Discovery failed.")
        result = await gateway.dispatch("tools/call", {"name": "demo__echo",
                                                       "arguments": {"text": "health"}})
        if result["structuredContent"] != {"text": "health"}:
            raise Failure("Echo failed.")


def verify():
    if Path(sys.prefix) != ENV or sys.prefix == sys.base_prefix or not compatible():
        raise Failure("Unexpected interpreter.")
    for name, version, _ in pins():
        if name in {"colorama", "pywin32"} and os.name != "nt":
            continue
        if importlib.metadata.version(name) != version:
            raise Failure("Wrong dependency version.")
    import asyncio
    import aiohttp
    import httpx
    import mcp
    asyncio.run(smoke())


def stamp():
    return hashlib.sha256(LOCK.read_bytes() + sys.version.encode() +
                          os.fsencode(sys.base_prefix)).hexdigest()


def healthy():
    return (PYTHON.is_file() and pip("check")
            and child([PYTHON, "-I", __file__, "--verify"], timeout=60))


@contextmanager
def exclusive():
    HOME.mkdir(mode=0o700, exist_ok=True)
    marker = HOME / "managed-v1"
    for path in (HOME, HOME / "lock", ENV, BACKUP, marker):
        if path.is_symlink() or path.is_junction():
            raise Failure("Managed paths must not be links or junctions.")
    with (HOME / "lock").open("ab") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Failure("Installer busy. Wait and retry.") from exc
        if not marker.exists():
            if ENV.exists() or BACKUP.exists():
                raise Failure("Unrecognized runtime directory. Move it aside before installing.")
            marker.touch(exist_ok=False)
        if not marker.is_file():
            raise Failure("Unrecognized runtime marker.")
        yield


def remove(path):
    if path.exists():
        shutil.rmtree(path)


def manage(args):
    if args.uninstall:
        remove(ENV)
        remove(BACKUP)
        print("Removed managed environments. Profile and credentials preserved.")
        return
    if BACKUP.exists():
        if READY.exists():
            remove(BACKUP)
        else:
            remove(ENV)
            BACKUP.rename(ENV)
    if not args.repair and READY.is_file() and READY.read_bytes() == stamp().encode() and healthy():
        print("Already installed. Dependency and MCP checks passed.")
        return
    if ENV.exists():
        ENV.rename(BACKUP)
    try:
        if not child([sys.executable, "-I", "-m", "venv", ENV]):
            raise Failure("Cannot create environment. Check venv, ensurepip and write access.")
        install_packages(args)
        if not healthy():
            raise Failure("Dependency or MCP smoke check failed. Try --repair with a verified ZIP.")
        pending = ENV / "ready.tmp"
        pending.write_bytes(stamp().encode())
        pending.replace(READY)
    except BaseException:
        remove(ENV)
        if BACKUP.exists():
            BACKUP.rename(ENV)
        raise
    remove(BACKUP)
    print("Ready. Dependency and MCP checks passed. Run gateway.cmd --help.")


def main():
    if sys.argv[1:] == ["--probe"]:
        return int(not compatible())
    if sys.argv[1:] == ["--verify"]:
        verify()
        return 0
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--repair", action="store_true", help="rebuild even if healthy")
    modes.add_argument("--uninstall", action="store_true", help="remove managed environments")
    parser.add_argument("--offline", action="store_true", help="never contact PyPI")
    parser.add_argument("--wheelhouse", type=Path, help="local flat ZIP, implies offline")
    args = parser.parse_args()
    if not compatible():
        raise Failure("Use CPython 3.12 x64 or standard Windows CPython 3.13 x64.")
    print("Selected CPython", platform.python_version(), "x64", flush=True)
    with exclusive():
        manage(args)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Failure as exc:
        sys.exit(str(exc))
    except (OSError, KeyboardInterrupt):
        sys.exit("Installation interrupted. Stop the agent, check paths and disk access, then retry.")
