"""Local policy edits and allowlisted diagnostics. No network or process probes."""

from importlib import metadata
import json
import hashlib
import os
from pathlib import Path
import re
import sys
import tempfile

from . import secrets as vault


PAIRING_FILES = ("agent.bin", "oauth.bin", "previous-oauth.bin",
                 "devices.json", "registration.json", "oauth-devices.json")


def has_pairing(home):
    return any(os.path.lexists(home / key) for key in PAIRING_FILES)


class Guidance(Exception):
    """Only use with fixed, safe operator messages."""


def add_commands(commands):
    configure = commands.add_parser("configure", help="edit device settings while stopped")
    configure.add_argument("--origin")
    configure.add_argument("--device")
    configure.add_argument("--name", help="private display name")
    migrate = commands.add_parser("migrate", help="verify an existing profile in place")
    migrate.add_argument("--refresh-demo", action="store_true",
                         help="point the standard demo to this Python and checkout")
    commands.add_parser("servers", help="list configured servers, sessions and grants")
    commands.add_parser("diagnose", help="print a redacted JSON health report")
    add = commands.add_parser("add", help="register a server with no grants")
    add.add_argument("alias")
    transport = add.add_mutually_exclusive_group()
    transport.add_argument("--import-from", type=Path, help="review one mcpServers entry by alias")
    transport.add_argument("--native", type=Path, help="dedicated local text workspace")
    add.add_argument("--write", action="store_true")
    add.add_argument("--jobs", action="store_true")
    transport.add_argument("--command", dest="program", help="absolute executable path")
    transport.add_argument("--url", help="literal loopback URL with port")
    add.add_argument("--arg", dest="arguments", action="append", default=[],
                     help="repeat --arg=VALUE for each non-secret argument")
    add.add_argument("--sha256", help="expected executable digest")
    for command, description in (("remove", "remove a server and all its grants"),
                                 ("grant", "enable one tool with confirmation by default"),
                                 ("deny", "remove one tool and its background grant")):
        cmd = commands.add_parser(command, help=description)
        cmd.add_argument("alias")
        if command != "remove":
            cmd.add_argument("tool")
        if command == "grant":
            cmd.add_argument("--allow", action="store_true",
                             help="permit unattended calls, retaining argument constraints")


def validate_name(name):
    if not isinstance(name, str) or not name.isprintable() or not 1 <= len(name.strip()) <= 64:
        raise Guidance("Use a printable display name of 1 to 64 characters.")
    if name != name.strip():
        raise Guidance("Remove leading and trailing whitespace from the display name.")


def replace_json(path, data):
    """Stage privately on the same filesystem, then atomically publish."""
    fd, filename = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(json.dumps(data, indent=2, allow_nan=False).encode())
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(filename, path)
    finally:
        Path(filename).unlink(missing_ok=True)


