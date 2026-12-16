"""Exercise the installer in a disposable checkout, given a matching wheel directory."""

from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def exercise(root, wheels):
    for path in ("tools/install.py", "tools/audit_lock.py", "tools/launch.py",
                 "tests/upstream_fixture.py", "requirements.txt", "gateway.cmd", "install.cmd", "setup.cmd"):
        (root / path).parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / path, root / path)
    shutil.copytree(ROOT / "gateway", root / "gateway")
    env = root / ".gateway-runtime/env"
    with zipfile.ZipFile(root / "verified.zip", "w") as archive:
        for wheel in wheels.glob("*.whl"):
            archive.write(wheel, wheel.name)
    with zipfile.ZipFile(root / "corrupt.zip", "w") as archive:
        archive.writestr("httpx-0.28.1-py3-none-any.whl", b"damaged")
    if os.name == "nt":
        install = [os.environ["COMSPEC"], "/d", "/c", "install.cmd"]
        launch = [os.environ["COMSPEC"], "/d", "/c", "gateway.cmd"]
    else:
        install = [sys.executable, "-I", "tools/install.py"]
        launch = [env / "bin/python", "-I", "tools/launch.py"]

    def run(command, *args, success=True, expect=""):
        p = subprocess.run([*command, *args], cwd=root, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, timeout=360)
        print(p.stdout, flush=True)
        if (p.returncode == 0) != success or expect not in p.stdout:
            raise RuntimeError(f"Unexpected status or output from {args}")

    def offline(*args, **kwargs):
        run(install, "--offline", "--wheelhouse", "verified.zip", *args, **kwargs)

    run(install, "--offline", success=False, expect="requires")
    offline(expect="Ready.")
    run(launch, "--help", expect="usage:")
    if os.name == "nt":
        # Cached setup reaches the wizard parser without a provider login.
        run([os.environ["COMSPEC"], "/d", "/c", "setup.cmd"], "--help", expect="--debug-full")
        run(launch, "connect", "--help", expect="approve")
    run(launch, "-m", "unittest", success=False, expect="Expected gateway")
    offline(expect="Already installed")
    # Interrupt after moving the previous installation and starting the new one.
    env.rename(env.with_name("previous"))
    env.mkdir()
    offline(expect="Already installed")
    run(install, "--repair", "--wheelhouse", "corrupt.zip", success=False,
        expect="digest")
    offline(expect="Already installed")
    metadata = next(env.rglob("mcp-1.30.0.dist-info/METADATA"))
    metadata.write_bytes(metadata.read_bytes().replace(b"Version: 1.30.0", b"Version: 2.0.0"))
    offline(expect="Ready.")
    shutil.rmtree(next(env.rglob("httpx/__init__.py")).parent)
    offline(expect="Ready.")
    offline("--repair", expect="Ready.")
    run(install, "--uninstall", expect="Removed")
    if env.exists() or env.with_name("previous").exists():
        raise RuntimeError("Uninstall left a managed environment")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="gateway install ") as directory:
        exercise(Path(directory), Path(sys.argv[1]).resolve(strict=True))
