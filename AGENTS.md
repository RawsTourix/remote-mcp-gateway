# Engineering rules

* Work on branches. Open a reviewed PR. Obtain owner approval before merge,
  deployment, real credential changes or workstation access.
* Keep the local agent Python-first and outbound-only. Preserve one principal
  per device, deny-by-default local policy, unique pairing keys, no redirects
  and one-shot console confirmation. Treat relay, schemas and tool output as
  untrusted. Never log arguments, secrets, raw exceptions or message bodies.
* Use synthetic data, temporary directories and loopback for automated tests.
  Do not run unreviewed upstream binaries. Verify pin and hash changes on
  Windows and Linux. Review SDK internals when upgrading.
* Run `python -m pip check`, `python -m unittest discover -v` and
  `node --test relay/worker.test.mjs relay/oauth.test.mjs relay/issuer.test.mjs`. On Linux also exercise
  `bash tools/test-workerd.sh` after reviewing its download and checksum.
  Run `python tools/audit_lock.py` online. Update docs, security assumptions,
  roadmap and evidence for any behavior change.
* Keep code, commits and operator docs in English. Report measured results,
  limitations and pending owner actions in Russian to the project owner.

* Preserve the separation between synchronous sessions, background tasks
  and provider handles. No automatic retries of ambiguous writes. Keep
  provider fixtures isolated and never run the optional Desktop Commander
  probe on a workstation. Review [its audit](docs/research/practical.md).
* Test bearer and OAuth separately, including revocation and wrong principals.
  Never retain payloads in Durable Object attachments. Verify the real
  workerd path when modifying serialization, authorization or idle behavior.
* Keep deployment preparation read-only in Cloudflare. Never use production
  credentials in tests. Verify the login adapter when upgrading Wrangler.
  Run `python -m gateway.deploy check`, `npm audit --prefix tools/wrangler`
  and `python -I tools/test_install.py wheelhouse` with matching locked wheels.
* Preserve one built-in registration per issuer and exact callbacks from
  client UI. Check code races, owner proof, revocation, cleanup and task
  isolation before changing the authorization or session boundary.
* For consent, cookie, redirect or CSP changes, also run the isolated
  [Chromium check](docs/genesis-iii.md#browser-regression). Keep browser
  tooling out of the agent environment and deployment package.

* Keep CIMD limited to the reviewed exact document and callback, no arbitrary
  URL fetching. Verify metadata failures, public-client token exchange, owner
  proof and legacy regressions; do not treat CIMD as client authentication.
  Test the combined setup flow without any real Cloudflare credentials.

* For Genesis IV use a disposable home, never a live default profile. Keep
  setup create-only and require proof before sending the agent key. Run
  test_events, test_deploy, test_operator and native CIMD in workerd.
  Keep inspection out of conventional logs and diagnostics. Preserve both
  interactive acknowledgement and test coverage for noninteractive refusal.
* Update docs/genesis-iv.md with evidence and pending owner acceptance.
