"""No network requests and no real profile."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from gateway import cli, connect


class Registration(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name)
        self.url = "https://relay.invalid"
        self.redirect = "https://client.invalid/callback"
        cli.initialize(self.home, self.url, "pc", demo=True)
        self.config = cli.read_config(self.home)
        cli.pair(self.home, self.config, bearer=False)
        self.args = ["--home", str(self.home)]

    def test_invalid_callbacks(self):
        for value in ["http://client.invalid/", "https://client.invalid/#",
                      "https://a@client.invalid/x", "https://client.invalid/?code=bad",
                      self.redirect + "/%2e.", "https://*.invalid/cb", self.redirect + "\n"]:
            with self.assertRaises(ValueError):
                connect.register(self.home, value)
        self.assertFalse((self.home / "oauth.bin").exists())

    def test_registration_bound_to_agent(self):
        rows = connect.register(self.home, self.redirect)
        self.assertEqual(rows, connect.register(self.home, self.redirect))
        with self.assertRaises(ValueError):
            connect.register(self.home, self.redirect + "/")
        raw = json.loads(cli.vault.load(self.home / "oauth.bin"))
        self.assertNotIn(raw["secret"], json.dumps(rows))
        self.assertNotIn(cli.credential(self.home, self.config), json.dumps(rows))
        self.assertEqual(rows["pc"]["builtin"]["secretHash"], connect.digest(raw["secret"]))
        with patch.object(cli, "credential", return_value="x" * 43), self.assertRaises(ValueError):
            connect.register(self.home, self.redirect)

    def test_unverified_owner(self):
        (self.home/"deployment.json").write_text(json.dumps(dict(protocol=1, mode=connect.CIMD_MODE)))
        with patch("sys.stdout.isatty", return_value=True), patch("sys.stdin.isatty", return_value=True), patch(
                "builtins.input", return_value="REVOKE"), patch.object(
                connect, "check_owner", side_effect=PermissionError), patch.object(httpx, "post") as post:
            with self.assertRaises(PermissionError):
                connect.main(["revoke", *self.args])
            post.assert_not_called()

    def test_console_and_owner(self):
        with patch("sys.stdout.isatty", return_value=False), self.assertRaises(SystemExit):
            connect.main(["show", *self.args])
        output = io.StringIO()
        with patch("sys.stdout", output), patch("sys.stdin.isatty", return_value=True), \
             patch.object(output, "isatty", return_value=True), \
             patch("builtins.input", side_effect=[self.redirect, "no", "r" * 16, "REVOKE"]), \
             patch.object(httpx, "post") as send:
            connect.main(["export", *self.args])
            self.assertTrue((self.home / "oauth-devices.json").is_file())
            connect.main(["show", *self.args])
            send.return_value.json.side_effect = [{"proof": "s" * 22}, {"revoked": True}]
            connect.main(["approve", *self.args])
            connect.main(["revoke", *self.args])
            self.assertEqual([c.args[0] for c in send.call_args_list],
                             [self.url + "/owner/code", self.url + "/owner/revoke"])
            for call in send.call_args_list:
                self.assertFalse(call.kwargs["follow_redirects"])
                self.assertFalse(call.kwargs["trust_env"])
        self.assertNotIn(json.loads(cli.vault.load(self.home / "oauth.bin"))["secret"], output.getvalue())
        self.assertNotIn(cli.credential(self.home, self.config), output.getvalue())
