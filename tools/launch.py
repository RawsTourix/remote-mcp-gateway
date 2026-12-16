"""Entry point for the managed interpreter. Keep the caller's working directory."""

from pathlib import Path
import runpy
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
module = "gateway.cli"
if sys.argv[1:2] in (["connect"], ["deploy"]):
    module = "gateway." + sys.argv.pop(1)
elif sys.argv[1:2] == ["-m"]:
    if sys.argv[2:3] not in (["gateway.cli"], ["gateway.connect"], ["gateway.deploy"]):
        sys.exit("Expected gateway.cli, gateway.connect or gateway.deploy")
    module = sys.argv[2]
    del sys.argv[1:3]
if "--home" not in sys.argv and not any(a.startswith("--home=") for a in sys.argv):
    if module == "gateway.cli" or module == "gateway.connect":
        sys.argv[1:1] = ["--home", str(Path.home() / ".remote-mcp-genesis-iv")]
runpy.run_module(module, run_name="__main__", alter_sys=True)
