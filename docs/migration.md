# Upgrade from Genesis II

## Keep the existing bearer endpoint

1. Stop the old foreground agent. Keep its checkout and a private backup of
   the original profile. Use the same OS account and device. Do not delete
   the existing environment while its paths are still referenced.
2. In the Genesis III checkout run the following. These commands assume
   the original default profile. For another profile insert `--home DIR`
   before each local CLI action.

   ```powershell
   .\install.cmd
   .\gateway.cmd migrate
   .\gateway.cmd check
   .\gateway.cmd run
   ```

   For the standard demo only, if you moved the checkout or want to retire
   the previous environment, insert `.\gateway.cmd migrate --refresh-demo`
   before check. Review custom executable paths separately.
3. Verify the old endpoint with its existing client. No pairing, cloud
   updates or key rotation are needed to run this way. Roll back by stopping
   the new agent and restoring the prior profile and agent together.

## Add ChatGPT without touching the old Worker

Recommended first. Follow [the wizard](chatgpt.md) in a **different** local
directory using `--home "$HOME\gateway-chat"`. The new origin needs new
keys. The wizard creates a second Worker with only the synthetic echo tool.
The current endpoint remains available to bearer clients. Check combined
account quotas. Do not grant both profiles access to the same live desktop
during testing. If linking fails stop the new agent and revoke its grant.
Cloud resources remain until explicitly retired by their owner.

## Optional conversion at the same origin

Only for a reviewed **single-device** Worker you administer, after explicit
approval. It replaces static bearer access. Do not use this procedure with
a shared verifier map, staged traffic or unknown account. Keep the previous
Worker release, settings and original devices.json in a private backup.
Keep both SQLite migrations when rolling code forward. Never delete an
object class to switch authentication modes.

1. Stop the agent. Confirm the profile, exact origin, device and trusted
   callback displayed by ChatGPT. Run `.\gateway.cmd connect export` for
   the existing default profile. For another profile append `--home DIR`.
   This writes oauth-devices.json with one registration and preserves
   the paired agent key. It does not publish anything. When changing
   a callback after discovery, privately archive any earlier export first.
   ROTATE replaces the OAuth registration and archives the local previous
   client. Keep it private. Never restore a leaked credential.
2. Using the manual [relay procedure](relay.md), verify the authenticated
   Wrangler account, Worker name and exact workers.dev origin. In relay/
   run `wrangler whoami`, `wrangler deploy --dry-run` and only after review
   `wrangler deploy`. Check that Device and Authorization are bound.
   The new code still accepts the old bearer configuration. For a wizard
   Worker already running this build, skip code deployment and select the
   generated Worker by its exact name in the following command. The
   wizard login is separate from a manual Wrangler login.
3. From a private PowerShell session in relay/, set the profile directory
   and verified Worker name. Replace the placeholder before proceeding.

   ```powershell
   $ProfileDir = "$HOME\.remote-mcp-gateway"
   $WorkerName = "REPLACE-WITH-VERIFIED-NAME"
   Get-Content -Raw "$ProfileDir\oauth-devices.json" | wrangler secret put DEVICES --name $WorkerName
   ```

   This replaces the **entire** map. Check that discovery is now available
   and old bearer access fails after propagation. Restart the agent, run
   `connect show` using the same profile and [complete linking](chatgpt.md).
   If conversion fails, stop the agent, revoke OAuth if available, and
   restore the known-good static devices.json using the same secret
   command with the original filename. Keep the dual-mode code deployed.
   Verify the original client and wait for propagation. The automatic
   wizard deliberately cannot update or roll back a running Worker.
