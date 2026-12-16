"""The real wizard, private synthetic credentials, and no Cloudflare traffic."""

from argparse import Namespace
import contextlib
from io import StringIO
import json
import os
import subprocess
import sys
import time
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import Mock, patch

import httpx

from gateway import cli, deploy, secrets as vault


ACCOUNT = "a" * 32
NAME = "gateway-" + "1" * 24
ORIGIN = "https://" + NAME + ".example.workers.dev"


def tool(*args, data=b""):
    if args == ("whoami", "--json"):
        return json.dumps({"loggedIn": True, "accounts": [{"id": ACCOUNT, "name": "Example"}]})
    if args == ("auth", "token", "--json"):
        return json.dumps({"type": "oauth", "token": "synthetic-cloud-credential"})
    if args in (("deploy", "--dry-run"), ("deploy",), ("secret", "bulk")):
        return b""
    raise AssertionError("Unexpected tool invocation")


def api(method, url, **kwargs):
    if method == "GET" and url.endswith("/workers/subdomain"):
        result = {"subdomain": "example"}
    elif method == "POST" and url.endswith("/workers/workers"):
        result = {"name": kwargs["json"]["name"], "id": "new"}
    else:
        raise AssertionError("Unexpected API request")
    return httpx.Response(200, json={"success": True, "result": result})


