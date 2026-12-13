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
    for (const row of Object.values(rows)) {
      for (const hash of [row.agent, row.client]) {
        if (typeof hash !== "string" || !/^[a-f0-9]{64}$/.test(hash) || hashes.has(hash)) return;
        hashes.add(hash);
      }
    }
    return rows[device];
  } catch { /* missing or malformed secret */ }
}

async function authorize(req, env) {
  const url = new URL(req.url);
  if (url.protocol !== "https:" || req.headers.has("Origin")) return empty(403);
  const match = /^\/v1\/([a-z0-9-]{1,48})\/(agent|mcp)$/.exec(url.pathname);
  if (!match || url.search) return empty(404);
  const [,device,path] = match;
  const agent = path === "agent";
  const row = credentials(env, device);
  const token = /^Bearer ([\w-]{32,128})$/i.exec(req.headers.get("Authorization") || "");
  if (token && row) {
    const digest = await crypto.subtle.digest("SHA-256", bytes.encode(token[1]));
    const expected = row[agent ? "agent" : "client"];
    let diff = 0;
    for (const [i, b] of new Uint8Array(digest).entries()) {
      diff |= b ^ parseInt(expected.slice(i * 2, i * 2 + 2), 16);
    }
    if (!diff) {
      if (agent && (req.method !== "GET" || req.headers.get("Upgrade")?.toLowerCase() !== "websocket"))
        return empty(426);
      if (!agent && !["POST", "DELETE"].includes(req.method))
        return empty(405, {Allow: "POST, DELETE"});
      return {device, agent, row};
    }
  }
  return empty(401, {"WWW-Authenticate": "Bearer"});
}

export default {
  async fetch(req, env) {
    const auth = await authorize(req, env);
    if (auth instanceof Response) return auth;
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

// One object per device. Standard WebSockets keep volatile replay and routing
// state alive. Eviction tears down the socket and invalidates its session.
export class Device {
  constructor(ctx, env) {
    this.env = env;
    this.pending = new Map();
    this.readers = 0;
    this.timeout = 35000;
    this.idle = 300000;
  }

  async fetch(req) {
    const auth = await authorize(req, this.env);
    if (auth instanceof Response) return auth;
    if (auth.agent) return this.upgrade(auth);
    const socket = this.socket;
    if (!socket) return empty(503);
    if (this.device !== auth.device || this.agent !== auth.row.agent || this.client !== auth.row.client) {
      this.detach(socket);
      return empty(503);
    }
    if (this.session && Date.now() >= this.expires) this.reset();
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
    const wire = this.encode(id, rpc);
    if (!wire) return empty(413);
    if (init) this.session = {id: crypto.randomUUID(), ids: new Map()};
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
    server.accept();
    this.attach(server, auth);
    return new Response(null, {status: 101, webSocket: client});
  }

  attach(socket, {device, row}) {
    if (this.socket) this.detach(this.socket);
    this.socket = socket;
    this.device = device;
    this.agent = row.agent;
    this.client = row.client;
    this.seq = 0;
    socket.addEventListener("close", () => this.detach(socket));
    socket.addEventListener("error", () => this.detach(socket));
    socket.addEventListener("message", event => {
      if (socket !== this.socket) return;
      const row = credentials(this.env, device);
      if (row?.agent !== this.agent || row?.client !== this.client)
        return this.detach(socket);
      try {
        if (typeof event.data !== "string" || event.data.length > MAX ||
            bytes.encode(event.data).length > MAX) return this.detach(socket);
        const {id, rpc} = parseWire(event.data);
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
    });
  }

  finish(id, response) {
    const call = this.pending.get(id);
    if (!call) return;
    clearTimeout(call.timer);
    this.pending.delete(id);
    call.resolve(response);
  }

  encode(id, rpc) {
    try {
      const wire = JSON.stringify({id, seq: this.seq + 1, rpc});
      if (bytes.encode(wire).length <= MAX) return wire;
    } catch { /* oversized or too deeply nested */ }
  }

  send(wire) {
    try {
      this.socket.send(wire);
      this.seq++;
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
    this.session = undefined;
    if (this.socket) this.control("gateway/reset");
  }

  detach(socket) {
    if (socket !== this.socket || !socket) return;
    this.socket = undefined;
    this.reset();
    try { socket.close(1000); } catch { /* already closed */ }
  }
}
