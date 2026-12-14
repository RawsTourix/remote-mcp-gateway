// Single predefined or pinned public client, owner and resource per issuer. Never enable
// public registration or send bearer credentials to another origin.
const scope = "gateway:access";
// Only the documented stable OpenAI client, never a request-supplied URL.
const chatgptClient = "https://chatgpt.com/oauth/client.json";
const chatgptRedirect = "https://chatgpt.com/connector_platform_oauth_redirect";
const cimdMode = "chatgpt-cimd";
const discovery = "/.well-known/oauth-authorization-server";
const paths = [discovery, "/authorize", "/consent", "/token", "/revoke", "/owner/code", "/owner/revoke"];
const headers = {"Cache-Control":"no-store", "Pragma":"no-cache", "Referrer-Policy":"no-referrer",
  "X-Content-Type-Options":"nosniff", "X-Frame-Options":"DENY",
  "Content-Security-Policy":"default-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"};
const reply = (value, status=200, extra={}) => Response.json(value,{status, headers:{...headers,...extra}});
const fail = (error="invalid_request", status=400, extra) => reply({error},status,extra);
const encoder = new TextEncoder();
const base64 = b => btoa(String.fromCharCode(...b)).replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");
const random = (n=32) => base64(crypto.getRandomValues(new Uint8Array(n)));
const sha = async s => new Uint8Array(await crypto.subtle.digest("SHA-256",encoder.encode(s)));
const hash = async s => Array.from(await sha(s), b=>b.toString(16).padStart(2,"0")).join("");
function same(a,b) {
  if (!a || !b || a.length !== b.length) return false;
  let diff=0;
  for(let i=0;i<a.length;i++) diff |= a.charCodeAt(i)^b.charCodeAt(i);
  return diff===0;
}
export function profile(env) {
  const rows = Object.entries(JSON.parse(env.DEVICES)).filter(([,r])=>r.builtin);
  if(rows.length!==1) throw Error();
  const [device,{builtin:c, agent}] = rows[0];
  const callback = new URL(c.redirectUri);
  const cimd = c.clientMode === cimdMode;
  if(cimd ? (c.clientId!==chatgptClient || c.redirectUri!==chatgptRedirect ||
      Object.hasOwn(c,"secretHash")) :
      (Object.hasOwn(c,"clientMode") || !/^[\w-]{24,80}$/.test(c.clientId) ||
       !/^[a-f0-9]{64}$/.test(c.secretHash) || agent===c.secretHash)) throw Error();
  if(!/^[a-z0-9-]{1,48}$/.test(device) || !/^[a-f0-9]{64}$/.test(agent) ||
     new URL(c.origin).origin!==c.origin || !c.origin.startsWith("https://") ||
     callback.protocol!=="https:" || callback.href!==c.redirectUri || /[@#\\]/.test(c.redirectUri) ||
     ["state","code","error","iss"].some(k=>callback.searchParams.has(k))) throw Error();
  return {...c,agent,device,issuer:c.origin,resource:c.origin+"/v1/"+device+"/mcp"};
}
export async function serveIssuer(req,env,credentials) {
  const url = new URL(req.url);
  if(!paths.includes(url.pathname)) return;
  let c;
  try { c=profile(env); } catch { return fail("not_found",404); }
  if(url.origin!==c.origin || !credentials(env,c.device)?.builtin) return fail("not_found",404);
  if(url.pathname===discovery && req.method==="GET") return reply({
    issuer:c.origin, authorization_endpoint:c.origin+"/authorize", token_endpoint:c.origin+"/token",
    revocation_endpoint:c.origin+"/revoke", response_types_supported:["code"],
    grant_types_supported:["authorization_code","refresh_token"], scopes_supported:[scope],
    ...(c.clientMode===cimdMode ? {client_id_metadata_document_supported:true} : {}),
    token_endpoint_auth_methods_supported:[c.clientMode===cimdMode?"none":"client_secret_basic"],
    revocation_endpoint_auth_methods_supported:[c.clientMode===cimdMode?"none":"client_secret_basic"],
    code_challenge_methods_supported:["S256"], authorization_response_iss_parameter_supported:true
  });
  try { return await env.AUTH_DO.getByName(c.device).fetch(req); }
  catch { return fail("temporarily_unavailable",503); }
}
export async function checkAccess(env,c,token) {
  const challenge='Bearer resource_metadata="'+c.origin+'/.well-known/oauth-protected-resource/v1/'+c.device+'/mcp", scope="'+scope+'"';
  if(token) {
    try {
      const r=await env.AUTH_DO.getByName(c.device).fetch(c.origin+"/check",{headers:{Authorization:"Bearer "+token}});
      if(r.status===200) {
        const {grant}=await r.json();
        if(/^[a-f0-9]{64}$/.test(grant)) return grant;
      }
      if(r.status!==401) return fail("temporarily_unavailable",503);
    } catch { return fail("temporarily_unavailable",503); }
  }
  return fail("invalid_token",401,{"WWW-Authenticate":challenge+(token?', error="invalid_token"':'')});
}

// Validate the pinned document over HTTPS, with no redirects, cookies or
// credentials. Bound bytes and duration; no arbitrary client URL resolution.
async function validateChatGPTMetadata() {
  const signal=AbortSignal.timeout(4000);
  const r=await fetch(chatgptClient,{redirect:"manual",signal,
    headers:{Accept:"application/json","Cache-Control":"no-store"}});
  if(r.status!==200 || !r.body ||
      !/^application\/json(?:;|$)/i.test(r.headers.get("Content-Type")||"")) {
    await r.body?.cancel(); throw Error("metadata unavailable");
  }
  const reader=r.body.getReader(), bytes=new Uint8Array(32768);
  let n=0;
  try {
    for(;;) {
      const {done,value}=await reader.read();
      if(done) break;
      if(n+value.length>bytes.length) {await reader.cancel(); throw Error("metadata size");}
      bytes.set(value,n); n+=value.length;
    }
  } finally {reader.releaseLock();}
  const doc=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes.subarray(0,n)));
  const methods=doc.token_endpoint_auth_methods_supported ??
    [doc.token_endpoint_auth_method];
  if(doc.client_id!==chatgptClient || typeof doc.client_name!=="string" || !doc.client_name ||
      !Array.isArray(doc.redirect_uris) || !doc.redirect_uris.includes(chatgptRedirect) ||
      !Array.isArray(methods) || !methods.includes("none") ||
      (doc.grant_types!==undefined && (!Array.isArray(doc.grant_types) ||
        !doc.grant_types.includes("authorization_code"))) ||
      (doc.response_types!==undefined && (!Array.isArray(doc.response_types) ||
        !doc.response_types.includes("code")))) throw Error("metadata mismatch");
}
function authorizationError(description) {
  return reply({error:"invalid_request",error_description:description},400);
}
async function parse(req,url) {
  let fields;
  if(url.pathname==="/authorize" && req.method==="GET" && url.search.length<=4096) fields=url.searchParams;
  else if(req.method==="POST" && !url.search && req.body &&
    /^application\/x-www-form-urlencoded(?:;|$)/i.test(req.headers.get("Content-Type")||"")) {
    const reader=req.body.getReader(), buf=new Uint8Array(8192);
    let n=0, expired=false;
    const timer=setTimeout(()=>{expired=true;void reader.cancel().catch(()=>{});},5000);
    try {
      while(true) {
        const {done,value}=await reader.read();
        if(expired) return;
        if(done) break;
        if(n+value.length>buf.length) {void reader.cancel().catch(()=>{}); return;}
        buf.set(value,n); n+=value.length;
      }
      fields=new URLSearchParams(new TextDecoder("utf-8",{fatal:true}).decode(buf.subarray(0,n)));
    } finally { clearTimeout(timer); }
  }
  if(!fields || fields.size!==new Set(fields.keys()).size) return;
  return Object.fromEntries(fields);
}

