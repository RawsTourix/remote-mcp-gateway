# Install the local gateway

For automatic provisioning start with the [Windows quick start](../README.md).
This page covers standalone environment management.

Use a trusted, complete checkout on a local disk in a directory writable
only by your Windows account and administrators. Keep the checkout after
installation. Run from its root in an ordinary PowerShell window.

```powershell
.\install.cmd
```

You should see **Ready** or **Already installed** and confirmation that
dependency and MCP checks passed. Run `.\gateway.cmd --help` or return to
the [first-run instructions](../README.md). No activation, execution policy
change, global pip install or administrative privileges are required.

- Requires standard 64-bit x86 [CPython for Windows](https://www.python.org/downloads/windows/)
  3.12 or 3.13 with venv and ensurepip. Use a trusted PATH and launcher.
  The installer probes PATH's python.exe first. If unsuitable, it tries
  the Python launcher's 3.13 then 3.12. Use
  `py -3.12 -I tools/install.py` to explicitly select 3.12, for example
  when using an offline kit for that version. Keep the selected Python
  installed. Free-threaded builds and ARM64 are outside this matrix.
- Installation uses the committed lock. The only server started by the
  installer is the checkout's synthetic stdio echo fixture. It requires
  no user profile, connection to a relay or real credentials.
- `.\gateway.cmd` runs the verified environment. `deploy` and `connect`
  select the corresponding gateway modules. Deployment tooling is separate
  from Python installation.
- On glibc Linux x64 use `python3.12 -I tools/install.py`, then
  `.gateway-runtime/env/bin/python -I tools/launch.py --help`. Use the
  same installer flags as Windows. Some distributions package venv separately.

## Troubleshooting and offline installation

A normal install uses PyPI over HTTPS with retries, bounded waiting, no pip
cache and no user pip configuration. Hash and wheel-only requirements always
apply. If the index is unavailable, use the matching ZIP from the successful
[Gateway workflow](https://github.com/RawsTourix/remote-mcp-gateway/actions/workflows/ci.yml)
for the exact reviewed commit. Artifacts expire after seven days and GitHub
may require sign-in. Windows recognizes these filenames at the checkout root.

| CPython | Artifact |
| --- | --- |
| 3.12 | `wheelhouse-windows-cp312-x64.zip` |
| 3.13 | `wheelhouse-windows-cp313-x64.zip` |

Keep the ZIP intact and run `.\install.cmd` again. For an arbitrary archive
location, use the following form.

```powershell
.\install.cmd --offline --wheelhouse "D:\Downloads\wheelhouse-windows-cp313-x64.zip"
```

An explicit ZIP implies offline mode. `--offline` alone blocks PyPI even
when the matching local archive is missing. A damaged ZIP stops installation.
Remove it before retrying online. Each wheel is checked against the lock
before pip runs and pip enforces package hashes and platform compatibility.
There is no reviewed, immutable release manifest in this checkout. Automatic
network retrieval of mutable release assets is therefore disabled. See
[dependencies](dependencies.md) to prepare an offline kit on a connected host.

## Update, recover and remove

Stop the running agent with `.\gateway.cmd stop` and wait for exit.
Keep a private backup of the profile before changing versions. Update the
checkout to the reviewed version. Run `.\install.cmd` again.

- The installer compares Python and lock fingerprints, runs pip check,
  verifies every applicable pin, imports MCP, httpx and aiohttp, discovers
  the fixture and calls its echo tool. An invalid or incomplete environment
  triggers a rebuild. `.\install.cmd --repair` forces one.
- The reserved `.gateway-runtime` directory contains a lock, marker and
  managed venv. The former environment is moved aside during replacement
  and restored on failure. An interrupted replacement is recovered on
  rerun. Use a local filesystem and keep all personal files outside it.
  A failed update may require restoring the prior checkout to use the
  restored environment.
- Earlier manual environments such as `.venv` remain separate. Use
  `.\gateway.cmd migrate` to check an existing profile and
  `.\gateway.cmd migrate --refresh-demo` only for a standard demo pointing
  to an old interpreter or checkout. Review other external executable paths.
- `.\install.cmd --uninstall` removes managed environments. It preserves
  profiles, credentials, external servers, the checkout, offline archives
  and the installer lock and marker. Revoke cloud access separately before
  retiring a device. Local uninstall cannot revoke cloud credentials.
- Hash checks cover downloaded dependencies. Local administrators or code
  running as your account could replace Python, installed modules or this
  checkout. If tampering is suspected, use a fresh trusted checkout and
  interpreter. Reusing the environment executes installed code.

## Distribution decision

The source launcher shares the system interpreter and supports inspecting
and repairing wheels individually. On the Linux 3.12 test machine the wheel
directory was about 12 MiB and the installed environment about 67 MiB.
These are local filesystem measurements. Windows wheels differ.

A standalone Windows distribution would remove the Python prerequisite.
It would also ship an interpreter, native extensions and runtime libraries,
need a separate signed build and security update pipeline, and need explicit
testing of stdio child startup because the demo uses the current Python
executable. Bundling would add platform-specific build inputs and require
repeated reproducibility checks for each architecture. No Windows bundle size
or signing behavior has been measured. This version keeps the source launcher.
