# Dependency audit and reproduction

The supported lock targets **CPython 3.12 x64**, Windows and modern glibc Linux (tested locally on Linux). The two runtime roots are the official MCP SDK 1.x and aiohttp. Only 1.x has been tested here. The manager uses SDK internals for lifecycle and cancellation, so review those hooks when updating. The tests use the same Python environment and Node's built-in test runner.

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
The existing pure Python fallback wheels may be selected for aiohttp and
other optional native accelerators; their performance is not assumed equal.
Windows 3.13 is a candidate until the new matrix job passes installation and
regression checks. Linux 3.13, free-threaded builds and 3.11 are not validated.
Never bypass hash checking if another wheel is required.

### Offline installation when PyPI discovery fails

The Windows 3.13 CI job builds a wheelhouse from the existing hash-locked
requirements and validates offline dependency resolution. Download the
`wheelhouse-windows-cp313-x64` artifact from the successful run for the
same commit you checked out. Extract the archive into a local `wheelhouse`
directory, then run from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pip install --no-index --find-links .\wheelhouse --require-hashes -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

The artifact is not a new source of trust: pip must verify every wheel
against the committed lock. Do not install from an unsuccessful or unrelated
run or bypass the hashes. Wheels are not committed to Git. Local index
failures do not establish their cause or imply a package is unavailable globally.
