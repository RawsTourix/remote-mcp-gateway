# Deploy a separate Cloudflare relay

Use the [Windows installer](install.md) and Node.js 24 LTS x64 including npm.
Wrangler requires Node 22.19.0 or later. Use a trusted Node installation on
PATH. No global Wrangler or Cloudflare API key is needed. On Linux use
`python -m gateway.deploy` from the installed environment in place of
`.\gateway.cmd deploy`.

In the intended Cloudflare account, open Workers & Pages and check that the
account already has a [workers.dev subdomain](https://developers.cloudflare.com/workers/configuration/routing/workers-dev/).
If missing, choose a unique subdomain in the dashboard first. The wizard
never changes this account-wide setting. Review the [Workers limits](https://developers.cloudflare.com/workers/platform/limits/)
and [SQLite Durable Object pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/)
before publishing. A public endpoint can consume quota even from unwanted
requests. This deployment needs no KV, D1, external IdP or custom domain.

## Prepare

Open PowerShell in the project. The examples keep Genesis II untouched
and use a **new**, private directory outside the repository. If you choose
a different path, use it for every subsequent agent and connection command.

```powershell
.\gateway.cmd deploy login
.\gateway.cmd deploy prepare --device study --home "$HOME\gateway-chat"
```

1. Approve Wrangler in your browser. The wizard requests account and user
   read plus Workers Scripts write. Login creates a **separate** deployment
   credential. It is independent of the local agent and the ChatGPT client.
2. If multiple accounts are listed, choose the intended one and repeat
   prepare with `--account` followed by the listed account ID.
3. Use a short device ID of 1–48 lowercase ASCII letters, digits or hyphens.
   Read the proposed URL. Follow [ChatGPT setup](chatgpt.md) to obtain the
   exact callback before continuing. If the form does not reveal one, stop.
4. Prepare checks the [subdomain](https://developers.cloudflare.com/api/workers/subdomains/methods/get/),
   generates a random Worker name and runs Wrangler's local dry run.
   It creates an echo-only profile, a unique agent token, a client ID and
   secret, and a local deployment plan. It issues no Worker writes.

For a local build check alone, run `.\gateway.cmd deploy check` without
login. This uses a synthetic account and temporary profile. npm needs registry
access on a cold cache. This check does not validate permissions, DNS or quota.

## Apply and verify

```powershell
.\gateway.cmd deploy apply --home "$HOME\gateway-chat"
```

Check the account ID and URL. **Typing CREATE starts real publication.**
The wizard revalidates the configured origin, local credentials and source
digests, repeats the build and calls the Cloudflare
[create Worker API](https://developers.cloudflare.com/api/workers/methods/create/)
first. If reservation fails, it does not call deploy. The only accepted
names start with `gateway-` followed by 24 random hexadecimal characters.
No option targets a running Worker. Keep the account free of concurrent
edits during publication. Reservation, upload and secret provisioning are
separate operations.

The staged copy of [wrangler.toml](../relay/wrangler.toml) pins the account
and creates the SQLite Device and Authorization Durable Object migrations.
Preview URLs and Worker observability are disabled. Until
[secret bulk](https://developers.cloudflare.com/workers/wrangler/commands/workers/)
sets DEVICES, the relay denies access. Only registration metadata and
SHA-256 verifiers are passed on stdin. The wizard verifies the public
resource and authorization metadata via HTTPS without redirects. For a
read-only check after propagation, run

```powershell
.\gateway.cmd deploy verify --home "$HOME\gateway-chat"
```

Then [start the agent and finish the ChatGPT form](chatgpt.md). Successful
metadata discovery does not establish that the agent is online or that a
particular client accepts OAuth.

## Recovery and security

* Login uses [Wrangler OAuth](https://developers.cloudflare.com/workers/wrangler/commands/general/)
  and the default browser with a localhost callback on port 8976. Use a
  trusted desktop. The pinned CLI's credential file is preserved under
  `~/.remote-mcp-cloudflare/cloudflare.bin`. Windows uses the Wrangler
  keyring backend and an additional user DPAPI wrapper. POSIX uses a private
  directory and file permissions only. Protect these files and the OS
  account. The owner can revoke Wrangler's grant in Cloudflare. Check the
  impact on other sessions first.
* Use one setup at a time. Worker calls ignore inherited API endpoint, token,
  proxy and Node override variables. Registry downloads can use an HTTPS
  proxy and enterprise CA. The credentialed steps require direct HTTPS.
  Wrangler disk logs and metrics are disabled. Do not paste secrets into
  arguments, logs or support reports.
* On an interrupted prepare, preserve the directory privately and start with
  a new empty one. After a deployment attempt, a local marker prevents
  accidental reapplication. Inspect the **new** Worker only, check its
  bindings and run verify. If provisioning failed, keep the old deployment,
  review any partial Worker in the dashboard and use a new profile. No
  automatic deletion or rollback occurs.
* For an existing Bearer deployment use [the migration notes](migration.md).
  This wizard intentionally generates independent credentials for a separate
  Worker. Never transfer an existing agent credential to a new origin.
* Tooling is pinned in [package-lock.json](../tools/wrangler/package-lock.json).
  Each run stages a fresh npm tree with lifecycle scripts disabled and
  integrity-checked packages, including the Windows keyring binding.
  The wizard reports fixed stage names, elapsed time every five seconds
  during subprocess waits, completion and the 240-second tool timeout.
  Raw npm/Wrangler output remains private because it can contain credentials.
  A timeout reports the affected stage; it never retries an ambiguous write.
  Recheck with `npm audit --prefix tools/wrangler`,
  `python -m unittest tests.test_deploy -v` and
  `python -m gateway.deploy check`. The automated API tests simulate
  account lookup, reservation, publication, failure and metadata discovery.
  They do not sign into Cloudflare or publish a Worker.

## One-command ChatGPT trial

`setup.cmd` combines installation and `gateway.cmd deploy setup`. With
the default new profile and a saved login it does not prompt for callback or
credentials, and stages Wrangler only once per run. It still requires CREATE
before publication and never overwrites an existing Worker. For prepared
but unpublished profiles, use deploy apply explicitly. For an attempted
publication, use deploy verify; do not automatically retry.
