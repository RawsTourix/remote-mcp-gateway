// OAuth protected resource. Authorization, PKCE and token formats belong to
// the pinned authorization server. No token validation decisions are cached.
const scope = "gateway:access";
const metadataPath = "/.well-known/oauth-protected-resource";
const valid = s => typeof s === "string" && /^[!-~]{1,1024}$/.test(s);
const noStore = {"Cache-Control": "no-store"};
const reject = status => new Response(null, {status, headers: noStore});

export function settings(env, principal) {
  const {origin, issuer, endpoint, rsId, secret} = JSON.parse(env.OAUTH);
  const {subject, clientId} = principal;
  if (![origin, issuer, endpoint, rsId, secret, subject, clientId].every(valid))
    throw new Error("Invalid OAuth configuration");
  const service = new URL(issuer);
  const api = new URL(endpoint);
  if (new URL(origin).origin !== origin || !origin.startsWith("https://") ||
      service.protocol !== "https:" || service.origin === origin ||
      api.origin !== service.origin || !api.pathname.startsWith("/") ||
      [origin, issuer, endpoint].some(s => /[?#@\\]/.test(s)))
    throw new Error("Invalid OAuth endpoint");
  return {origin, issuer, endpoint, rsId, secret, subject, clientId};
}

export function metadata(req, env, credentials) {
  const url = new URL(req.url);
  if (!url.pathname.startsWith(metadataPath)) return;
  const match = /^\/v1\/([a-z0-9-]{1,48})\/mcp$/.exec(url.pathname.slice(metadataPath.length));
  const config = match && credentials(env, match[1])?.oauth;
  if (!config || url.origin !== config.origin || url.search || req.method !== "GET")
    return reject(404);
  return Response.json({
    resource: config.origin + "/v1/" + match[1] + "/mcp",
    authorization_servers: [config.issuer],
    scopes_supported: [scope],
    bearer_methods_supported: ["header"]
  }, {headers: noStore});
}

async function claimsFor(config, token) {
  const body = new URLSearchParams({token, token_type_hint: "access_token"});
  // RFC 6749 §2.3.1 form-encode credentials separately before HTTP Basic.
  const encode = value => new URLSearchParams({v: value}).toString().slice(2);
  const basic = btoa(encode(config.rsId) + ":" + encode(config.secret));
  const signal = AbortSignal.timeout(4000);
  const response = await fetch(config.endpoint, {
    method: "POST", body: body.toString(), redirect: "manual", signal,
    headers: {
      "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded",
      "Authorization": "Basic " + basic, ...noStore
    }
  });
  if (response.status !== 200 || !response.body ||
      !/^application\/json(?:;|$)/i.test(response.headers.get("Content-Type") || "")) {
    await response.body?.cancel();
    throw new Error("Introspection unavailable");
  }
  const reader = response.body.getReader();
  const data = new Uint8Array(32768);
  let used = 0;
  for (;;) {
    const {value, done} = await reader.read();
    if (done) break;
    if (value.length + used > data.length) {
      await reader.cancel();
      throw new Error("Excessive response");
    }
    data.set(value, used);
    used += value.length;
  }
  return JSON.parse(new TextDecoder("utf-8", {fatal: true}).decode(data.subarray(0, used)));
}

export async function authorizeClient(req, config, reserved) {
  const url = new URL(req.url);
  if (url.origin !== config.origin) return reject(403);
  const challenge = (status, error) => new Response(null, {status, headers: {
    ...noStore,
    "WWW-Authenticate": 'Bearer resource_metadata="' + config.origin + metadataPath +
      url.pathname + '", scope="' + scope + '"' + (error ? ', error="' + error + '"' : "")
  }});
  const header = req.headers.get("Authorization");
  if (!header) return challenge(401);
  const match = /^Bearer ([A-Za-z0-9._~+/-]{1,8192}={0,2})$/i.exec(header);
  if (!match || reserved) return challenge(401, "invalid_token");
  let c;
  try { c = await claimsFor(config, match[1]); }
  catch { return reject(503); }
  const now = Math.floor(Date.now() / 1000);
  const resource = config.origin + url.pathname;
  if (c?.active !== true || c.iss !== config.issuer || c.sub !== config.subject ||
      c.client_id !== config.clientId || c.token_type?.toLowerCase?.() !== "bearer" ||
      (c.aud !== resource && !(Array.isArray(c.aud) && c.aud.length === 1 && c.aud[0] === resource)) ||
      !Number.isSafeInteger(c.exp) || c.exp <= now || "cnf" in c ||
      ["nbf", "iat"].some(k => k in c && (!Number.isSafeInteger(c[k]) || c[k] > now)))
    return challenge(401, "invalid_token");
  if (typeof c.scope !== "string" || !c.scope.split(" ").includes(scope))
    return challenge(403, "insufficient_scope");
}
