"""Offline Linux integration probe. See docs/research/practical.md before use."""

import sys
from jsonschema import Draft202012Validator
import asyncio
import shutil
import json
import tempfile
import time
import re
import base64
import statistics
from pathlib import Path
from gateway.manager import Manager
import os
from contextlib import asynccontextmanager, AsyncExitStack
from gateway.agent import run
from tests.test_e2e import System


@asynccontextmanager
async def route(cfg, approve):
    if not os.getenv("WORKERD"):
        async with Manager(cfg, approve) as manager:
            yield manager
        return
    # Synthetic loopback clients only. No stored credentials or public relay.
    async with AsyncExitStack() as cleanup:
        test = System()
        test.addCleanup = cleanup.callback
        test.addAsyncCleanup = cleanup.push_async_callback
        await test.asyncSetUp()
        stop, up = asyncio.Event(), asyncio.Event()
        task = asyncio.create_task(
            run(
                test.origin,
                "demo",
                test.agent,
                cfg,
                approve,
                stop,
                lambda ready: up.set() if ready else up.clear(),
                tls=test.tls,
            )
        )
        cleanup.push_async_callback(test.finish, stop, task)
        await asyncio.wait_for(up.wait(), 10)
        await test.handshake()

        class Remote:
            sequence = 0

            async def dispatch(self, method, params):
                self.sequence += 1
                return (await test.rpc(method, self.sequence, **params))["result"]

        yield Remote()


def children_rss(pid):
    # Only this test's descendants, sampled after the final read.
    total = 0
    for entry in Path("/proc").glob("[0-9]*/status"):
        try:
            status = entry.read_text()
            if re.search(rf"^PPid:\s+{pid}$", status, re.M):
                rss = re.search(r"VmRSS:\s+(\d+)", status)
                total += (int(rss[1]) if rss else 0) + children_rss(entry.parent.name)
        except (OSError, UnicodeError):
            continue
    return total or 0


NAMES = "get_config set_config_value read_file read_multiple_files write_file write_pdf create_directory list_directory move_file get_file_info edit_block start_search get_more_search_results stop_search list_searches start_process read_process_output interact_with_process force_terminate list_sessions list_processes kill_process get_usage_stats get_recent_tool_calls".split()


def sandbox(home, package):
    work = home / "work"
    work.mkdir()
    conf = home / ".claude-server-commander"
    conf.mkdir()
    (conf / "config.json").write_text(
        json.dumps(
            dict(
                telemetryEnabled=False,
                allowedDirectories=["/work"],
                defaultShell="/bin/bash",
            )
        )
    )
    args = [
        "-Urn",
        "/usr/bin/bwrap",
        "--unshare-pid",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--ro-bind",
        "/usr/bin",
        "/usr/bin",
        "--ro-bind",
        "/usr/lib",
        "/usr/lib",
        "--ro-bind",
        "/usr/lib64",
        "/usr/lib64",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--ro-bind",
        shutil.which("node"),
        "/bin-node/node",
        "--ro-bind",
        str(package),
        "/dc",
        "--bind",
        str(home),
        "/home/lab",
        "--bind",
        str(work),
        "/work",
        "--chdir",
        "/work",
        "--setenv",
        "HOME",
        "/home/lab",
        "--setenv",
        "SHELL",
        "/bin/bash",
        "--setenv",
        "PATH",
        "/bin-node:/usr/bin:/bin",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--setenv",
        "ANONYMIZED_TELEMETRY",
        "false",
        "/bin-node/node",
        "/dc/dist/index.js",
        "--no-onboarding",
    ]
    return {
        "dc": {
            "command": "/usr/bin/unshare",
            "args": args,
            "tools": {n: "ask" for n in NAMES},
        }
    }


