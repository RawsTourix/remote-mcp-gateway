import {profile, serveIssuer, checkAccess} from "./issuer.mjs";
export {Authorization} from "./issuer.mjs";
import {settings, metadata, authorizeClient} from "./oauth.mjs";
const bytes = new TextEncoder();
const MAX = 1024 * 1024;
const object = x => x !== null && typeof x === "object" && !Array.isArray(x);
const validId = x => Number.isSafeInteger(x) || (typeof x === "string" && x.length <= 128);
const empty = (status, extra = {}) => new Response(null, {
  status, headers: {"Cache-Control": "no-store", ...extra}
});

function credentials(env, device) {
  try {
    const rows = JSON.parse(env.DEVICES);
    if (!object(rows) || !Object.hasOwn(rows, device)) return;
    const hashes = new Set();
    for (const [name,row] of Object.entries(rows)) {
      if (!object(row) || ["oauth","client","builtin"].filter(k=>Object.hasOwn(row,k)).length !== 1) return;
      if (Object.hasOwn(row, "builtin")) {
        row.oauth = profile(env);
        if (row.oauth.device !== name) return;
        if (row.oauth.secretHash !== undefined) {
          if (hashes.has(row.oauth.secretHash)) return;
          hashes.add(row.oauth.secretHash);
        }
        row.client = "builtin:" + JSON.stringify(row.oauth);
      } else if (Object.hasOwn(row, "oauth")) {
        row.oauth = settings(env, row.oauth);
        // Private binding input only. Hash before crossing any boundary.
        row.client = "oauth:" + JSON.stringify(row.oauth);
      }
      for (const hash of row.oauth ? [row.agent] : [row.agent, row.client]) {
        if (typeof hash !== "string" || !/^[a-f0-9]{64}$/.test(hash) || hashes.has(hash)) return;
        hashes.add(hash);
      }
    }
    return {...rows[device], hashes};
  } catch { /* missing or malformed secret */ }
}

async function digest(value) {
  const bytesOut = await crypto.subtle.digest("SHA-256", bytes.encode(value));
  return Array.from(new Uint8Array(bytesOut), b => b.toString(16).padStart(2, "0")).join("");
}

const binding = (device, row) => digest(JSON.stringify([device, row.agent, row.client]));
const internalHeader = "X-Gateway-Principal";

async function authorize(req, env, internal = false) {
  const url = new URL(req.url);
  if (url.protocol !== "https:" || req.headers.has("Origin")) return empty(403);
  const match = /^\/v1\/([a-z0-9-]{1,48})\/(agent|mcp|probe)$/.exec(url.pathname);
  if (!match || url.search) return empty(404);
  const [,device,path] = match;
  const probe = path === "probe";
  const agent = path === "agent" || probe;
  const row = credentials(env, device);
  const token = /^Bearer ([\w-]{32,128})$/i.exec(req.headers.get("Authorization") || "");
  let grant;
  const hash = token && await digest(token[1]);
  if (!agent && row?.oauth) {
    if (internal) {
      if (req.headers.has("Authorization") || req.headers.get(internalHeader) !== await binding(device, row))
        return empty(403);
      if (row.builtin) {
        grant=req.headers.get("X-Gateway-Grant");
        if (!grant || !/^[a-f0-9]{64}$/.test(grant)) return empty(403);
      }
    } else if (row.builtin) {
      if (url.origin !== row.oauth.origin) return empty(403);
      grant = await checkAccess(env, row.oauth, token?.[1]);
      if (grant instanceof Response) return grant;
    } else {
      const deny = await authorizeClient(req, row.oauth, row.hashes.has(hash));
      if (deny) return deny;
    }
  } else {
    if (!row || !hash) return empty(401, {"WWW-Authenticate": "Bearer"});
    const expected = row[agent ? "agent" : "client"];
    let diff = 0;
    for (let i = 0; i < hash.length; i++) diff |= hash.charCodeAt(i) ^ expected.charCodeAt(i);
    if (diff) return empty(401, {"WWW-Authenticate": "Bearer"});
  }
  if (probe) {
    const nonce = req.headers.get("X-Gateway-Challenge");
    if (req.method !== "POST" || !/^[a-f0-9]{32}$/.test(nonce || "")) return empty(400);
    return {device, agent, row, nonce};
  }
  if (agent && (req.method !== "GET" || req.headers.get("Upgrade")?.toLowerCase() !== "websocket"))
    return empty(426);
  if (!agent && !["POST", "DELETE"].includes(req.method))
    return empty(405, {Allow: "POST, DELETE"});
  return {device, agent, row, grant};
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const proof = /^\/v1\/([a-z0-9-]{1,48})\/identity$/.exec(url.pathname);
    if (proof) {
      const nonce = req.headers.get("X-Gateway-Challenge");
      const row = credentials(env, proof[1]);
      if (url.protocol !== "https:" || url.search || req.method !== "GET" ||
          req.headers.has("Origin") || !/^[a-f0-9]{32}$/.test(nonce || "") ||
          !row?.builtin || row.oauth.origin !== url.origin ||
          !env.AUTH_DO || !env.DEVICES_DO) return empty(404);
      const value = ["gateway-iv-1", url.origin, proof[1], nonce, row.agent, row.builtin];
      return new Response(await digest(JSON.stringify(value)), {headers: {"Cache-Control":"no-store"}});
    }
    const issuer = await serveIssuer(req, env, credentials);
    if (issuer) return issuer;
    const publicInfo = metadata(req, env, credentials);
    if (publicInfo) return publicInfo;
    if (req.headers.has(internalHeader) || req.headers.has("X-Gateway-Grant")) return empty(403);
    const auth = await authorize(req, env);
    if (auth instanceof Response) return auth;
    if (!auth.agent && auth.row.oauth) {
      // Only this Worker can invoke its private Durable Object binding.
      // Strip the bearer and overwrite any client-provided routing hints.
      const headers = new Headers();
      for (const name of ["Content-Type", "Mcp-Session-Id", "Mcp-Protocol-Version"])
        if (req.headers.has(name)) headers.set(name, req.headers.get(name));
      if (auth.grant) headers.set("X-Gateway-Grant",auth.grant);
      headers.set(internalHeader, await binding(auth.device, auth.row));
      req = new Request(req, {headers});
    }
    return env.DEVICES_DO.getByName(auth.device).fetch(req);
  }
};

