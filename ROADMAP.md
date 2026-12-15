# Roadmap

## Genesis 0.1 • merged

- [x] Local SDK manager with isolated transport lifetimes, policy-filtered
  tools and resources, cancellations and supervised reconnect.
- [x] Stateful HTTP MCP profile, outbound agent socket, operator pairing,
  revocation procedures, one-time consent and optional status panel.
- [x] Worker, Durable Object, synthetic stdio and HTTP upstreams, real runtime
  loopback TLS, pinned dependencies and Windows/Linux workflow.
- [x] Demo, client templates and operator guides.

## Genesis II • merged

- [x] [33-tool inventory](docs/research/desktop-commander.md) and Linux
  compatibility runs across 24 local names. Keep affected npm tree isolated.
- [x] [2025 task profile](docs/tasks.md) with local bounded retention,
  progress, controlled rejoin, cancellation and large-result reads.
- [x] [Native provider](docs/native.md), argument contracts and launch pins.
- [x] Idle WebSocket restoration, OAuth protected resource, mock issuer
  and [TLS verification](docs/genesis-ii.md).

## Genesis III • review candidate

- [x] Windows CPython 3.12 and 3.13, locked offline kit, repair and uninstall.
- [x] Guided provisioning, local server and permission management.
- [x] Predefined OAuth client, paired owner consent, rotation and revocation.
- [x] SDK discovery and PKCE against the native Worker and task isolation.
- [ ] Independent review of the restricted issuer and deployment wizard.
- [ ] Live ChatGPT linking and refresh after exact callback registration.

## Genesis IV • independent self-hosting (proposed)

See [portable deployment and enrollment requirements](docs/portable-onboarding.md).

- [ ] Independent deployment in each user's own Cloudflare account; reuse own compatible Worker.
- [ ] One-command installation, browser login, deployment, pairing and MCP handoff.
- [ ] Free-tier compatibility, measured quota consumption and hibernation.
- [ ] Repair, restart, upgrade and scoped revocation without routine redeployment.
- [ ] Interactive stdio/HTTP server setup and explicit local grants.
- [ ] [Operator logging and diagnostics](docs/logging.md): readable lifecycle,
  structured tool outcomes, bounded local storage and privacy-safe export.
- [ ] Arbitrary authorized Cloudflare account and compatible HTTPS origin.
- [ ] Independent security review, cross-deployment negative tests, live client
  acceptance and reproducible distribution before advertising availability.

## Release checks requiring an owner

- [ ] Review license and default policy. Check DPAPI under the intended user,
  ACL inheritance, console prompts and Tk window in a disposable Windows VM.
- [ ] Deploy to a dedicated account with synthetic keys. Confirm WSS stability,
  idle behavior, quota use, DNS, key rotation propagation and emergency stop.
- [ ] Test each client and reviewed upstream independently in a restricted
  desktop. Start with echo. Record tool names, observed sizes and versions.
- [ ] Verify actual ChatGPT Plus registration and authentication options.
  Keep direct integration unsupported until a secure flow passes live tests.

## Next engineering decisions

1. Add an independently tested stateless 2026-07-28 profile with bounded
   replay state and explicit isolation, preserving compatibility with 1.x.
2. Verify live issuer interoperability and authorization code flow. Require
   audience, scopes, origin binding and revocation for single-owner deployments.
3. Evaluate Windows job limits and separate process identities, authenticated
   upstream HTTP, resource quotas and client-specific content restrictions.
4. Measure live idle billing and cold wake latency. Plan migration to the
   new MCP Tasks extension before upgrading the Python SDK major version.
