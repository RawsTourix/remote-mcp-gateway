import test from "node:test";
import assert from "node:assert/strict";
import {createHash, randomBytes} from "node:crypto";
import worker, {Device} from "./worker.mjs";

const token = () => randomBytes(32).toString("base64url");
const hash = key => createHash("sha256").update(key).digest("hex");
const agent = token(), client = token();
const row = {agent: hash(agent), client: hash(client)};
const init = {jsonrpc: "2.0", method: "initialize", id: 0};
const ping = id => ({jsonrpc: "2.0", method: "ping", id});
const version = "2025-11-25";

function fixture(t) {
  const env = {DEVICES: JSON.stringify({abc: row})};
  const obj = new Device(null, env);
  env.DEVICES_DO = {getByName(name) { assert.equal(name, "abc"); return obj; }};
  const sent = [];
  function connect() {
    const socket = new EventTarget();
    socket.close = () => socket.closed = true;
    socket.send = wire => sent.push(JSON.parse(wire));
    socket.reply = ({id}, result = {}) => socket.dispatchEvent(new MessageEvent("message", {
      data: JSON.stringify({id, rpc: {id, jsonrpc: "2.0", result}})
    }));
    obj.attach(socket, {device: "abc", row});
    return socket;
  }
  t.after(() => obj.detach(obj.socket));
  const ws = connect();
  function request(body, sid, opts = {}) {
    const {key = client, method = "POST", path = "/v1/abc/mcp", headers} = opts;
    return worker.fetch(new Request("https://test.invalid" + path, {
      method, headers: {
        Authorization: "Bearer " + key, "Content-Type": "application/json",
        ...(sid && {"Mcp-Session-Id": sid}), ...headers
      }, body: typeof body === "string" ? body : JSON.stringify(body)
    }), env);
  }
  async function wait(count) {
    for (let i = 0; i < 200 && sent.length < count; i++)
      await new Promise(resolve => setTimeout(resolve, 1));
    assert.equal(sent.length, count);
  }
  async function start() {
    const count = sent.length + 1;
    const p = request(init);
    await wait(count);
    ws.reply(sent.at(-1), {protocolVersion: version});
    const res = await p;
    assert.equal((await res.json()).id, 0);
    const sid = res.headers.get("Mcp-Session-Id");
    assert.ok(sid);
    return sid;
  }
  return {env, obj, sent, connect, ws, request, wait, start};
}

test("roles, device, origin, query strings, methods and malformed secrets", async t => {
  const {request, env, sent} = fixture(t);
  assert.equal((await request(init, null, {key: agent})).status, 401);
  assert.equal((await request(init, null, {key: ""})).status, 401);
  assert.equal((await request(init, null, {path: "/v1/abc/agent"})).status, 401);
  assert.equal((await request(init, null, {path: "/v1/other/mcp"})).status, 401);
  assert.equal((await request(init, null, {path: "/v1/abc/mcp?k=1"})).status, 404);
  assert.equal((await request(init, null, {headers: {Origin: "null"}})).status, 403);
  assert.equal((await request(undefined, null, {method: "GET"})).status, 405);
  for (const bad of ["{}", "not JSON", JSON.stringify({abc: row, def: row})]) {
    env.DEVICES = bad;
    assert.equal((await request(init)).status, 401);
  }
  assert.deepEqual(sent, []);
});

test("request validation and session boundaries", async t => {
  const {request, sent, start} = fixture(t);
  for (const bad of ["{", [], null, ping(null), ping(1.5), ping(true), {...init, params: []}])
    assert.equal((await request(bad)).status, 400);
  assert.equal((await request("x".repeat(1048577))).status, 413);
  assert.equal((await request(init, null, {headers: {"Content-Type": "text/plain"}})).status, 415);
  assert.equal((await request(ping(1))).status, 400);
  const sid = await start();
  assert.equal((await request(init)).status, 409);
  assert.equal((await request(ping(0), sid)).status, 409);
  assert.equal((await request(ping(1), sid + "x")).status, 404);
  assert.equal((await request(ping(1), sid, {headers: {"Mcp-Protocol-Version": "x"}})).status, 400);
  assert.equal((await request({...ping(1), method: "gateway/reset"}, sid)).status, 403);
  assert.equal((await request(undefined, sid, {method: "DELETE"})).status, 204);
  assert.equal((await request(ping(1), sid)).status, 404);
  assert.equal(sent.at(-1).rpc.method, "gateway/reset");
  assert.notEqual(sid, await start());
});