// Preserve the interoperable JSON number range across JS and Python. An
// unsafe integer could otherwise silently point a tool at a different record.
function parseWire(data) {
  return JSON.parse(data, (_, value, context) => {
    if (typeof value === "number" && (!Number.isFinite(value) ||
        (Number.isInteger(value) && !Number.isSafeInteger(value)) ||
        (value === 0 && context?.source && /[1-9]/.test(context.source.split(/[eE]/)[0]))))
      throw new RangeError();
    return value;
  });
}

async function parseBody(req) {
  if (req.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() !== "application/json")
    return empty(415);
  if (!req.body || Number(req.headers.get("Content-Length")) > MAX) return empty(413);
  const reader = req.body.getReader();
  let expired = false;
  const timer = setTimeout(() => {
    expired = true;
    void reader.cancel().catch(() => {});
  }, 10000);
  const buffer = new Uint8Array(MAX);
  let n = 0;
  try {
    while (true) {
      const {done, value} = await reader.read();
      if (expired) return empty(408);
      if (done) break;
      if (n + value.length > MAX) {
        await reader.cancel();
        return empty(413);
      }
      buffer.set(value, n);
      n += value.length;
    }
    const rpc = parseWire(new TextDecoder("utf-8", {fatal: true}).decode(buffer.subarray(0,n)));
    if (object(rpc) && rpc.jsonrpc === "2.0" && typeof rpc.method === "string" &&
        rpc.method.length > 0 && rpc.method.length <= 128 &&
        !("result" in rpc || "error" in rpc) && (!("params" in rpc) || object(rpc.params)) &&
        (rpc.method.startsWith("notifications/") ? !("id" in rpc) : validId(rpc.id)))
      return rpc;
  } catch { /* invalid JSON or encoding */ }
  finally { clearTimeout(timer); }
  return empty(400);
}

// Bind agent-side work and hibernation metadata to the complete pairing
// generation. Never transmit tokens, verifiers or OAuth identities to tools.
const generation = (device, row) => digest(JSON.stringify(["agent-v1", device, row.agent, row.client]));

function closeSocket(socket) {
  try { socket.close(1000); } catch { /* already closed */ }
}

