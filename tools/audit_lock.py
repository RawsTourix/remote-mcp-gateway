"""Check all target platforms against PyPI release metadata without installing code."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

LOCK = Path(__file__).resolve().parents[1] / "requirements.txt"


def pins():
    seen = set()
    for line in LOCK.read_text(encoding="utf-8").replace("\\\n", "").splitlines():
        if not line or line.startswith("#") or line in {"--require-hashes", "--only-binary=:all:"}:
            continue
        match = re.fullmatch(
            r'([a-z0-9-]+)==([0-9.]+)(?: ; sys_platform == "win32")?'
            r'((?: +--hash=sha256:[0-9a-f]{64})+)', line)
        if not match or match[1] in seen:
            raise ValueError("unsupported lock entry or duplicate package")
        seen.add(match[1])
        yield match[1], match[2], set(re.findall(r"[0-9a-f]{64}", match[3]))
    if not {"mcp", "aiohttp"} <= seen:
        raise ValueError("missing runtime dependency")


def check(pin):
    name, version, hashes = pin
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    with urlopen(url, timeout=30) as response:
        data = json.load(response)
    wheels = {entry["digests"]["sha256"] for entry in data["urls"]
              if entry["packagetype"] == "bdist_wheel" and not entry["yanked"]}
    issues = [entry["id"] for entry in data["vulnerabilities"] if not entry.get("withdrawn")]
    if not hashes <= wheels:
        issues.append("missing or yanked wheel")
    return name, issues


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = dict(pool.map(check, pins()))
    for name, issues in results.items():
        if issues:
            print(name, *issues)
    failed = sum(bool(issues) for issues in results.values())
    print(f"{len(results)} pins checked against PyPI, {failed} packages flagged")
    raise SystemExit(bool(failed))
