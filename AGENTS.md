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
  `node --test relay/worker.test.mjs`. On Linux also exercise
  `bash tools/test-workerd.sh` after reviewing its download and checksum.
  Run `python tools/audit_lock.py` online. Update docs, security assumptions,
  roadmap and evidence for any behavior change.
* Keep code, commits and operator docs in English. Report measured results,
  limitations and pending owner actions in Russian to the project owner.