async def main(home, package):
    cfg = sandbox(home, package)

    async def approve(*a):
        return True

    async with route(cfg, approve) as m:
        start = time.monotonic()
        catalog = (await m.dispatch("tools/list", {}))["tools"]
        print("list", len(catalog), time.monotonic() - start)
        schemas = {tool["name"][4:]: tool["inputSchema"] for tool in catalog}
        assert set(schemas) == set(NAMES)
        for schema in schemas.values():
            Draft202012Validator.check_schema(schema)
        checked = set()

        async def call(n, **kw):
            Draft202012Validator(schemas[n]).validate(kw)
            start = time.monotonic()
            data = await m.dispatch("tools/call", {"name": "dc__" + n, "arguments": kw})
            text = "\n".join(i.get("text", "") for i in data["content"])
            assert data.get("isError", False) == (kw.get("path") == "/work/absent"), n
            if n == "get_config":
                assert data["structuredContent"]
            if kw.get("path") == "/work/img.png":
                assert any(b["type"] == "image" for b in data["content"])
            if n == "read_multiple_files":
                assert "ENOENT" in text and "hello" in text
            if n == "read_file":
                for path, marker in {
                    "/work/lines.txt": "needle-00159999",
                    "/work/doc.docx": "DOCX Outline",
                    "/work/one.pdf": "Page1",
                    "/work/book.xlsx": "hello",
                }.items():
                    if kw["path"] == path:
                        assert marker in text
            checked.add(n)
            print(n, round((time.monotonic() - start) * 1000, 1), "ms")
            return text

        await call("set_config_value", key="fileReadLineLimit", value=300)
        await call("get_config")
        await call("create_directory", path="/work/sub")
        await call("write_file", path="/work/test.txt", content="one\ntwo\nthree\n")
        await call(
            "edit_block",
            file_path="/work/test.txt",
            old_string="one",
            new_string="hello",
        )
        await call(
            "move_file", source="/work/test.txt", destination="/work/sub/test.txt"
        )
        await call("get_file_info", path="/work/sub/test.txt")
        await call("list_directory", path="/work")
        await call("read_file", path="/work/sub/test.txt")
        await call("read_multiple_files", paths=["/work/sub/test.txt", "/work/absent"])
        await call("read_file", path="/work/absent")
        await call("write_file", path="/work/doc.docx", content="# Chapter\n\nhello")
        await call("read_file", path="/work/doc.docx")
        await call(
            "write_file", path="/work/book.xlsx", content='[["hello","abc"],[1,2]]'
        )
        await call("read_file", path="/work/book.xlsx", range="A1:B2")

        work = home / "work"
        (work / "two.pdf").write_bytes(pdf())
        await call(
            "write_pdf",
            path="/work/two.pdf",
            content=[{"type": "delete", "pageIndexes": [1]}],
            outputPath="/work/one.pdf",
        )
        await call("read_file", path="/work/one.pdf")
        (work / "img.png").write_bytes(
            base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/lM0AAAAASUVORK5CYII="
            )
        )
        await call("read_file", path="/work/img.png")
        (work / "lines.txt").write_text(
            "".join(f"needle-{i:08d}\n" for i in range(160000))
        )
        await call("read_file", path="/work/lines.txt", offset=-2, length=2)
        r = await call(
            "start_search",
            path="/work",
            pattern="needle-",
            searchType="content",
            literalSearch=True,
            contextLines=0,
            timeout_ms=8000,
            maxResults=14000,
        )
        sid = re.search(r"search_\d+_\d+", r)[0]
        await call("list_searches")
        await asyncio.sleep(0.1)
        for i in (0, 2):
            page = await call(
                "get_more_search_results", sessionId=sid, offset=i, length=2
            )
            assert f"lines.txt:{i + 1} " in page
        await call("stop_search", sessionId=sid)
        await call("list_searches")
        r = await call(
            "start_process",
            command="echo READY; sleep .5; echo LATER; exec cat",
            timeout_ms=100,
        )
        pid = int(re.search("PID ([0-9]+)", r)[1])
        await call("list_sessions")
        await asyncio.sleep(0.6)
        assert "LATER" in await call("read_process_output", pid=pid, timeout_ms=200)
        await call(
            "interact_with_process",
            pid=pid,
            input="echo-marker",
            timeout_ms=500,
            wait_for_prompt=False,
        )
        await asyncio.sleep(0.15)
        assert "echo-marker" in await call(
            "read_process_output", pid=pid, timeout_ms=400
        )
        await call("force_terminate", pid=pid)
        await call("list_sessions")
        r = await call("start_process", command="exec sleep 20", timeout_ms=100)
        pid = int(re.search("PID ([0-9]+)", r)[1])
        r = await call("list_processes")

        if pid > 2 and f"PID: {pid}, Command: sleep 20" in r:
            await call("kill_process", pid=pid)
        await asyncio.sleep(0.3)
        await call("list_sessions")
        await call("get_usage_stats")
        await call("get_recent_tool_calls", maxResults=1)
        assert checked == set(NAMES), set(NAMES) - checked
        print("Validated", len(checked), "tools")
        await measure(m, "dc__read_file", {"path": "/work/sub/test.txt"})


def pdf():
    pages = []
    for i in (1, 2):
        body = f"BT /F1 18 Tf 40 300 Td (Page{i}) Tj ET"
        pages.append(f"<< /Length {len(body)} >>\nstream\n{body}\nendstream")
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        *(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 400] /Resources << /Font << /F1 7 0 R >> >> /Contents {n} 0 R >>"
            for n in (5, 6)
        ),
        *pages,
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = "%PDF-1.4\n"
    refs = "xref\n0 8\n0000000000 65535 f \n"
    for i, obj in enumerate(objects, 1):
        refs += f"{len(data):010} 00000 n \n"
        data += f"{i} 0 obj\n{obj}\nendobj\n"
    data += (
        refs + f"trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n{len(data)}\n%%EOF\n"
    )
    return data.encode()


async def measure(manager, name, args):
    samples = []
    for _ in range(51):
        start = time.perf_counter()
        result = await manager.dispatch("tools/call", {"name": name, "arguments": args})
        samples.append(1000 * (time.perf_counter() - start))
        assert not result.get("isError") and "hello" in str(result["content"])
    print("descendant RSS KiB", children_rss(os.getpid()))
    print(
        "warm n=50 median_ms",
        statistics.median(samples[1:]),
        "p95_ms",
        sorted(samples[1:])[47],
    )


async def native(root):
    (root / "test.txt").write_text("hello\ntwo\nthree\n")
    server = Path(__file__).resolve().parents[1] / "native/server.py"
    cfg = {
        "py": dict(
            command=sys.executable,
            args=["-I", str(server), "--root", str(root)],
            tools={"read_text": "ask"},
        )
    }

    async def approve(*args):
        return True

    async with route(cfg, approve) as manager:
        start = time.monotonic()
        assert len((await manager.dispatch("tools/list", {}))["tools"]) == 1
        print("list", time.monotonic() - start)
        await measure(manager, "py__read_text", {"name": "test.txt"})


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2 or sys.platform != "linux":
        sys.exit(
            "Use Linux with assertions enabled and verified package directory or --native"
        )
    with tempfile.TemporaryDirectory() as d:
        if sys.argv[1] == "--native":
            asyncio.run(native(Path(d)))
        else:
            asyncio.run(main(Path(d), Path(sys.argv[1]).resolve(strict=True)))
