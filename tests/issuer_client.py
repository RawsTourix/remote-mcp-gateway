"""Real SDK discovery and PKCE with an isolated browser and synthetic owner."""
import re
from urllib.parse import parse_qs, urlsplit

import httpx
from mcp.client.auth import OAuthClientProvider
from mcp.shared.auth import OAuthClientInformationFull

CLIENT = "synthetic-registration-only"
CALLBACK = "https://client.invalid/return"


class Memory:
    tokens = None

    def __init__(self, secret, client=CLIENT, callback=CALLBACK):
        self.info = OAuthClientInformationFull(
            client_id=client, client_secret=secret, redirect_uris=[callback],
            token_endpoint_auth_method="client_secret_basic" if secret else "none", scope="gateway:access",
            grant_types=["authorization_code", "refresh_token"], response_types=["code"],
        )

    async def get_tokens(self):
        return self.tokens

    async def set_tokens(self, tokens):
        self.tokens = tokens

    async def get_client_info(self):
        return self.info

    async def set_client_info(self, info):
        raise AssertionError("unexpected dynamic registration")


async def authorize(case, public=None):
    storage = Memory(None, **public) if public else Memory(case.client)
    async with httpx.AsyncClient(base_url=case.origin, trust_env=False, verify=case.tls) as web:
        async def redirect(url):
            nonlocal result
            assert url.startswith(case.origin + "/authorize?")
            page = await web.get(url)
            assert page.status_code == 200, page.text
            csrf = re.search('name="csrf" value="([\\w-]+)"', page.text)[1]
            request = re.search("ID <strong>([\\w-]+)", page.text)[1]
            proof = await web.post("/owner/code", data={"request": request},
                                   headers={"Authorization": "Bearer " + case.agent})
            assert proof.status_code == 200, proof.text
            form = {"csrf": csrf, "decision": "approve", "proof": proof.json()["proof"]}
            consent = await web.post("/consent", data=form, headers={"Origin": case.origin})
            assert consent.status_code == 303, consent.text
            target = consent.headers["Location"]
            assert target.startswith((public["callback"] if public else CALLBACK) + "?")
            result = parse_qs(urlsplit(target).query)
            assert result["iss"] == [case.origin]

        result = {}

        async def callback():
            return result["code"][0], result["state"][0]

        provider = OAuthClientProvider(case.url, storage.info, storage, redirect, callback)
        response = await web.get(case.url, auth=provider)
        # Successful authentication reaches the POST-only MCP transport.
        assert response.status_code == 405, response.text
    case.headers["Authorization"] = "Bearer " + storage.tokens.access_token
    return storage.tokens
