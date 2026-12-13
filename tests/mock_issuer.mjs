// workerd globalOutbound. No network egress. This service only accepts the
// fixture's introspection request and never issues, stores or logs tokens.
export default {
  async fetch(req, env) {
    if (req.url !== "https://issuer.invalid/introspect" || req.method !== "POST" ||
        req.headers.get("Authorization") !== "Basic " + btoa("resource:test-only") ||
        req.headers.has("Cookie"))
      return new Response(null, {status: 403});
    const form = new URLSearchParams(await req.text());
    const active = form.get("token") === env.TEST_TOKEN && form.get("token_type_hint") === "access_token";
    return Response.json(active ? {
      active, iss: "https://issuer.invalid", sub: "test-user", client_id: "test-client",
      token_type: "Bearer", scope: "gateway:access", aud: env.RESOURCE,
      exp: Math.floor(Date.now() / 1000) + 60
    } : {active: false});
  }
};
