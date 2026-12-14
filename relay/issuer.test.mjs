import {test} from "node:test";
import assert from "node:assert/strict";
import {createHash,randomBytes} from "node:crypto";
import worker,{Authorization} from "./worker.mjs";

const hash=(s,encoding="hex")=>createHash("sha256").update(s).digest(encoding);
const random=()=>randomBytes(32).toString("base64url");

function fixture() {
  const client=random(), agent=random(), clientId=random(), verifier=random();
  const origin="https://example.invalid", resource=origin+"/v1/pc/mcp";
  const redirect="https://client.invalid/callback";
  const builtin={clientId,origin,redirectUri:redirect,secretHash:hash(client)};
  const rows={pc:{agent:hash(agent),builtin},other:{agent:hash(random()),client:hash(random())}};
  const env={DEVICES:JSON.stringify(rows)};
  const store=new Map();
  let last=Promise.resolve();
  const ctx={storage:{
    setAlarm:ts=>{ctx.deadline=ts;},delete:k=>store.delete(k),
    get:k=>structuredClone(store.get(k)),put:(k,v)=>store.set(k,structuredClone(v))
  },blockConcurrencyWhile(fn){last=last.then(fn,fn);return last;}};
  const service=new Authorization(ctx,env);
  env.AUTH_DO={getByName(name){
    assert.equal(name,"pc");
    return {fetch:(url,init)=>service.fetch(new Request(url,init))};
  }};
  const request=(path,init)=>worker.fetch(new Request(origin+path,init),env);
  const basic="Basic "+btoa(clientId+":"+client);
  const owner="Bearer "+agent;
  const post=(path,fields,auth=basic,extra={})=>request(path,{method:"POST",
    body:new URLSearchParams(fields),headers:{Authorization:auth,...extra}});
  const parameters={client_id:clientId,redirect_uri:redirect,resource,scope:"gateway:access",
    state:random(),response_type:"code",code_challenge:hash(verifier,"base64url"),code_challenge_method:"S256"};
  const start=(changes={})=>request("/authorize?"+new URLSearchParams({...parameters,...changes}));
  async function browser(){
    const r=await start();
    assert.equal(r.status,200);
    assert.equal(r.headers.get("Referrer-Policy"),"strict-origin");
    const page=await r.text(), cookie=r.headers.get("Set-Cookie").split(";")[0];
    const id=/ID <strong>([\w-]+)/.exec(page)[1], csrf=/name="csrf" value="([\w-]+)/.exec(page)[1];
    return {id,csrf,consent:(fields={},headers={})=>post("/consent",{decision:"approve",csrf,...fields},
      "",{Cookie:cookie,Origin:origin,...headers})};
  }
  async function code(){
    const b=await browser();
    const {proof}=await (await post("/owner/code",{request:b.id},owner)).json();
    const res=await b.consent({proof});
    assert.equal(res.status,303);
    assert.equal((await b.consent({proof})).status,400);
    const url=new URL(res.headers.get("Location"));
    assert.equal(url.searchParams.get("iss"),origin);
    assert.equal(url.searchParams.get("state"),parameters.state);
    return {grant_type:"authorization_code",resource,redirect_uri:redirect,
      code:url.searchParams.get("code"),code_verifier:verifier};
  }
  const check=(token,device="pc")=>request("/v1/"+device+"/mcp",{headers:{Authorization:"Bearer "+token}});
  return {post,request,check,ctx,start,browser,code,owner,resource,service,store};
}

test("reject cross-origin, lookalike callback, implicit, PKCE downgrade, duplicate and scope confusion",async()=>{
  const {start,request,owner}=fixture();
  for(const bad of [{client_id:random()},{redirect_uri:"https://client.invalid/callback/"},
    {resource:"https://example.invalid/v1/other/mcp"},{scope:"gateway:access admin"},
    {state:""},{response_type:"token"},{code_challenge_method:"plain"},{code_challenge:""}])
    assert.equal((await start(bad)).status,400);
  assert.equal((await request("/authorize?state=x&state=y")).status,400);
  assert.equal((await request("/check",{headers:{Authorization:owner}})).status,404);
  assert.equal((await request("/v1/pc/mcp",{headers:{Authorization:owner}})).status,401);
});

