# Dependency audit and reproduction

The lock targets **CPython 3.12 x64** on Windows and modern glibc Linux and **CPython 3.13 x64** on Windows. See [one-command installation](install.md). The two runtime roots are the official MCP SDK 1.x and aiohttp. Only 1.x has been tested here. The manager uses SDK internals for lifecycle and cancellation, so review those hooks when updating. The tests use the same Python environment and Node's built-in test runner.

```sh
python -m venv .venv
# Activate the virtual environment, then run
python -m pip install -r requirements-test.txt
python -m pip check
python tools/audit_lock.py
```

For offline installs, first run `python -m pip download -r requirements.txt -d wheels` on a machine with the same platform and Python. Transfer the wheels separately, then run `python -m pip install --no-index --find-links wheels -r requirements.txt`. Keep wheels out of Git.

## Initial audit, 2026-12-13

- The preinstalled SDK 1.29.0 and PyJWT 2.13.0 had advisories. Reviewed the [SDK advisory list](https://github.com/modelcontextprotocol/python-sdk/security/advisories/), including cross-origin redirects, tool result schema references and token audience handling. Locked SDK 1.30.0 and [PyJWT 2.15.0](https://github.com/jpadilla/pyjwt/releases/tag/2.15.0). The relay does not depend on JWT or SDK HTTP server authentication.
- Reviewed [aiohttp advisories](https://github.com/aio-libs/aiohttp/security/advisories). For example, the cookie storage issue GHSA-5pv8-vvhc-h7jv was fixed in 3.14.4. The lock selects 3.14.5.
- Checked all 38 pinned Python releases against [PyPI release JSON](https://docs.pypi.org/api/json/). No active advisory was listed in those responses. Verified release SHA-256 values before installation. An isolated Linux environment installed 36 wheels and passed `pip check`. Downloaded and verified 38 Windows-targeted wheels including pywin32 and colorama, then checked their Requires-Dist metadata with Windows markers. This cross-platform check does not execute Windows code.
- The relay uses platform APIs without npm runtime packages. The Python audit does not cover deployment tools, Node itself, the interpreter, separately supplied MCP servers or Cloudflare's infrastructure.

## Updating

Treat the lock as reviewed source. In a clean environment, choose compatible SDK and aiohttp releases. Check both Windows and Linux dependency trees, including extras such as PyJWT crypto. Review upstream release notes and license changes. Replace affected versions and SHA-256 hashes with approved compatible wheels from the release index, rejecting yanked files and source distributions. Run the installation, online audit and full test matrix on both platforms before merging. Never resolve a hash failure by disabling verification.

The online audit checks each pin, including inactive platform markers, for missing or yanked wheels and known advisories. Network errors fail the check. PyPI can lag upstream disclosures. Hashes protect against changes after review and rely on the integrity of the original publisher and index. They cannot rule out malicious code in a reviewed release.

## Windows CPython 3.13 compatibility candidate

The 2026-12-13 operator dry run failed on cffi because the original lock
only approved CPython 3.12 wheels. Added Windows x64 CPython 3.13 wheel
SHA-256 values independently compared with PyPI release file details for
[cffi 2.1.1](https://pypi.org/project/cffi/2.1.1/#files),
[pydantic-core 2.46.4](https://pypi.org/project/pydantic-core/2.46.4/#files),
[pywin32 312](https://pypi.org/project/pywin32/312/#files), and
[rpds-py 2026.6.3](https://pypi.org/project/rpds-py/2026.6.3/#files).
No package versions changed. Existing approved wheels remain in the lock.
For Genesis III we also downloaded the Windows CPython 3.13 x64 native
wheels for aiohttp, frozenlist, propcache, multidict and yarl and verified
each SHA-256 against the corresponding PyPI release JSON before adding
the digest. Approved pure Python fallback wheels remain in the lock.
Linux 3.13, free-threaded builds and 3.11 are outside the validation matrix.
Always check CI for the exact revision to be installed.

## Build and exercise an offline kit

Use the same target interpreter and OS on the connected machine. Start
with an empty wheelhouse. For Windows 3.13 run the following in PowerShell.

```powershell
py -3.13 -m pip download --only-binary=:all: --require-hashes -r requirements.txt -d wheelhouse
py -3.13 -I tools/test_install.py wheelhouse
Compress-Archive -Path .\wheelhouse\*.whl -DestinationPath wheelhouse-windows-cp313-x64.zip
```

For 3.12 use the corresponding launcher version and cp312 filename.
The workflow runs these installer checks on Linux 3.12 and Windows 3.12
and 3.13. Windows jobs upload wheel ZIPs after validation. Transfer the
matching ZIP to the target and follow [offline installation](install.md).
Do not commit wheels. The offline kit contains Python dependencies only.
