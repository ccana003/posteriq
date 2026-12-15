"""Exercise real Functions handlers and delegated JWT validation, with offline RSA keys."""
import json
import os
import time
import unittest
import uuid
from unittest.mock import patch

import azure.functions as func
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

import account_auth
import function_app as api


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.tenant, self.api, self.web, self.owner = [str(uuid.uuid4()) for _ in range(4)]
        self.enterContext(patch.dict(os.environ, {
            "POSTERIQ_TENANT_ID": self.tenant, "POSTERIQ_API_CLIENT_ID": self.api,
            "POSTERIQ_WEB_CLIENT_ID": self.web}))
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.keys = self.enterContext(patch.object(account_auth, "signing_keys"))
        self.keys.return_value.get_signing_key_from_jwt.return_value.key = self.key.public_key()

    def request(self, **changes):
        now = int(time.time())
        claims = dict(iss=f"https://login.microsoftonline.com/{self.tenant}/v2.0",
                      aud=self.api, tid=self.tenant, oid=self.owner, azp=self.web,
                      ver="2.0", scp="access_as_user", iat=now, nbf=now, exp=now+600)
        claims.update(changes)
        token = jwt.encode(claims, self.key, algorithm="RS256")
        return func.HttpRequest(method="GET", url="/api/account/me", body=b"",
                                headers={"Authorization": "Bearer " + token})

    def test_delegation_and_profile(self):
        store = self.enterContext(patch.object(api, "UserStore")).return_value
        store.register.return_value = {"role": "researcher"}
        response = api.account_me(self.request(scp="read access_as_user", name="Example",
                                               preferred_username="user@example.invalid"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        identity = store.register.call_args.args[0]
        self.assertEqual((identity.provider, identity.subject, identity.name),
                         ("aad:" + self.tenant, self.owner, "Example"))
        store.reset_mock()
        for changes in [dict(oid="invalid"), dict(oid=None), dict(aud=[self.api, self.web]),
                        dict(exp=0), dict(iat=time.time()+400), dict(iss="invalid")]:
            self.assertEqual(api.account_me(self.request(**changes)).status_code, 401)
        for changes in [dict(azp=self.api), dict(tid=self.web), dict(ver="1.0"),
                        dict(scp="other_access_as_user"), dict(scp=None), dict(idtyp="app")]:
            self.assertEqual(api.account_me(self.request(**changes)).status_code, 403)
        store.register.assert_not_called()

    def test_service_outage(self):
        self.keys.return_value.get_signing_key_from_jwt.side_effect = jwt.PyJWKClientConnectionError("private")
        response = api.account_me(self.request())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"private", response.get_body())

    def test_no_route_trusts_browser_identity(self):
        req = func.HttpRequest(method="GET", url="/", body=b"", headers={"X-MS-CLIENT-PRINCIPAL": "admin"})
        for handler in [api.account_me, api.account_users, api.account_assign, api.account_posters,
                        api.account_poster, api.upload_poster, api.preview_poster, api.extract_poster,
                        api.review_poster, api.ai_test, api.poster_builder_action, api.get_knowledge,
                        api.create_knowledge, api.change_knowledge]:
            self.assertEqual(handler(req).status_code, 401)

    def test_missing_configuration_and_storage_fail_closed(self):
        with patch.dict(os.environ, {"POSTERIQ_WEB_CLIENT_ID": ""}):
            self.assertEqual(api.account_config(self.request()).status_code, 503)
        with patch.object(api, "UserStore", side_effect=RuntimeError("secret")):
            response = api.account_me(self.request())
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("secret", json.loads(response.get_body())["error"])