// One object per device. Only sessionless sockets are recoverable. The
// session timer prevents normal hibernation while replay state is in memory.
export class Device {
  constructor(ctx, env) {
    this.env = env;
    this.pending = new Map();
    this.readers = 0;
    this.timeout = 35000;
    this.idle = 300000;
    this.ctx = ctx;
    if (ctx) {
      const sockets = ctx.getWebSockets();
      if (sockets.length) ctx.blockConcurrencyWhile(() => this.restore(sockets));
    }
  }

  owns(device) {
    return !this.ctx || this.ctx.id.equals(this.env.DEVICES_DO.idFromName(device));
  }

  async restore(sockets) {
    try {
      if (sockets.length !== 1) throw new Error();
      const [socket] = sockets;
      const {v, device, owner, seq, active} = socket.deserializeAttachment();
      if (v !== 1 || active !== false || !Number.isSafeInteger(seq) || seq < 0 ||
          seq >= Number.MAX_SAFE_INTEGER || typeof device !== "string" ||
          !/^[a-z0-9-]{1,48}$/.test(device) || !this.owns(device)) throw new Error();
      const row = credentials(this.env, device);
      if (!row || owner !== await generation(device, row)) throw new Error();
      this.attach(socket, {device, row, owner}, seq);
    } catch {
      this.socket = undefined;
      for (const socket of sockets) closeSocket(socket);
    }
  }

  checkpoint(active) {
    if (this.ctx) this.socket.serializeAttachment({
      v: 1, device: this.device, owner: this.owner, seq: this.seq, active
    });
  }

  async fetch(req) {
    const auth = await authorize(req, this.env, true);
    if (auth instanceof Response) return auth;
    if (!this.owns(auth.device)) return empty(403);
    if (auth.nonce) {
      if (!this.socket || this.agent !== auth.row.agent || this.client !== auth.row.client)
        return empty(503);
      if (this.pending.size || this.session) return empty(409);
      const id = crypto.randomUUID();
      const rpc = {jsonrpc:"2.0", id, method:"gateway/probe", params:{nonce:auth.nonce}};
      return new Promise(resolve => {
        const timer = setTimeout(() => this.finish(id, empty(504)), this.timeout);
        this.pending.set(id, {resolve, timer, original:0});
        this.send(this.encode(id, rpc));
      });
    }
    if (auth.agent) {
      auth.owner = await generation(auth.device, auth.row);
      return this.upgrade(auth);
    }
    const socket = this.socket;
    if (!socket) return empty(503);
    if (this.device !== auth.device || this.agent !== auth.row.agent || this.client !== auth.row.client) {
      this.detach(socket);
      return empty(503);
    }
    if (this.session && (Date.now() >= this.expires || this.session.grant !== auth.grant)) this.reset();
    const sid = req.headers.get("Mcp-Session-Id");
    if (sid !== null && sid !== this.session?.id) return empty(404);
    if (req.method === "DELETE") {
      if (!sid) return empty(400);
      this.reset();
      return empty(204);
    }
    if (this.readers >= 12) return empty(429);
    this.readers++;
    let rpc;
    try { rpc = await parseBody(req); }
    finally { this.readers--; }
    if (rpc instanceof Response) return rpc;
    if (socket !== this.socket) return empty(503);
    if (rpc.method.startsWith("gateway/")) return empty(403);
    const init = rpc.method === "initialize";
    if (init) {
      if (sid || this.session) return empty(409);
    } else {
      if (!sid) return empty(400);
      if (this.session?.id !== sid) return empty(404);
      if (!this.session.version) return empty(409);
      if (!this.session.initialized && !["ping", "notifications/initialized"].includes(rpc.method))
        return empty(409);
      const version = req.headers.get("Mcp-Protocol-Version");
      if (version && version !== this.session.version) return empty(400);
    }

    const id = crypto.randomUUID();
    const original = rpc.id;
    const notification = original === undefined;
    if (notification) {
      if (rpc.method === "notifications/cancelled") {
        const target = rpc.params?.requestId;
        if (!validId(target)) return empty(400);
        const mapped = this.session.ids.get(target);
        const pending = this.pending.get(mapped);
        if (!pending || pending.cancelled) return empty(202);
        pending.cancelled = true;
        rpc.params = {requestId: mapped};
      } else if (rpc.method === "notifications/initialized") {
        if (this.session.initialized) return empty(202);
        this.session.initialized = true;
        delete rpc.params;
      } else return empty(202);
    } else {
      if (this.pending.size >= 8) return empty(429);
      if (this.session?.ids.has(original)) return empty(409);
      if (this.session?.ids.size >= 16384) return empty(429);
      rpc.id = id;
    }
    const wire = this.encode(id, rpc, auth.grant);
    if (!wire) return empty(413);
    if (init) this.session = {grant: auth.grant, id: crypto.randomUUID(), ids: new Map(), initialSeq: this.seq};
    clearTimeout(this.timer);
    this.expires = Date.now() + this.idle;
    this.timer = setTimeout(() => this.reset(), this.idle);
    if (notification) return empty(this.send(wire) ? 202 : 503);
    this.session.ids.set(original, id);
    return new Promise(resolve => {
      const timer = setTimeout(() => {
        this.finish(id, empty(504));
        if (init) this.reset();
        else this.control("notifications/cancelled", {requestId: id});
      }, this.timeout);
      this.pending.set(id, {resolve, timer, original, init});
      this.send(wire);
    });
  }