class Deployment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.home = self.folder / "home"
        self.output = self.enterContext(contextlib.redirect_stdout(StringIO()))
        self.api = self.enterContext(patch.object(deploy.httpx, "request", side_effect=api))
        self.invoke = Mock(side_effect=tool)
        self.enterContext(patch.object(deploy.secrets, "token_hex", return_value="1" * 24))
        self.args = Namespace(device="office", callback="https://client.example/callback",
                              account=None)
        self.enterContext(patch("sys.stdin.isatty", return_value=True))
        self.enterContext(patch("sys.stdout.isatty", return_value=True))

    def prepare(self):
        deploy.prepare(self.home, self.args, self.folder, self.invoke)

    def apply(self, response="CREATE"):
        with patch("builtins.input", return_value=response):
            deploy.apply(self.home, self.folder, self.invoke)

    def test_fresh_install(self):
        self.prepare()
        self.assertEqual([c.args[0] for c in self.api.call_args_list], ["GET"])
        config = tomllib.loads((self.folder / "wrangler.toml").read_text())
        self.assertEqual(config["account_id"], ACCOUNT)
        self.assertEqual(config["name"], NAME)
        self.assertEqual({b["name"] for b in config["durable_objects"]["bindings"]},
                         {"DEVICES_DO", "AUTH_DO"})
        with patch.object(deploy, "verify") as verify:
            self.apply()
            verify.assert_called_once_with(cli.read_config(self.home))
        self.assertEqual([c.args[0] for c in self.api.call_args_list], ["GET", "GET", "POST"])
        self.assertEqual(self.api.call_args.kwargs["json"]["name"], NAME)
        self.assertFalse(self.api.call_args.kwargs["json"]["logpush"])
        self.assertFalse(self.api.call_args.kwargs["json"]["subdomain"]["enabled"])
        self.assertFalse(self.api.call_args.kwargs["follow_redirects"])
        self.assertEqual(self.invoke.call_args_list[-2].args, ("deploy",))
        self.assertEqual(self.invoke.call_args.args, ("secret", "bulk"))
        body = self.invoke.call_args.kwargs["data"]
        uploaded = json.loads(json.loads(body)["DEVICES"])
        self.assertEqual(set(uploaded["office"]), {"agent", "builtin"})
        self.assertEqual(uploaded["office"]["builtin"]["origin"], ORIGIN)
        for file, key in (("agent.bin", "token"), ("oauth.bin", "secret")):
            value = json.loads(vault.load(self.home / file))[key]
            self.assertNotIn(value, str(self.invoke.call_args_list))
            self.assertNotIn(value, self.output.getvalue())
        self.assertNotIn("synthetic-cloud-credential", self.output.getvalue())

    def test_cimd_prepare_apply_without_manual_registration(self):
        self.args.cimd = True
        self.args.callback = None
        with patch("builtins.input", side_effect=AssertionError("No callback prompt")):
            self.prepare()
        self.assertFalse((self.home / "oauth.bin").exists())
        rows = json.loads((self.home / "devices.json").read_bytes())
        registration = rows["office"]["builtin"]
        self.assertEqual(registration["clientMode"], deploy.connect.CIMD_MODE)
        self.assertEqual(registration["clientId"], deploy.connect.CHATGPT_CLIENT)
        self.assertEqual(registration["redirectUri"], deploy.connect.CHATGPT_CALLBACK)
        self.assertNotIn("secretHash", registration)
        with patch.object(deploy, "verify") as verify:
            self.apply()
            verify.assert_called_once_with(cli.read_config(self.home), cimd=True)
        uploaded = json.loads(json.loads(self.invoke.call_args.kwargs["data"])["DEVICES"])
        self.assertEqual(uploaded, rows)
        self.assertEqual([call.args[0] for call in self.api.call_args_list], ["GET", "GET", "POST"])

    def test_setup_combines_staging_and_starts_only_after_verification(self):
        cloud_home = self.folder / ".remote-mcp-cloudflare-iv"
        cloud_home.mkdir(mode=0o700)
        (cloud_home / "cloudflare.bin").write_bytes(b"synthetic")
        with patch.object(deploy.Path, "home", return_value=self.folder), \
                patch.object(deploy, "wrangler", return_value=self.invoke) as stage, \
                patch.object(deploy, "verify") as verify, \
                patch.object(deploy.cli, "main", return_value=0) as run_agent, \
                patch("builtins.input", return_value="CREATE") as prompt:
            result = deploy.main(["setup", "--home", str(self.home), "--device", "office"])
            self.assertEqual(result, 0)
            stage.assert_called_once()
            verify.assert_called_once_with(cli.read_config(self.home), cimd=True)
            run_agent.assert_called_once_with(["--home", str(self.home), "run"])
            prompt.assert_called_once_with("Type CREATE to publish: ")
            self.assertEqual(deploy.main(["setup", "--home", str(self.home)]), 0)
            stage.assert_called_once()
            self.assertEqual(run_agent.call_count, 2)
        self.assertEqual([call.args[0] for call in self.api.call_args_list], ["GET", "GET", "POST"])

    def test_existing_home_preserved_and_cancel(self):
        self.prepare()
        saved = (self.home / "agent.bin").read_bytes()
        with self.assertRaises(deploy.Failure):
            self.prepare()
        self.assertEqual(saved, (self.home / "agent.bin").read_bytes())
        with self.assertRaises(deploy.Failure):
            self.apply("no")
        self.assertTrue(all(c.args[0] == "GET" for c in self.api.call_args_list))

    def test_fresh_browser_resume_and_account_isolation(self):
        cloud_home = self.folder / ".remote-mcp-cloudflare-iv"
        def first(*args, data=b""):
            if args[0] == "login":
                self.assertEqual(args[1:], ("--scopes", "account:read", "user:read", "workers_scripts:write"))
                vault.store(cloud_home / "cloudflare.bin", b"synthetic")
                return b""
            return tool(*args, data=data)
        self.invoke.side_effect = first
        args = ["setup", "--home", str(self.home)]
        with patch.object(deploy.Path, "home", return_value=self.folder), patch.object(
                deploy, "wrangler", return_value=self.invoke), patch.object(
                deploy, "verify"), patch.object(cli, "main", return_value=0), patch(
                "builtins.input", side_effect=["cancel", "CREATE"]), contextlib.redirect_stderr(StringIO()):
            self.assertEqual(deploy.main(args), 1)
            saved = (self.home / "agent.bin").read_bytes()
            self.assertEqual(deploy.main(args + ["--account", "b"*32]), 1)
            self.assertEqual(deploy.main(args), 0)
            self.assertEqual(saved, (self.home / "agent.bin").read_bytes())
            self.assertEqual(sum(c.args[0]=="login" for c in self.invoke.call_args_list), 1)
            self.assertEqual(sum(c.args[0]=="POST" for c in self.api.call_args_list), 1)

    def test_custom_origin(self):
        self.args.origin = "https://gateway.example.org"
        self.args.name = "private-mcp"
        self.args.cimd, self.args.callback = True, None
        self.prepare()
        self.assertEqual(cli.read_config(self.home)["origin"], self.args.origin)
        with patch.object(deploy, "verify") as verify:
            self.apply()
            verify.assert_called_once_with(cli.read_config(self.home), cimd=True)

    def test_new_account_and_bootstrap_integrity(self):
        missing = httpx.Response(404, json={"errors":[{"code":10007}]})
        self.api.side_effect = [missing, httpx.Response(200, json={
            "success":True, "result":{"subdomain":"private"}})]
        with self.assertRaises(deploy.MissingSubdomain) as error:
            deploy.cloud(self.invoke, ACCOUNT, NAME)
        self.assertEqual(self.api.call_count, 1)
        error.exception.create("private")
        self.assertEqual(self.api.call_args.args[0], "PUT")
        from io import BytesIO
        with patch.object(deploy.urllib.request, "urlopen", return_value=BytesIO(b"damaged")), patch(
                "builtins.input", return_value="y"), self.assertRaisesRegex(deploy.Failure, "integrity"):
            deploy.portable_node(self.folder)

    def test_account_and_name_boundaries(self):
        self.args.account = "b" * 32
        with self.assertRaises(deploy.Failure):
            self.prepare()
        self.api.assert_not_called()
        with self.assertRaises(deploy.Failure):
            deploy.build(self.folder, self.invoke, ACCOUNT, "remote-mcp-gateway")
        with self.assertRaises(deploy.Failure):
            deploy.build(self.folder, self.invoke, ACCOUNT + "\n", NAME)
        with self.assertRaises(deploy.Failure):
            deploy.cloud(Mock(return_value=b'{"loggedIn":false,"accounts":[]}'), None, NAME)

    def test_refuse_plan_or_verifier_changes(self):
        self.prepare()
        path = self.home / "deployment.json"
        plan = json.loads(path.read_bytes())
        path.write_text(json.dumps(dict(plan, build="modified")))
        with self.assertRaises(deploy.Failure):
            self.apply()
        path.write_text(json.dumps(plan))
        (self.home / "devices.json").write_text("{}")
        with self.assertRaises(deploy.Failure):
            self.apply()
        self.assertTrue(all(c.args[0] == "GET" for c in self.api.call_args_list))

    def test_collision_or_redirect_never_upload(self):
        self.prepare()
        for status in (409, 307, 500):
            self.api.side_effect = [api("GET", "/workers/subdomain"), httpx.Response(status)]
            with self.assertRaises(deploy.Failure):
                self.apply()
            self.assertEqual(self.api.call_args.args[0], "POST")
            (self.home / "deployment.started").unlink()
        self.assertFalse(any(c.args == ("deploy",) for c in self.invoke.call_args_list))

    def test_interrupted_deployment_does_not_retry(self):
        self.prepare()
        (self.home / "deployment.started").touch()
        with self.assertRaises(deploy.Failure):
            self.apply()
        self.assertTrue(all(c.args[0] == "GET" for c in self.api.call_args_list))

    def test_probe_metadata(self):
        self.prepare()
        resource = {"resource": ORIGIN + "/v1/office/mcp", "authorization_servers": [ORIGIN]}
        issuer = {"issuer": ORIGIN, "code_challenge_methods_supported": ["S256"],
                  "authorization_endpoint": ORIGIN + "/authorize", "token_endpoint": ORIGIN + "/token"}
        def serve(request):
            self.assertNotIn("authorization", request.headers)
            self.assertEqual(request.url.host, NAME + ".example.workers.dev")
            info = issuer if request.url.path.endswith("authorization-server") else resource
            return httpx.Response(200, json=info)

        client = httpx.Client
        with patch.object(deploy.httpx, "Client", side_effect=lambda **kw: client(
                transport=httpx.MockTransport(serve), **kw)), patch.object(deploy.time, "sleep"):
            deploy.verify(cli.read_config(self.home))
            issuer["issuer"] = "https://other.example"
            with self.assertRaises(deploy.Failure):
                deploy.verify(cli.read_config(self.home))

    def test_environment_and_versions(self):
        with patch.dict(os.environ, {"NODE_OPTIONS": "untrusted", "CLOUDFLARE_API_TOKEN": "hidden",
                                     "WRANGLER_WRITE_LOGS": "true"}), patch(
                "subprocess.run", return_value=Mock(returncode=0, stdout=b"v20.0.0")) as command, patch(
                    "shutil.which", return_value="node"):
            with self.assertRaises(deploy.Failure):
                deploy.wrangler(self.folder, self.home)
            env = command.call_args.kwargs["env"]
            self.assertNotIn("NODE_OPTIONS", env)
            self.assertNotIn("CLOUDFLARE_API_TOKEN", env)
            self.assertEqual(env["WRANGLER_WRITE_LOGS"], "false")

    def test_lock(self):
        packages = json.loads((deploy.TOOLS / "package-lock.json").read_bytes())["packages"]
        for name, package in packages.items():
            if name:
                self.assertRegex(package["integrity"], r"^sha512-")
                self.assertTrue(package["resolved"].startswith("https://registry.npmjs.org/"))
        for name, version in packages[""]["dependencies"].items():
            self.assertEqual(packages["node_modules/" + name]["version"], version)