test("bounded concurrency, replay, cancellation mapping and out-of-order replies", async t => {
  const {request, sent, start, wait, ws} = fixture(t);
  const sid = await start();
  assert.equal((await request({jsonrpc: "2.0", method: "notifications/initialized"}, sid)).status, 202);
  const pending = [];
  for (let i = 1; i <= 8; i++) {
    pending.push(request(ping(i), sid));
    await wait(i + 2);
  }
  assert.equal((await request(ping(9), sid)).status, 429);
  assert.equal((await request({jsonrpc: "2.0", method: "notifications/cancelled",
    params: {requestId: 1}}, sid)).status, 202);
  assert.equal(sent.at(-1).rpc.params.requestId, sent[2].id);
  assert.equal((await request({jsonrpc: "2.0", method: "notifications/cancelled",
    params: {requestId: 1}}, sid)).status, 202);
  assert.deepEqual(sent.map(x => x.seq), Array.from({length: 11}, (_, i) => i + 1));
  for (const envelope of sent.slice(2, 10).reverse()) ws.reply(envelope, {echo: envelope.id});
  for (const [i, res] of (await Promise.all(pending)).entries()) {
    const rpc = await res.json();
    assert.equal(rpc.id, i + 1);
    assert.equal(rpc.result.echo, sent[i + 2].id);
  }
  assert.equal((await request(ping(1), sid)).status, 409);
});

test("replacement, offline, stale reply and revocation", async t => {
  const {request, sent, start, wait, ws, connect, env, obj} = fixture(t);
  const sid = await start();
  const p = request(ping(1), sid);
  await wait(2);
  const next = connect();
  assert.equal((await p).status, 503);
  assert.ok(ws.closed);
  ws.reply(sent[1]);
  assert.equal((await request(ping(2), sid)).status, 404);
  const init2 = request(init);
  await wait(3);
  assert.equal(sent.at(-1).seq, 1);
  env.DEVICES = "{}";
  next.reply(sent.at(-1), {protocolVersion: version});
  assert.equal((await init2).status, 503);
  assert.ok(next.closed);
  assert.equal(obj.socket, undefined);
  assert.equal((await request(init)).status, 401);
  env.DEVICES = JSON.stringify({abc: row});
  assert.equal((await request(init)).status, 503);
});

test("timeouts do not retry calls and idle sessions are reset", async t => {
  const {request, sent, start, obj} = fixture(t);
  const sid = await start();
  obj.timeout = 5;
  obj.idle = 40;
  assert.equal((await request(ping("slow"), sid)).status, 504);
  assert.equal(sent.at(-1).rpc.method, "notifications/cancelled");
  assert.equal((await request(ping("slow"), sid)).status, 409);
  await new Promise(resolve => setTimeout(resolve, 70));
  assert.equal(sent.at(-1).rpc.method, "gateway/reset");
  assert.equal((await request(ping(2), sid)).status, 404);
});

test("lifecycle and numeric safety on both sides of the relay", async t => {
  const {request, sent, start, ws, wait} = fixture(t);
  const sid = await start();
  const list = {...ping(2), method: "tools/list"};
  assert.equal((await request(list, sid)).status, 409);
  assert.equal((await request({jsonrpc: "2.0", method: "notifications/initialized"}, sid)).status, 202);
  for (const number of ["1e999", "-9007199254740993", "1e-500"]) {
    assert.equal((await request(`{"jsonrpc":"2.0","method":"tools/call","id":1,"params":{"arguments":{"n":${number}}}}`, sid)).status, 400);
  }
  const p = request(list, sid);
  await wait(3);
  ws.reply(sent.at(-1), {n: Number.MAX_SAFE_INTEGER + 1});
  assert.equal((await p).status, 503);
  assert.ok(ws.closed);
});