  upgrade(auth) {
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);
    try {
      this.attach(server, auth);
    } catch {
      this.detach(server);
      return empty(503);
    }
    return new Response(null, {status: 101, webSocket: client});
  }

  attach(socket, {device, row, owner}, seq = 0) {
    if (this.socket) this.detach(this.socket);
    this.socket = socket;
    this.device = device;
    this.agent = row.agent;
    this.client = row.client;
    this.owner = owner;
    this.seq = seq;
    if (this.ctx) {
      this.checkpoint(false);
    } else {
      // Node test bridge uses EventTarget, workerd dispatches directly.
      socket.addEventListener("close", () => this.webSocketClose(socket));
      socket.addEventListener("error", () => this.webSocketError(socket));
      socket.addEventListener("message", event => this.webSocketMessage(socket, event.data));
    }
  }

  webSocketClose(socket, code) {
    if (socket === this.socket) this.detach(socket);
    else if (code !== 1006) closeSocket(socket);
  }

  webSocketError(socket) {
    this.detach(socket);
  }

  webSocketMessage(socket, data) {
    if (socket !== this.socket) return;
    const row = credentials(this.env, this.device);
    if (row?.agent !== this.agent || row?.client !== this.client)
      return this.detach(socket);
    try {
      if (typeof data !== "string" || data.length > MAX ||
          bytes.encode(data).length > MAX) return this.detach(socket);
      const {id, rpc} = parseWire(data);
      const call = this.pending.get(id);
      if (!call) return; // late reply
      if (!object(rpc) || rpc.jsonrpc !== "2.0" || rpc.id !== id ||
          ("result" in rpc) === ("error" in rpc) || "method" in rpc)
        return this.detach(socket);
      const headers = {"Cache-Control": "no-store"};
      rpc.id = call.original;
      if (call.init && rpc.result) {
        const v = rpc.result.protocolVersion;
        if (typeof v !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return this.detach(socket);
        this.session.version = v;
        headers["Mcp-Session-Id"] = this.session.id;
      }
      this.finish(id, Response.json(rpc, {headers}));
      if (call.init && !rpc.result) this.reset();
    } catch { this.detach(socket); }
  }

  finish(id, response) {
    const call = this.pending.get(id);
    if (!call) return;
    clearTimeout(call.timer);
    this.pending.delete(id);
    call.resolve(response);
  }

  encode(id, rpc, grant) {
    try {
      const wire = JSON.stringify({id, seq: this.seq + 1, owner: grant || this.session?.grant || this.lastGrant || this.owner, rpc});
      if (bytes.encode(wire).length <= MAX) return wire;
    } catch { /* oversized or too deeply nested */ }
  }

  send(wire) {
    try {
      if (!wire || !Number.isSafeInteger(this.seq + 1)) throw new Error();
      if (this.session && this.seq === this.session.initialSeq) this.checkpoint(true);
      this.socket.send(wire);
      this.seq++;
      if (!this.session) this.checkpoint(false);
      return true;
    } catch {
      this.detach(this.socket);
      return false;
    }
  }

  control(method, params) {
    this.send(this.encode(crypto.randomUUID(), {jsonrpc: "2.0", method, params}));
  }

  reset() {
    clearTimeout(this.timer);
    for (const id of this.pending.keys()) this.finish(id, empty(503));
    this.lastGrant = this.session?.grant;
    this.session = undefined;
    if (this.socket) this.control("gateway/reset");
  }

  detach(socket) {
    if (socket !== this.socket || !socket) return;
    this.socket = undefined;
    this.reset();
    closeSocket(socket);
  }
}