test("no owner proof, stolen form, CSRF, wrong role, mismatched request and explicit denial",async()=>{
  const {browser,post,owner}=fixture();
  const a=await browser(), b=await browser();
  assert.equal((await post("/owner/code",{request:a.id})).status,401);
  const {proof}=await (await post("/owner/code",{request:a.id},owner)).json();
  assert.equal((await a.consent({proof},{Cookie:""})).status,400);
  assert.equal((await a.consent({proof},{Origin:"https://evil.invalid"})).status,400);
  assert.equal((await a.consent({proof},{Origin:"null"})).status,400);
  assert.equal((await a.consent({csrf:b.csrf,proof})).status,400);
  assert.equal((await b.consent({proof})).status,403);
  assert.equal((await a.consent()).status,403);
  const deny=await (await browser()).consent({decision:"deny"});
  assert.match(deny.headers.get("Location"),/error=access_denied/);
});

test("authenticate client, bind PKCE, redirect and resource, race codes and revoke on replay",async()=>{
  const {post,code,check}=fixture();
  const f=await code();
  assert.equal((await post("/token",f,"Basic "+btoa("wrong:secret"))).status,401);
  for(const bad of [{resource:""},{scope:"admin"},{code_verifier:random()}])
    assert.equal((await post("/token",{...f,...bad})).status,400);
  assert.equal((await post("/token",{...await code(),redirect_uri:"https://client.invalid/"})).status,400);
  const valid=await code();
  const results=await Promise.all([post("/token",valid),post("/token",valid)]);
  assert.deepEqual(results.map(r=>r.status).sort(),[200,400]);
  const tokens=await results.find(r=>r.ok).json();
  assert.equal((await check(tokens.access_token)).status,401);
});

test("refresh race, device isolation, local revocation and storage failure",async()=>{
  const {post,code,check,ctx,owner}=fixture();
  const grant=async()=> (await post("/token",await code())).json();
  const a=await grant();
  assert.equal((await check(a.access_token)).status,405);
  assert.equal((await check(a.access_token,"other")).status,401);
  const refresh={grant_type:"refresh_token",refresh_token:a.refresh_token};
  const results=await Promise.all([post("/token",refresh),post("/token",refresh)]);
  assert.deepEqual(results.map(r=>r.status).sort(),[200,400]);
  assert.equal((await check((await results.find(r=>r.ok).json()).access_token)).status,401);
  const b=await grant();
  assert.equal((await post("/owner/revoke",{action:"revoke"},owner)).status,200);
  assert.equal((await check(b.access_token)).status,401);
  const c=await grant();
  ctx.storage.get=()=>{throw Error("unavailable")};
  assert.equal((await check(c.access_token)).status,503);
});

test("authorization, code, access and refresh expiry, endpoint throttling",async t=>{
  let now=Date.now();
  t.mock.method(Date,"now",()=>now);
  const {post,code,check,browser,start,owner}=fixture();
  const b=await browser();
  now+=301000;
  assert.equal((await post("/owner/code",{request:b.id},owner)).status,400);
  const f=await code();
  now+=61000;
  assert.equal((await post("/token",f)).status,400);
  const a=await (await post("/token",await code())).json();
  now+=901000;
  assert.equal((await check(a.access_token)).status,401);
  now+=7*86400000;
  assert.equal((await post("/token",{grant_type:"refresh_token",refresh_token:a.refresh_token})).status,400);
  for(let i=0;i<12;i++) assert.equal((await start()).status,200);
  assert.equal((await start()).status,429);
});

test("garbage collection and reserved capacity for authenticated revocation",async t=>{
  let now=Date.now();
  t.mock.method(Date,"now",()=>now);
  const {post,browser,service,store,owner}=fixture();
  await browser();
  for(let i=0;i<31;i++) await post("/owner/revoke",{action:"revoke"},"Bearer "+random());
  assert.equal((await post("/owner/revoke",{action:"revoke"},owner)).status,200);
  assert.equal(store.get("issuer").pending.length,0);
  now+=61000;
  await service.alarm();
  assert.equal(store.size,0);
});
