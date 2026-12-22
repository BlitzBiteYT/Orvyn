"""Frozen entry point, including the fixed SSH gateway and offline child processes."""

import sys

from orvyn import cli, gateway, sandbox, simulation

if sys.argv[1:4] == ["-I", "-m", "orvyn.gateway"]:
    del sys.argv[1:4]
    raise SystemExit(gateway.main())
if sys.argv[1:2] == ["--isolated-child"]:
    sandbox.main(sys.argv[2:])
    raise SystemExit(0)
if sys.argv[1:2] == ["--simulation-child"]:
    simulation.child()
    raise SystemExit(0)
if sys.argv[1:3] == ["-m", "orvyn"]:
    del sys.argv[1:3]
raise SystemExit(cli.main())
