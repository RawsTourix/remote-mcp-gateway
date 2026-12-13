import test from "node:test";
import assert from "node:assert/strict";
import {settings, authorizeClient} from "./oauth.mjs";

const fixture = {
  origin:"https://gateway.invalid", issuer:"https://issuer.invalid",
  endpoint:"https://issuer.invalid/check", rsId:"fixture", secret:"test-only"
};
const person = {subject:"user",clientId:"client"};
const config = settings({OAUTH:JSON.stringify(fixture)}, person);
const resource = fixture.origin + "/v1/example/mcp";
const request = new Request(resource,{headers:{Authorization:"Bearer opaque.synthetic"}});

test("issuer endpoints are pinned and HTTPS", () => {
  for (const endpoint of ["https://other.invalid/check", "http://issuer.invalid/check",
    "https://issuer.invalid/check?url=x", "https://a@issuer.invalid/check"]) {
    assert.throws(() => settings({OAUTH:JSON.stringify({...fixture,endpoint})},person));
  }
});

test("introspection is fail-closed and never follows redirects or reuses grants", async t => {
  const now = Math.floor(Date.now()/1000);
  const good = {active:true,iss:fixture.issuer,sub:person.subject,client_id:person.clientId,
    token_type:"Bearer",scope:"gateway:access",aud:resource,exp:now+3600};
  let reply;
  let calls=0;
  t.mock.method(globalThis,"fetch",async (url, options)=>{
    calls++;
    assert.equal(url,fixture.endpoint);
    assert.equal(options.redirect,"manual");
    assert.equal(new URLSearchParams(options.body).get("token"),"opaque.synthetic");
    return reply;
  });
  const verify=()=>authorizeClient(request,config,false);
  assert.equal((await authorizeClient(request,config,true)).status,401);
  assert.equal(calls,0);
  reply=Response.json(good);
  assert.equal(await verify(),undefined);
  for (const change of [{active:false},{active:"true"},{exp:now},{exp:null},{iat:now+600},
    {nbf:now+600},{aud:resource+"2"},{aud:[resource,"elsewhere"]},{iss:"other"},{sub:"other"},
    {client_id:"other"},{token_type:"refresh_token"},{cnf:{}}]) {
    reply=Response.json({...good,...change});
    assert.equal((await verify()).status,401);
  }
  reply=Response.json({...good,scope:"othergateway:access"});
  assert.equal((await verify()).status,403);
  for (reply of [Response.redirect(resource),Response.json("a".repeat(32769)),
    new Response("not json"),Response.json({}, {status:500})]) {
    assert.equal((await verify()).status,503);
  }
});
