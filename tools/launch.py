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
runpy.run_module(module, run_name="__main__", alter_sys=True)
