// Test-only adapter. Python owns loopback HTTP and WebSockets. No Cloudflare
// globals are patched. Only the final upgrade and object directory differ.
import {createInterface} from "node:readline";
import worker, {Device} from "./worker.mjs";

const channels = new Map();
const objects = new Map();
const emit = message => process.stdout.write(JSON.stringify(message) + "\n");
class LocalDevice extends Device {
  upgrade(auth) {
    const key = crypto.randomUUID();
    const socket = new EventTarget();
    channels.set(key, socket);
    socket.send = data => emit({key, data});
    socket.close = () => {
      channels.delete(key);
      emit({key});
    };
    this.attach(socket, auth);
    return new Response(null, {headers: {"X-Test-Key": key}});
  }
}
const env = {
  DEVICES: process.env.DEVICES,
  DEVICES_DO: {getByName(name) {
    if (!objects.has(name)) objects.set(name, new LocalDevice(null, env));
    return objects.get(name);
  }}
};

async function processLine(line) {
  const {key, data, id, path, method, headers, body} = JSON.parse(line);
  if (key) {
    channels.get(key)?.dispatchEvent(data === undefined ? new Event("close") :
      new MessageEvent("message", {data}));
    return;
  }
  try {
    const request = new Request("https://test.invalid" + path, {
      method, headers, body: method === "POST" ? Buffer.from(body, "base64") : undefined
    });
    const res = await worker.fetch(request, env);
    emit({id, status: res.status, headers: Object.fromEntries(res.headers), body: await res.text()});
  } catch { emit({id, status: 500, headers: {}, body: ""}); }
}
const lines = createInterface({input: process.stdin});
lines.on("line", line => void processLine(line));
lines.on("close", () => process.exit(0));
