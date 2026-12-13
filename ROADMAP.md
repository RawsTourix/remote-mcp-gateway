# Roadmap

## Genesis 0.1 • review candidate

- [x] Local SDK manager with isolated transport lifetimes, policy-filtered
  tools and resources, cancellations and supervised reconnect.
- [x] Stateful HTTP MCP profile, outbound agent socket, operator pairing,
  revocation procedures, one-time consent and optional status panel.
- [x] Worker, Durable Object, synthetic stdio and HTTP upstreams, real runtime
  loopback TLS, pinned dependencies and Windows/Linux workflow.
- [x] Demo, client templates and operator guides.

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
2. Evaluate an external standards-based OAuth provider for ChatGPT. Require
   audience, scopes, per-user routing and revocation before multi-user use.
3. Evaluate Windows job limits and separate process identities, authenticated
   upstream HTTP, resource quotas and client-specific content restrictions.
4. Measure idle costs before considering Durable Object hibernation. Preserve
   fail-closed session invalidation through restarts.

## Desktop Commander interoperability research

- [x] Inventory 33 Remote Desktop Commander app tools and map ownership and priority ([capability map](docs/research/desktop-commander.md)).
- [ ] Execute the 24 device tools against a pinned upstream in an isolated Windows test environment.
- [ ] Define asynchronous remote-call lifecycle, cancellation, ownership and result retention without retrying uncertain side effects.
- [ ] Verify client-specific approval UX and bounded large/binary results.