function page(c,request,csrf,cookie) {
  // Only constrained identifiers appear in HTML. State stays server-side.
  return new Response(`<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Remote MCP Gateway</title>
<main><h1>Connect the registered client to ${c.device}?</h1>
<p>Client <code>${c.clientId}</code> at <strong>${new URL(c.redirectUri).hostname}</strong></p>
<p><code>${scope}</code> allows listing and using all tools and resources enabled by local policy.
Approval replaces the previous connection. Only continue if you just started this request.</p>
<p>Run <code>gateway.cmd connect approve</code> on the paired PC with the correct profile.
Enter request ID <strong>${request}</strong> there. Never share your approval code.</p>
<form method="post" action="/consent" autocomplete="off">
<input type="hidden" name="csrf" value="${csrf}">
<label>One-time approval code <input type="password" name="proof" maxlength="32"></label>
<button name="decision" value="deny">Deny</button>
<button name="decision" value="approve">Allow access</button></form>
<p>Expires in five minutes. Close this page if you did not initiate the request.</p></main></html>`,
    {headers:{...headers,"Content-Type":"text/html; charset=utf-8",
      // no-referrer makes browser form POSTs carry Origin: null. Keep
      // the exact Origin check and suppress the query in Referer.
      "Referrer-Policy":"strict-origin",
      "Content-Security-Policy":headers["Content-Security-Policy"].replace(
        "form-action 'self'", "form-action 'self' "+new URL(c.redirectUri).origin),
      "Set-Cookie":"__Host-gateway="+cookie+"; Secure; Path=/; HttpOnly; SameSite=Strict; Max-Age=300"}});
}

