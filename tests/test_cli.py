import asyncio
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from gateway import cli


class Terminal(StringIO):
    def isatty(self):
        return True


class Operator(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.args = ["--home", tmp.name]
        self.out = Terminal()
        with redirect_stdout(self.out):
            self.assertEqual(cli.main(self.args + ["init", "https://example.org", "demo"]), 0)
        self.config = cli.read_config(self.home)

    def pair(self):
        with redirect_stdout(self.out):
            self.assertEqual(cli.main(self.args + ["pair"]), 0)
        return self.out.getvalue().splitlines()[-1]

    def test_ambiguous_policy(self):
        config = self.home / "config.json"
        config.write_text(config.read_text().replace('"servers": {}',
            '"servers": {"demo": {"tools": {"echo": "ask", "echo": "allow"}}}'))
        with self.assertRaises(ValueError):
            cli.read_config(self.home)

    def test_configuration_check(self):
        config = self.home / "config.json"
        self.config["servers"]["demo"] = dict(command=sys.executable, tools={"echo": "ask"})
        config.write_text(json.dumps(self.config))
        with redirect_stdout(self.out), patch("subprocess.Popen") as spawn:
            self.assertEqual(cli.main(self.args + ["check"]), 0)
            spawn.assert_not_called()
        self.assertIn("interactive tools 1", self.out.getvalue())
        self.config["servers"]["demo"]["tools"]["echo"] = "yes"
        config.write_text(json.dumps(self.config))
        with self.assertRaises(ValueError):
            cli.check_config(self.home)

    def test_origins(self):
        cli.validate("http://127.0.0.1:8787", "test")
        for host in ("http://localhost", "https://host:0", "https://host:99999",
                     "https://a@b", "https://a?", "https://a/", "http://127.0.0.10",
                     "https://host#bad", "https://host\n", "https://a\\@host"):
            with self.assertRaises(ValueError):
                cli.validate(host, "demo")
        with self.assertRaises(ValueError):
            cli.validate("https://relay.test", "../other")

    def test_pair_binding_permissions_and_status(self):
        with redirect_stdout(StringIO()), self.assertRaises(PermissionError):
            cli.pair(self.home, self.config)
        client = self.pair()
        agent = cli.credential(self.home, self.config)
        self.assertNotEqual(client, agent)
        hashes = json.loads((self.home / "devices.json").read_text())["demo"]
        for role, token in [("agent", agent), ("client", client)]:
            self.assertEqual(hashes[role], hashlib.sha256(token.encode()).hexdigest())
        for path in self.home.iterdir():
            self.assertNotIn(client.encode(), path.read_bytes())
        with redirect_stdout(Terminal()), self.assertRaises(FileExistsError):
            cli.pair(self.home, self.config)
        for change in (dict(origin="https://other.example"), dict(device="other")):
            with self.assertRaises(PermissionError):
                cli.credential(self.home, self.config | change)
        status = StringIO()
        with cli.lease(self.home) as free, redirect_stdout(status):
            self.assertTrue(free)
            self.assertEqual(cli.main(self.args + ["status"]), 0)
        self.assertIn("running", status.getvalue())
        self.assertNotIn(agent, status.getvalue())
        key = self.home / "agent.bin"
        if os.name == "nt":
            self.assertNotIn(agent.encode(), key.read_bytes())
            key.write_bytes(b"bad")
            with self.assertRaises(OSError):
                cli.credential(self.home, self.config)
        else:
            self.assertEqual(key.stat().st_mode & 0o777, 0o600)
            key.chmod(0o644)
            with self.assertRaises(PermissionError):
                cli.credential(self.home, self.config)

    async def test_stop_and_revoke(self):
        self.pair()
        for command in ("stop", "revoke"):
            async def run(origin, device, token, servers, approve, stop, on_connection):
                self.assertEqual(cli.status(self.home), "running, relay disconnected")
                on_connection(True)
                self.assertEqual(cli.status(self.home), "running, relay connected")
                await asyncio.sleep(0.01)
                self.assertFalse(stop.is_set())
                self.assertEqual(cli.main(self.args + [command]), 0)
                await asyncio.wait_for(stop.wait(), 2)
            fake = SimpleNamespace(run=run)
            with patch.dict(sys.modules, {"gateway.agent": fake}), redirect_stdout(self.out):
                await cli.serve(self.home)
                self.assertEqual(cli.status(self.home), "stopped")
        for filename in ("agent.bin", "devices.json"):
            self.assertFalse((self.home / filename).exists())

    async def test_approval(self):
        confirm = cli.Confirm()
        with patch("sys.stdin", StringIO()):
            self.assertFalse(await confirm("demo", "echo", {}))
        terminal = Terminal()
        with patch("sys.stdin", Terminal()), patch("sys.stderr", terminal), \
                patch("secrets.token_hex", side_effect=["nonce1", "nonce2"]), \
                patch.object(cli, "read_answer", AsyncMock(return_value="nonce1")):
            self.assertFalse(await confirm("demo", "echo", {"x": "x" * 4097}))
            self.assertTrue(await confirm("demo", "echo", {"x": "\x1b[2J\n"}))
            self.assertFalse(await confirm("demo", "echo", {}))
        self.assertNotIn("\x1b", terminal.getvalue())
        self.assertIn(r"\u001b[2J\n", terminal.getvalue())

    @unittest.skipUnless(os.name == "posix", "requires a Unix pseudo-terminal")
    async def test_foreground_process(self):
        import pty
        from aiohttp import web

        connected = asyncio.Event()

        async def handle(request):
            received = request.headers["Authorization"].removeprefix("Bearer ")
            if hashlib.sha256(received.encode()).hexdigest() != agent_hash:
                raise web.HTTPUnauthorized()
            ws = web.WebSocketResponse()
            await ws.prepare(request)
            connected.set()
            async for _ in ws:
                break
            return ws

        app = web.Application()
        app.router.add_get("/v1/lab/agent", handle)
        server = web.AppRunner(app)
        await server.setup()
        self.addAsyncCleanup(server.cleanup)
        await web.TCPSite(server, "127.0.0.1", 0).start()
        home = self.home / "loopback"
        cmd = [sys.executable, "-m", "gateway.cli", "--home", str(home)]

        async def invoke(*args, stdout=asyncio.subprocess.PIPE):
            proc = await asyncio.create_subprocess_exec(*cmd, *args, stdout=stdout)
            output, _ = await asyncio.wait_for(proc.communicate(), 10)
            self.assertEqual(proc.returncode, 0)
            return output

        await invoke("init", f"http://127.0.0.1:{server.addresses[0][1]}", "lab", "--demo")
        master, slave = pty.openpty()
        try:
            await invoke("pair", stdout=slave)
            agent_hash = json.loads((home / "devices.json").read_bytes())["lab"]["agent"]
        finally:
            os.close(master)
            os.close(slave)
        process = await asyncio.create_subprocess_exec(*cmd, "run", stdout=asyncio.subprocess.PIPE)
        try:
            await asyncio.wait_for(connected.wait(), 15)
            await asyncio.wait_for(process.stdout.readline(), 5)
            self.assertIn(b"relay connected", await invoke("status"))
            await invoke("revoke")
            self.assertEqual(await asyncio.wait_for(process.wait(), 10), 0)
            self.assertIn(b"Unpaired", await invoke("status"))
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
