"""Synthetic operator acceptance and rollback tests."""

import asyncio
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from gateway import cli
from gateway.manager import Manager, track_sessions


class Terminal(StringIO):
    def isatty(self):
        return True


class ProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.profile = self.home / "config.json"
        self.invoke("init", "https://private.example", "private-device")

    def invoke(self, *args, expected=0):
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            result = cli.main(["--home", str(self.home), *args])
        self.assertEqual(result, expected, out.getvalue())
        return out.getvalue()

    def config(self):
        return cli.read_config(self.home)

    def test_import_and_native(self):
        source = self.home / "servers.json"
        def save(entry):
            source.write_text(json.dumps({"mcpServers":{"one":entry}}))
        with patch("sys.stdin.isatty", return_value=True), patch("tests.test_operator.StringIO", Terminal), patch("builtins.input", return_value="ADD"), patch(
                "subprocess.Popen") as spawn:
            save({"command":sys.executable, "env":{"SECRET":"hidden"}})
            self.invoke("add", "one", "--import-from", str(source), expected=1)
            save({"command":sys.executable, "args":["-I"]})
            self.invoke("add", "one", "--import-from", str(source))
            item = self.config()["servers"]["one"]
            self.assertIn("sha256", item)
            self.assertNotIn("tools", item)
            self.invoke("remove", "one")
            save({"url":"http://127.0.0.1:18943/mcp"})
            self.invoke("add", "one", "--import-from", str(source))
            workspace = self.home / "data"
            workspace.mkdir(mode=0o700)
            self.invoke("add", "native", "--native", str(workspace), "--jobs")
            spawn.assert_not_called()

    def test_upgrade_preserves_binding(self):
        self.invoke("configure", "--origin", "https://new.example", "--device", "my-pc")
        self.assertEqual(self.config()["device"], "my-pc")
        with patch("secrets.token_urlsafe", return_value="A" * 43) as generate:
            self.assertNotIn("A" * 43, self.invoke("pair", "--oauth-only"))
            generate.assert_called_once_with(32)
        snapshot = {path: path.read_bytes() for path in self.home.iterdir()}
        self.invoke("migrate")
        self.assertEqual(snapshot, {path: path.read_bytes() for path in self.home.iterdir()})
        self.invoke("configure", "--name", "Домашний ПК")
        self.assertIn("Домашний ПК", self.invoke("status"))
        self.invoke("configure", "--name", "bad\nname", expected=1)
        self.invoke("configure", "--origin", "https://other.example", expected=1)
        self.invoke("configure", "--device", "other-pc", expected=1)
        self.assertEqual(cli.credential(self.home, self.config()), "A" * 43)
        self.assertEqual(json.loads((self.home / "devices.json").read_bytes()),
                         {"my-pc": {"agent": hashlib.sha256(b"A" * 43).hexdigest()}})
        for path, contents in snapshot.items():
            if path != self.profile:
                self.assertEqual(path.read_bytes(), contents)

    def test_forget_erases_oauth_binding(self):
        self.invoke("pair", "--oauth-only")
        for name in ("oauth.bin", "oauth-devices.json", "previous-oauth.bin"):
            (self.home / name).write_bytes(b"synthetic")
        self.invoke("forget")
        for name in ("agent.bin", "devices.json", "oauth.bin", "oauth-devices.json", "previous-oauth.bin"):
            self.assertFalse((self.home / name).exists())
        self.assertTrue(self.profile.exists())

    def test_register_and_limit_tools(self):
        digest = hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest()
        with patch("subprocess.Popen") as spawn:
            self.invoke("add", "local", "--command", sys.executable, "--arg=--stdio",
                        "--sha256", digest)
            self.invoke("add", "web", "--url", "http://127.0.0.1:8100/mcp")
            self.assertIn("web HTTP idle", self.invoke("servers"))
            entry = self.config()["servers"]["local"]
            self.assertNotIn("tools", entry)
            self.assertEqual(entry["args"], ["--stdio"])
            self.invoke("grant", "local", "echo")
            self.assertIn("echo ask", self.invoke("servers"))
            self.invoke("grant", "local", "echo", "--allow")
            self.assertIn("echo allow", self.invoke("servers"))
            self.invoke("deny", "local", "echo")
            self.assertNotIn("echo", self.invoke("servers"))
            self.invoke("remove", "local")
            self.assertEqual(list(self.config()["servers"]), ["web"])
            spawn.assert_not_called()
        if os.name != "nt":
            self.assertEqual(self.profile.stat().st_mode & 0o777, 0o600)

    def test_argument_contract_survives_grant(self):
        old = self.config()
        constraint = {"text": {"maxBytes": 32}}
        old["servers"]["demo"] = {
            "command": sys.executable,
            "args": [str(self.home / "tests" / "upstream_fixture.py")],
            "tools": {"echo": {"action": "allow", "arguments": constraint}},
            "resources": [],
        }
        self.profile.write_text(json.dumps(old))
        self.invoke("migrate", "--refresh-demo")
        entry = self.config()["servers"]["demo"]
        self.assertTrue(Path(entry["args"][0]).is_file())
        entry["background"] = ["echo"]
        old["servers"]["demo"] = entry
        self.profile.write_text(json.dumps(old))
        self.invoke("grant", "demo", "echo")
        self.assertEqual(self.config()["servers"]["demo"]["tools"]["echo"],
                         {"action": "ask", "arguments": constraint})
        self.assertIn("interactive tools 1", self.invoke("check"))
        self.invoke("deny", "demo", "echo")
        self.assertEqual(self.config()["servers"]["demo"]["background"], [])

    def test_failures_preserve_profile(self):
        original = self.profile.read_bytes()
        for args in (("add", "bad", "--url", "http://remote.example:8888"),
                     ("add", "bad", "--command", "relative.exe"),
                     ("add", "bad", "--command", sys.executable, "--sha256", "0" * 64),
                     ("add", "bad", "--url", "http://127.0.0.1:1234", "--arg=test"),
                     ("configure", "--origin", "http://not-loopback"),
                     ("migrate", "--refresh-demo")):
            self.invoke(*args, expected=1)
            self.assertEqual(self.profile.read_bytes(), original)
        with cli.lease(self.home) as acquired:
            self.assertTrue(acquired)
            self.invoke("configure", "--name", "Busy", expected=1)
        before = set(self.home.iterdir())
        with patch("os.replace", side_effect=OSError("sensitive")):
            self.assertNotIn("sensitive", self.invoke("configure", "--name", "Test", expected=1))
        self.assertEqual(before, set(self.home.iterdir()))
        self.assertEqual(self.profile.read_bytes(), original)

    def test_redacted_report(self):
        self.invoke("configure", "--name", "private-name")
        self.invoke("add", "private-alias", "--command", sys.executable, "--arg=private-arg")
        self.invoke("grant", "private-alias", "private-tool")
        self.invoke("pair", "--oauth-only")
        secret = cli.credential(self.home, self.config())
        with patch("subprocess.Popen") as launch:
            out = self.invoke("diagnose")
            launch.assert_not_called()
        self.assertEqual(json.loads(out)["pairing"], "bound")
        for item in (secret, str(self.home), "private", sys.executable):
            self.assertNotIn(item, out)
        with patch("importlib.metadata.version", return_value="2.0.0"):
            self.invoke("diagnose", expected=1)
        self.profile.write_text("private-raw-invalid")
        out = self.invoke("diagnose", expected=1)
        self.assertNotIn("private", out)
        self.assertEqual(json.loads(out)["profile"], "invalid")

    def test_no_accidental_unattended_grant(self):
        self.invoke("add", "demo", "--command", sys.executable)
        err = StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            cli.main(["--home", str(self.home), "grant", "demo", "sensitive", "--a"])
        self.assertNotIn("sensitive", err.getvalue())
        self.assertNotIn("tools", self.config()["servers"]["demo"])


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_live_alias_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            cli.initialize(home, "https://relay.example", "test", demo=True)
            cli.pair(home, cli.read_config(home), bearer=False)

            def listing():
                with redirect_stdout(StringIO()) as output:
                    self.assertEqual(cli.main(["--home", directory, "servers"]), 0)
                return output.getvalue()

            async def run(origin, device, token, servers, approve, stop, on_connection):
                on_connection(True)
                async with Manager(servers, approve) as manager:
                    self.assertIn("demo stdio idle", listing())
                    await manager.dispatch("tools/list", {})
                    async with asyncio.timeout(5):
                        while "demo stdio connected" not in listing():
                            await asyncio.sleep(0.1)
                    self.assertEqual(json.loads((home / "sessions.json").read_bytes()), ["demo"])
                async with asyncio.timeout(5):
                    while "demo stdio idle" not in listing():
                        await asyncio.sleep(0.1)

            with patch("gateway.agent.run", run):
                await cli.serve(home)
            self.assertFalse((home / "sessions.json").exists())

    async def test_lazy_sessions(self):
        servers = {"demo": cli.demo_server()}
        with track_sessions() as counts:
            async with Manager(servers, None) as first:
                self.assertFalse(counts)
                await first.dispatch("tools/list", {})
                self.assertEqual(counts, {"demo": 1})
                async with Manager(servers, None) as second:
                    await second.dispatch("tools/list", {})
                    self.assertEqual(counts, {"demo": 2})
                self.assertEqual(counts, {"demo": 1})
            self.assertFalse(counts)