export class Authorization {
  constructor(ctx,env) { this.ctx=ctx; this.config=profile(env); }

  // Coalesce concurrent lookups and briefly cache success/failure to bound
  // outbound discovery traffic. A failed refresh never falls back to stale
  // metadata. This is metadata caching, not access-token caching.
  async validateMetadata() {
    if(this.metadataUntil>Date.now()) return this.metadataOK;
    if(!this.metadataPending) {
      this.metadataPending=validateChatGPTMetadata().then(()=>true,()=>false).then(ok=>{
        this.metadataOK=ok;
        this.metadataUntil=Date.now()+(ok?60000:10000);
        return ok;
      }).finally(()=>{this.metadataPending=undefined;});
    }
    return this.metadataPending;
  }

  async alarm() {
    await this.ctx.blockConcurrencyWhile(async()=>{
      const db=this.ctx.storage;
      const s=await db.get("issuer");
      if(s) await this.save(s,Date.now());
    });
  }

  async save(s,now) {
    // Deadlines are enforced at use too. Alarm delivery may be delayed.
    const db=this.ctx.storage;
    s.pending=s.pending.filter(p=>p.until>now);
    if(s.code?.until<=now) delete s.code;
    if(s.grant?.until<=now) delete s.grant;
    for(const [key,r] of Object.entries(s.rates)) if(r.until<=now) delete s.rates[key];
    const deadlines=[...s.pending,...Object.values(s.rates),s.code,s.grant].filter(Boolean);
    if(!deadlines.length) return db.delete("issuer");
    await db.setAlarm(Math.min(...deadlines.map(p=>p.until)));
    await db.put("issuer",s);
  }

  async fetch(req) {
    const url=new URL(req.url), path=url.pathname, c=this.config;
    if(url.origin!==c.origin) return fail();
    const auth=req.headers.get("Authorization")||"";
    try {
      // /check is reachable only via the private binding. Consume network
      // bodies outside the critical section so a slow POST cannot hold it.
      const fields=path==="/check"?{}:await parse(req,url);
      if(!fields || (path==="/consent" && req.headers.get("Origin")!==c.origin))
        return authorizationError("Invalid request encoding or origin.");
      // Network I/O stays outside the serialized storage transition.
      if(path==="/authorize" && c.clientMode===cimdMode &&
          fields.client_id===c.clientId && fields.redirect_uri===c.redirectUri &&
          !(await this.validateMetadata())) return reply({error:"temporarily_unavailable",
            error_description:"ChatGPT client metadata could not be verified."},503);
      const key=await hash(JSON.stringify(c));
      return await this.ctx.blockConcurrencyWhile(async()=>{
        const db=this.ctx.storage;
        const now=Date.now();
        const stored=await db.get("issuer");
        const s=stored?.key===key ? stored : {key,pending:[],rates:{}};
        if(path==="/check") {
          const g=s.grant;
          return g && now<g.expires && same(g.access,await hash(auth.slice(7))) ?
            reply({grant:g.id}):fail("invalid_token",401);
        }
        // Failed guesses must not consume the owner's revocation budget.
        const verifiedOwner=path.startsWith("/owner/") && auth.startsWith("Bearer ") &&
          same(c.agent,await hash(auth.slice(7)));
        const rate=s.rates[verifiedOwner ? "paired"+path : path] ||= {until:now+60000,count:0};
        if(rate.until<=now) { rate.count=0; rate.until=now+60000; }
        if(++rate.count>(path==="/authorize"?12:30)) return fail("slow_down",429,{"Retry-After":"60"});
        s.pending=s.pending.filter(p=>p.until>now);
        const result=await this.process(path,fields,auth,req.headers.get("Cookie")||"",s,now);
        await this.save(s,now);
        return result;
      });
    } catch { return fail("temporarily_unavailable",503); }
  }