class DeploymentProgress(unittest.TestCase):
    def test_heartbeat_and_private_output(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(StringIO()) as out:
            with patch.object(deploy, "PROGRESS_INTERVAL", 0.02):
                result = deploy.run(
                    [sys.executable, "-c",
                     "import sys,time; time.sleep(.2); print('private-token'); "
                     "print('private-stderr', file=sys.stderr)"],
                    tmp, progress="Synthetic stage")
            self.assertEqual(result, b"private-token")
            self.assertIn("Synthetic stage: still working", out.getvalue())
            self.assertIn("Synthetic stage: done", out.getvalue())
            self.assertNotIn("private-token", out.getvalue())
            self.assertNotIn("private-stderr", out.getvalue())
            finished = out.getvalue()
            time.sleep(.05)
            self.assertEqual(out.getvalue(), finished)

    def test_timeout_and_failure_are_sanitized(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(StringIO()) as out:
            with patch.object(deploy.subprocess, "run", side_effect=subprocess.TimeoutExpired(
                    ["private-argument"], 240, output=b"private-output")):
                with self.assertRaisesRegex(deploy.Failure, "Synthetic stage timed out") as error:
                    deploy.run(["private-argument"], tmp, progress="Synthetic stage")
                self.assertNotIn("private-argument", str(error.exception))
            with patch.object(deploy.subprocess, "run", return_value=Mock(
                    returncode=42, stdout=b"private-output")):
                with self.assertRaisesRegex(deploy.Failure, r"Synthetic stage failed \(exit 42\)"):
                    deploy.run(["private-argument"], tmp, progress="Synthetic stage")
            self.assertNotIn("private", out.getvalue())
            self.assertNotIn(": done", out.getvalue())
