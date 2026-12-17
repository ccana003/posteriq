"""Exercise the real MSAL client, Function handlers and Blob SDK with synthetic identities.

Playwright supplies offline Microsoft and SWA responses. All browser requests
are intercepted. No live credentials, Azure resources or deployment are used.
"""
import base64
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
import uuid
import zipfile

import azure.functions as func
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from playwright.sync_api import sync_playwright, expect, Error as PlaywrightError

from azurite_accounts import DisposableStorage, TEST_MODULES
import function_app as api
import account_auth
from scripts.build_frontend_zip import build

SITE = "https://site.example.invalid"
API = "https://api.example.invalid"
LOGIN = "https://login.microsoftonline.com"


def guid():
    return str(uuid.uuid4())


def encode(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


class AccountIntegration(DisposableStorage):
    interactive = False

    def setUp(self):
        self.tenant, self.audience, self.client = guid(), guid(), guid()
        self.admin, self.author = guid(), guid()
        self.names = {self.admin: "admin@example.invalid", self.author: "author@example.invalid"}
        self.enterContext(patch.dict(os.environ, {
            "POSTERIQ_TENANT_ID": self.tenant,
            "POSTERIQ_API_CLIENT_ID": self.audience,
            "POSTERIQ_WEB_CLIENT_ID": self.client,
            "POSTERIQ_BOOTSTRAP_PROVIDER": "aad:" + self.tenant,
            "POSTERIQ_BOOTSTRAP_SUBJECT": self.admin,
            "POSTERIQ_BOOTSTRAP_EMAIL": self.names[self.admin]}))
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        # Replace only the remote public key lookup. Keep token verification intact.
        keys = self.enterContext(patch.object(account_auth, "signing_keys"))
        keys.return_value.get_signing_key_from_jwt.return_value.key = self.key.public_key()
        self.routes = []
        for entry in api.app.get_functions():
            binding = entry.get_bindings()[0].get_dict_repr()
            pattern = re.sub(r"{(\w+)}", r"(?P<\1>[^/]+)", binding["route"])
            self.routes.append((pattern, [m.value for m in binding["methods"]], entry.get_user_function()))
        self.refreshes = 0
        self.errors = []
        self.msal = Path(os.getenv("MSAL_BROWSER_JS",
            TEST_MODULES / "@azure/msal-browser/lib/msal-browser.min.js")).read_bytes()
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        build(API, folder / "site.zip")
        self.static = self.enterContext(zipfile.ZipFile(folder / "site.zip"))
        self.service.create_container("knowledge")
        playwright = self.enterContext(sync_playwright())
        self.browser = playwright.chromium.launch(executable_path=shutil.which("chromium"),
                                                  headless=not self.interactive)
        self.addCleanup(self.browser.close)

    def dispatch(self, route, url):
        request = route.request
        # Keep AI generation, article import, and PDF analysis out of the demo.
        if not re.fullmatch(r"/api/(account/.*|knowledge(/[^/]+)?)", url.path):
            return route.fulfill(status=503, headers={"Access-Control-Allow-Origin": SITE},
                                 json={"error": "This service is disabled in the local demo."})
        for pattern, methods, handler in self.routes:
            match = re.fullmatch("/api/" + pattern, url.path)
            if not match or request.method not in methods:
                continue
            response = handler(func.HttpRequest(
                method=request.method, url=request.url, headers=request.headers,
                route_params=match.groupdict(), body=request.post_data_buffer or b""))
            return route.fulfill(status=response.status_code, body=response.get_body(),
                                 content_type=response.mimetype, headers={"Access-Control-Allow-Origin": SITE})
        raise AssertionError(f"Unknown route {request.method} {url.path}")

    def open_session(self, oid, path, *, swa_oid=None, swa_tenant=None, popup=False, redirect_error=None):
        context = self.browser.new_context(service_workers="block")
        page = context.new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        login = self.names[oid]
        flow = {}
        scope = "api://" + self.audience + "/access_as_user"
        issuer = f"{LOGIN}/{self.tenant}/v2.0"
        oauth = f"{LOGIN}/{self.tenant}/oauth2/v2.0"
        cors = {"Access-Control-Allow-Origin": SITE}

        def intercept(route):
            request = route.request
            url = urlsplit(request.url)
            origin = f"{url.scheme}://{url.netloc}"
            if origin == API:
                return self.dispatch(route, url)
            if origin == SITE:
                if url.path == "/.auth/me":
                    namespace = "http://schemas.microsoft.com/identity/claims/"
                    return route.fulfill(json={"clientPrincipal": {
                        "identityProvider": "aad", "userDetails": login, "userRoles": ["authenticated"],
                        "claims": [{"typ": namespace + "objectidentifier", "val": swa_oid or oid},
                                   {"typ": namespace + "tenantid", "val": swa_tenant or self.tenant},
                                   {"typ": "preferred_username", "val": login}]}})
                if url.path == "/.auth/logout":
                    return route.fulfill(body="Signed out", content_type="text/html")
                name = url.path.lstrip("/") or "index.html"
                if name not in self.static.namelist():
                    return route.fulfill(status=404)
                return route.fulfill(body=self.static.read(name), content_type=mimetypes.guess_type(name)[0])
            if origin == "https://cdn.jsdelivr.net" and url.path.endswith("/msal-browser.min.js"):
                return route.fulfill(body=self.msal, content_type="application/javascript", headers=cors)
            if origin != LOGIN:
                return route.abort()
            if url.path.endswith("/openid-configuration"):
                return route.fulfill(json={"issuer": issuer, "authorization_endpoint": oauth + "/authorize",
                    "token_endpoint": oauth + "/token", "end_session_endpoint": oauth + "/logout",
                    "jwks_uri": issuer + "/keys"}, headers=cors)
            if url.path.endswith("/authorize"):
                params = {k: v[0] for k, v in parse_qs(url.query).items()}
                self.assertEqual(params["client_id"], self.client)
                self.assertEqual(params["redirect_uri"], SITE + "/account-auth.html")
                if params.get("prompt") != "select_account":
                    self.assertEqual(params["login_hint"], login)
                self.assertEqual(params["code_challenge_method"], "S256")
                self.assertIn(scope, params["scope"].split())
                flow.update(params, code=guid())
                result = {"code": flow["code"]}
                if popup and params.get("prompt") == "none":
                    result = {"error": "login_required", "error_description": "Interactive sign-in required"}
                elif redirect_error:
                    result = {"error": "invalid_request", "error_description": redirect_error + ": private details"}
                fragment = urlencode({**result, "state": params["state"]})
                target = json.dumps(params["redirect_uri"] + "#" + fragment)
                return route.fulfill(content_type="text/html", body=f"<script>location.replace({target})</script>")
            self.assertTrue(url.path.endswith("/token"))
            form = parse_qs(request.post_data)
            if form["grant_type"] == ["authorization_code"]:
                self.assertEqual(form["code"], [flow["code"]])
                self.assertEqual(encode(hashlib.sha256(form["code_verifier"][0].encode()).digest()),
                                 flow["code_challenge"])
            else:
                self.assertEqual(form["grant_type"], ["refresh_token"])
                self.refreshes += 1
            now = int(time.time())
            common = dict(tid=self.tenant, iss=issuer, ver="2.0", oid=oid, sub=oid, name=login,
                          preferred_username=login, exp=now+3600, iat=now, nbf=now)

            def sign(**fields):
                return jwt.encode({**common, **fields}, self.key, algorithm="RS256")

            # Reject the initial token once to verify automatic refresh and retry.
            audience = self.audience if self.refreshes else guid()
            access = dict(aud=audience, azp=self.client, scp="access_as_user")
            if oid == self.admin:
                # A v2 MSAL sign-in may issue a v1 access token for this API.
                access = dict(aud="api://" + audience, appid=self.client, scp="access_as_user",
                              ver="1.0", iss=f"https://sts.windows.net/{self.tenant}/",
                              preferred_username=None, upn=login)
            return route.fulfill(headers=cors, json={
                "token_type": "Bearer", "scope": scope, "expires_in": 3600,
                "access_token": sign(**access),
                "id_token": sign(aud=self.client, nonce=flow["nonce"]), "refresh_token": guid(),
                "client_info": encode(json.dumps({"uid": oid, "utid": self.tenant}).encode())})

        context.route("**/*", intercept)
        page.goto(SITE + path)
        if popup:
            page.get_by_role("button", name="Connect Microsoft account").click()
        if redirect_error:
            expect(page.locator("#accountStatus")).to_contain_text(redirect_error)
            expect(page.locator("#accountStatus")).to_contain_text(SITE + "/account-auth.html")
            expect(page.locator("#accountStatus")).not_to_contain_text("private details")
            expect(page.locator("main")).to_be_hidden()
            page.close()
        elif swa_tenant or swa_oid:
            reason = "different Microsoft directories" if swa_tenant else "Choose the same Microsoft account"
            expect(page.locator("#accountStatus")).to_contain_text(reason, timeout=10000)
            expect(page.locator("main")).to_be_hidden()
            page.close()
        else:
            expect(page.locator("#accountGate")).to_be_hidden(timeout=10000)
        return page

    def demo(self):
        """Open two isolated profiles until the operator closes both windows."""
        author = self.open_session(self.author, "/builder.html")
        admin = self.open_session(self.admin, "/users.html")
        expect(admin.locator("#accountList select")).to_have_value("researcher")
        print("Local demo only. Use synthetic data. AI and PDF services are disabled. "
              "Close both windows to discard demo storage.", flush=True)
        while self.browser.is_connected():
            page = next((p for p in (author, admin) if not p.is_closed()), None)
            if page is None:
                break
            try:
                page.wait_for_timeout(300)
            except PlaywrightError:
                if not page.is_closed() and self.browser.is_connected():
                    raise

    def test_browser_to_blob(self):
        # Same display address with a mismatched tenant or object must fail before registration.
        self.open_session(self.author, "/builder.html", swa_tenant=guid())
        self.open_session(self.author, "/builder.html", swa_oid=guid())
        for code in ("AADSTS50011", "AADSTS9002326"):
            self.open_session(self.author, "/builder.html", redirect_error=code)
        self.assertFalse(self.service.get_blob_client("posteriq-users", "registry.json").exists())
        author = self.open_session(self.author, "/builder.html")
        self.assertEqual(self.refreshes, 1)
        for path in ("/builder/plan", "/posters/test/extract", "/ai-test"):
            self.assertEqual(author.evaluate(
                "path => PosterAccount.request(path, {method:'POST'}).then(r => r.status)", path), 503)
        expect(author.locator("#guidanceLink")).to_be_hidden()
        author.wait_for_function("!document.querySelector('main').inert")
        author.locator("#posterTitle").fill("Cross-device study")
        author.locator("#saveWorkspaceCopy").click()
        expect(author.locator("#builderMessage")).to_have_text("Saved to My Posters.")

        # A new browser profile has no MSAL session or IndexedDB recovery draft.
        # Exercise MSAL's real popup when the browser cannot reuse silent sign-in.
        second = self.open_session(self.author, "/my-posters.html", popup=True)
        open_poster = second.get_by_role("link", name="Cross-device study")
        poster_id = parse_qs(urlsplit(open_poster.get_attribute("href")).query)["workspace"][0]
        open_poster.click()
        expect(second.locator("#posterTitle")).to_have_value("Cross-device study")

        admin = self.open_session(self.admin, "/users.html")
        expect(admin.locator("#accountDetails")).to_contain_text("Super Administrator")
        self.assertEqual(admin.evaluate("id => PosterAccount.request('/account/posters/' + id).then(r => r.status)", poster_id), 404)
        check = "() => PosterAccount.request('/knowledge').then(r => r.status)"
        self.assertEqual(author.evaluate(check), 403)
        admin.locator("#accountList select").select_option("guidance_manager")
        admin.get_by_role("button", name="Save role").click()
        expect(admin.locator("#listStatus")).to_contain_text("Guidance Manager")
        self.assertEqual(author.evaluate(check), 200)
        admin.locator("#accountList select").select_option("researcher")
        admin.get_by_role("button", name="Save role").click()
        expect(admin.locator("#listStatus")).to_contain_text("Researcher")
        self.assertEqual(author.evaluate(check), 403)
        admin.locator("#accountName").click()
        admin.locator("#accountLogout").click()
        admin.wait_for_url("**/.auth/logout**")
        self.assertFalse(admin.evaluate("""() => Object.keys(sessionStorage).some(k =>
            k.includes("accesstoken") || k.includes("refreshtoken"))"""))
        self.assertFalse(self.errors, self.errors)


if __name__ == "__main__":
    if sys.argv[1:] == ["--demo"]:
        AccountIntegration.interactive = True
        unittest.main(argv=[sys.argv[0], "AccountIntegration.demo"])
    else:
        unittest.main()