  async process(path,f,auth,cookies,s,now) {
    const c=this.config;
    if(path==="/authorize") {
      if(f.client_id!==c.clientId) return authorizationError("OAuth client does not match the configured registration.");
      if(f.redirect_uri!==c.redirectUri) return authorizationError("OAuth redirect URI does not match the registered callback.");
      if(f.response_type!=="code" || !/^[!-~]{1,512}$/.test(f.state||"") ||
         f.request || f.request_uri) return authorizationError("Authorization code flow and state are required.");
      if(f.code_challenge_method!=="S256" || !/^[\w-]{43}$/.test(f.code_challenge||""))
        return authorizationError("PKCE S256 is required.");
      if(f.resource!==c.resource) return fail("invalid_target");
      if(f.scope!==scope) return fail("invalid_scope");
      if(s.pending.length>=24) return fail("temporarily_unavailable",429);
      const cookie=random(), csrf=random(), id=random(12);
      s.pending.push({id,cookie:await hash(cookie),csrf:await hash(csrf),state:f.state,
        pkce:f.code_challenge,until:now+300000});
      return page(c,id,csrf,cookie);
    }
    if(path.startsWith("/owner/")) {
      if(!auth.startsWith("Bearer ") || !same(c.agent,await hash(auth.slice(7)))) return fail("unauthorized",401);
      if(path==="/owner/revoke") {
        delete s.grant; delete s.code; s.pending=[];
        return reply({revoked:true});
      }
      const p=s.pending.find(p=>p.id===f.request);
      if(!p || p.proof) return fail();
      const proof=random(16);
      p.proof=await hash(proof);
      return reply({proof});
    }
    if(path==="/consent") {
      const cookie=/(?:^|;\s*)__Host-gateway=([\w-]{43})(?:;|$)/.exec(cookies);
      if(!cookie) return fail();
      const digest=await hash(cookie[1]);
      const p=s.pending.find(p=>p.cookie===digest);
      if(!p || !same(p.csrf,await hash(f.csrf||""))) return fail();
      s.pending=s.pending.filter(x=>x!==p);
      const dest=new URL(c.redirectUri);
      dest.searchParams.set("state",p.state);
      dest.searchParams.set("iss",c.origin);
      if(f.decision==="deny") dest.searchParams.set("error","access_denied");
      else {
        if(f.decision!=="approve" || !same(p.proof,await hash(f.proof||""))) return fail("access_denied",403);
        const code=random();
        s.code={digest:await hash(code),pkce:p.pkce,until:now+60000};
        dest.searchParams.set("code",code);
      }
      return new Response(null,{status:303,headers:{...headers,Location:dest.href,
        "Set-Cookie":"__Host-gateway=; Secure; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"}});
    }
    if(c.clientMode===cimdMode) {
      // Public-client mode, not anonymous authorization: code/refresh
      // possession, S256 and owner consent remain required. No claim of
      // cryptographic authentication of the OpenAI application.
      if(auth || f.client_id!==c.clientId || f.client_secret!==undefined ||
          f.client_assertion!==undefined || f.client_assertion_type!==undefined)
        return fail("invalid_client",401);
    } else {
      let basic="";
      try { if(/^Basic /i.test(auth)) basic=atob(auth.slice(6)); } catch { /* reject */ }
      if(!basic.startsWith(c.clientId+":") || !same(c.secretHash,await hash(basic.slice(c.clientId.length+1))))
        return fail("invalid_client",401,{"WWW-Authenticate":'Basic realm="gateway"'});
      if(f.client_secret!==undefined || (f.client_id!==undefined && f.client_id!==c.clientId)) return fail();
    }
    let g=s.grant;
    if(path==="/revoke") {
      if(!f.token) return fail();
      const d=await hash(f.token);
      if(g && [g.access,g.refresh].includes(d)) delete s.grant;
      return reply({});
    }
    if(path!=="/token") return fail();
    if(f.scope!==undefined && f.scope!==scope) return fail("invalid_scope");
    if(f.resource!==c.resource && (f.resource!==undefined || f.grant_type!=="refresh_token"))
      return fail("invalid_target");
    if(f.grant_type==="authorization_code") {
      const code=s.code, digest=await hash(f.code||"");
      if(!code || !same(code.digest,digest) || code.until<=now) {
        if(g?.source===digest) delete s.grant;
        return fail("invalid_grant");
      }
      delete s.code;
      if(f.redirect_uri!==c.redirectUri || !/^[\w.~-]{43,128}$/.test(f.code_verifier||"") ||
         !same(code.pkce,base64(await sha(f.code_verifier)))) return fail("invalid_grant");
      g=s.grant={source:digest,id:await hash(random()),until:now+7*86400000,used:[]};
      s.pending=[];
    } else if(f.grant_type==="refresh_token") {
      const digest=await hash(f.refresh_token||"");
      if(!g || now>=g.until || !same(g.refresh,digest) || g.used.length>=1000) {
        if(g?.used.includes(digest)) delete s.grant;
        return fail("invalid_grant");
      }
      g.used.push(digest);
    } else return fail("unsupported_grant_type");
    const access=random(), refresh=random();
    const ttl=Math.min(900,Math.floor((g.until-now)/1000));
    if(ttl<1) return fail("invalid_grant");
    g.access=await hash(access); g.refresh=await hash(refresh); g.expires=now+ttl*1000;
    return reply({token_type:"Bearer",scope,access_token:access,refresh_token:refresh,expires_in:ttl});
  }
}