// Force object reconstruction with the same WebSocket attachment. No original
// Device fields are copied. This is deterministic even on a warm local runtime.
function hibernation(t) {
  const owner = hash(JSON.stringify(["agent-v1", "abc", row.agent, row.client]));
  const sent = [];
  function channel(saved) {
    return {
      close() { this.closed = true; },
      serializeAttachment(value) { saved = structuredClone(value); },
      deserializeAttachment() { return structuredClone(saved); },
      send(str) { sent.push(JSON.parse(str)); },
    };
  }
  async function wake(sockets, rows = {abc: row}, name = "abc") {
    let ready;
    const ctx = {
      id: {equals(id) { return id === name; }},
      getWebSockets: () => sockets,
      blockConcurrencyWhile: fn => ready = fn()
    };
    const env = {DEVICES_DO: {idFromName: x => x}, DEVICES: JSON.stringify(rows)};
    const obj = new Device(ctx, env);
    await ready;
    t.after(() => obj.detach(obj.socket));
    return obj;
  }
  const request = (obj, rpc, sid, method = "POST") => obj.fetch(new Request("https://test.invalid/v1/abc/mcp", {
    method, body: JSON.stringify(rpc), headers: {
      Authorization: "Bearer " + client, "Content-Type": "application/json",
      ...(sid && {"Mcp-Session-Id": sid}),
    }
  }));
  return {wake, request, owner, sent, channel};
}

test("idle reconstruction keeps sequence and owner but never restores an MCP session", async t => {
  const {wake, request, owner, sent, channel} = hibernation(t);
  const socket = channel();
  const obj = await wake([]);
  obj.attach(socket, {device: "abc", row, owner});
  const p = request(obj, init);
  for (let i = 0; i < 200 && !sent.length; i++) await new Promise(resolve => setTimeout(resolve, 1));
  assert.equal(socket.deserializeAttachment().active, true);
  const stale = sent[0].id;
  const reply = id => JSON.stringify({id, rpc: {id, jsonrpc: "2.0", result: {protocolVersion: version}}});
  obj.webSocketMessage(socket, reply(stale));
  const sid = (await p).headers.get("Mcp-Session-Id");
  assert.equal((await request(obj, undefined, sid, "DELETE")).status, 204);
  assert.deepEqual(socket.deserializeAttachment(), {v: 1, device: "abc", owner, active: false, seq: 2});
  const resumed = await wake([socket]);
  assert.equal((await request(resumed, ping(2), sid)).status, 404);
  const again = request(resumed, init);
  for (let i = 0; i < 200 && sent.length < 3; i++) await new Promise(r => setTimeout(r, 1));
  assert.deepEqual(sent.map(frame => frame.seq), [1, 2, 3]);
  assert.ok(sent.every(frame => frame.owner === owner));
  resumed.webSocketMessage(socket, reply(stale));
  assert.equal(resumed.pending.size, 1);
  resumed.webSocketMessage(socket, reply(sent[2].id));
  assert.notEqual((await again).headers.get("Mcp-Session-Id"), sid);
});

test("fail closed on unexpected session loss, revocation, rotation and cross-device state", async t => {
  const {wake, owner, channel} = hibernation(t);
  const saved = {v: 1, device: "abc", owner, active: false, seq: 42};
  for (const [value, rows, name] of [
    [undefined], [{...saved, active: true}], [{...saved, seq: -1}], [{...saved, seq: 1.5}],
    [{...saved, owner: hash("forged")}], [{...saved, v: 2}], [saved, {}],
    [saved, {abc: {...row, agent: hash(token())}}], [saved, {abc: {...row, client: hash(token())}}],
    [saved, {abc: row}, "other"],
  ]) {
    const ws = channel(value);
    assert.equal((await wake([ws], rows, name)).socket, undefined);
    assert.equal(ws.closed, true);
  }
  const ambiguous = [channel(saved), channel(saved)];
  assert.equal((await wake(ambiguous)).socket, undefined);
  assert.ok(ambiguous.every(ws => ws.closed));
});

test("checkpoint failure never forwards a request without replay state", async t => {
  const {wake, request, owner, sent, channel} = hibernation(t);
  const socket = channel();
  const obj = await wake([]);
  obj.attach(socket, {device: "abc", row, owner});
  socket.serializeAttachment = () => { throw new Error("failed"); };
  assert.equal((await request(obj, init)).status, 503);
  assert.equal(socket.closed, true);
  assert.equal(obj.pending.size, 0);
  assert.deepEqual(sent, []);
});