def review(args):
    from .manager import Manager
    from .cli import distinct_keys

    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Guidance("Use a private terminal to review the server.")
    if args.arguments or args.sha256 or (not args.native and (args.write or args.jobs)):
        raise Guidance("Use only the selected transport settings.")
    if args.import_from:
        with args.import_from.open("rb") as stream:
            raw = stream.read(1048577)
        if len(raw) > 1048576:
            raise Guidance("Configuration exceeds 1 MiB.")
        item = json.loads(raw, object_pairs_hook=distinct_keys)["mcpServers"][args.alias]
        if not isinstance(item, dict):
            raise Guidance("Expected one MCP server object.")
        kind = item.pop("type", "http" if "url" in item else "stdio")
        allowed = {"stdio": {"command", "args"}, "http": {"url"}, "streamable-http": {"url"}}
        if kind not in allowed or not item or item.keys() - allowed[kind]:
            raise Guidance("Import only command/args or loopback URL. Remove secrets and extra fields.")
    elif args.native:
        from native.files import Workspace
        root = args.native.absolute()
        Workspace(root, args.write).close()
        script = Path(__file__).resolve().parents[1] / "native/server.py"
        item = dict(command=sys.executable, args=["-I", str(script), "--root", str(root)])
        if args.write:
            item["args"].append("--write")
        if args.jobs:
            item["args"].append("--jobs")
    else:
        value = input("Absolute executable or loopback MCP URL: ").strip()
        if value.startswith(("https://", "http://")):
            item = dict(url=value)
        else:
            item = dict(command=value, args=[])
            while value := input("Non-secret argument (blank to finish): "):
                item["args"].append(value)
    Manager({args.alias: item}, None)
    if "command" in item:
        with Path(item["command"]).open("rb") as stream:
            item["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    print("Private review. Arguments are stored as plain text. Never include credentials.")
    print(json.dumps(item, ensure_ascii=True))
    if input("Type ADD to save without launching or granting tools: ") != "ADD":
        raise Guidance("Cancelled.")
    return item


def edit(home, config, args, validate, demo):
    from .manager import Manager, _verify_program

    servers = config["servers"]
    if args.command == "configure":
        changes = {key: getattr(args, key) for key in ("origin", "device", "name")
                   if getattr(args, key) is not None}
        if not changes:
            raise Guidance("Choose --name, --origin or --device.")
        if "name" in changes:
            validate_name(changes["name"])
        if any(changes.get(key, config[key]) != config[key] for key in ("origin", "device")):
            if has_pairing(home):
                raise Guidance("Paired identity is fixed. Use --name or create another --home.")
        config.update(changes)
        validate(config["origin"], config["device"])
    elif args.command == "migrate":
        if not args.refresh_demo:
            Manager(servers, None)
            print("Profile compatible. No files changed.")
            return
        entry = servers.get("demo", {})
        argv = entry.get("args")
        if not (isinstance(argv, list) and len(argv) == 1
                and Path(argv[0]).parts[-2:] == ("tests", "upstream_fixture.py")
                and set(entry) == {"command", "args", "tools", "resources"}
                and entry["resources"] == [] and set(entry["tools"]) <= {"echo"}):
            raise Guidance("Only the standard unpinned demo can be refreshed.")
        replacement = demo()
        entry.update(command=replacement["command"], args=replacement["args"])
    elif args.command == "add":
        if args.alias in servers:
            raise Guidance("Alias already registered. Choose another alias.")
        if args.program is None and args.url is None:
            entry = review(args)
        elif args.write or args.jobs:
            raise Guidance("Use --native for workspace options.")
        elif args.url is not None:
            if args.arguments or args.sha256 is not None:
                raise Guidance("Arguments and digests require --command.")
            entry = {"url": args.url}
        else:
            entry = {"command": args.program, "args": args.arguments}
            if args.sha256 is not None:
                entry["sha256"] = args.sha256
            else:
                Manager({args.alias: entry}, None)
                with Path(entry["command"]).open("rb") as stream:
                    entry["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
        servers[args.alias] = entry
        Manager(servers, None)
        if "command" in entry:
            _verify_program(entry)
            if not os.access(entry["command"], os.X_OK):
                raise Guidance("Executable inaccessible.")
    elif args.alias not in servers:
        raise Guidance("Unknown server. Run servers first.")
    elif args.command == "remove":
        del servers[args.alias]
    elif args.command in ("grant", "deny"):
        entry = servers[args.alias]
        tools = entry.setdefault("tools", {})
        if args.command == "grant":
            action = "allow" if args.allow else "ask"
            if isinstance(tools.get(args.tool), dict):
                tools[args.tool]["action"] = action
            else:
                tools[args.tool] = action
        else:
            if args.tool not in tools:
                raise Guidance("Tool already denied.")
            del tools[args.tool]
            if args.tool in entry.get("background", []):
                entry["background"].remove(args.tool)
    else:
        raise ValueError("unknown edit")

    Manager(servers, None)
    replace_json(home / "config.json", config)
    print("Profile updated. Run check before starting.")


def list_servers(home, config, state):
    from .manager import Manager

    servers = config["servers"]
    Manager(servers, None)
    online = []
    snapshot = home / "sessions.json"
    if state.startswith("running") and snapshot.exists():
        vault.check(snapshot)
        online = json.loads(snapshot.read_bytes())
    if not servers:
        print("No servers configured.")
    for alias, entry in servers.items():
        transport = "stdio" if "command" in entry else "HTTP"
        print(alias, transport, "connected" if alias in online else "idle",
              "resources", len(entry.get("resources", [])))
        for tool, rule in entry.get("tools", {}).items():
            mode = rule if isinstance(rule, str) else rule["action"] + " constrained"
            if tool in entry.get("background", []):
                mode += " background"
            print(" ", tool, mode)


def diagnose(home, read_config, credential, status):
    # Never include profile strings, paths, environment, arbitrary versions or errors.
    report = dict(python=".".join(map(str, sys.version_info[:3])),
                  bits=64 if sys.maxsize > 2**32 else 32,
                  platform=sys.platform, process="unknown", profile="invalid",
                  pairing="unknown", packages={})
    ok = True
    for package in ("mcp", "aiohttp", "httpx"):
        try:
            version = metadata.version(package)
            if not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,4}){1,3}", version):
                version = "unknown"
        except Exception:
            version = "missing"
        report["packages"][package] = version
        if version in ("missing", "unknown") or package == "mcp" and version != "1.30.0":
            ok = False
    try:
        vault.check(home, directory=True)
        from .events import summary
        report.update(summary(home))
        report["process"] = status(home)
        config = read_config(home)
        report["profile"] = "readable"
        if os.path.lexists(home / "agent.bin"):
            report["pairing"] = "invalid"
            credential(home, config)
            report["pairing"] = "bound"
        else:
            report["pairing"] = "absent"
        from .manager import Manager, _verify_program

        servers = config["servers"]
        Manager(servers, None)
        report["profile"] = "valid"
        report["servers"] = len(servers)
        report["executables"] = "invalid"
        for entry in servers.values():
            if "command" in entry:
                _verify_program(entry)
                if not os.access(entry["command"], os.X_OK):
                    raise PermissionError
        report["executables"] = "ok"
    except Exception:
        ok = False
    print(json.dumps(report, sort_keys=True))
    return 0 if ok else 1
