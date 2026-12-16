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
                        dict(exp=0), dict(iat=time.time()+400), dict(iss="invalid"),
                        dict(ver="1.0"), dict(ver="3.0")]:
            self.assertEqual(api.account_me(self.request(**changes)).status_code, 401)
        for changes in [dict(azp=self.api), dict(tid=self.web),
                        dict(scp="other_access_as_user"), dict(scp=None), dict(idtyp="app")]:
            self.assertEqual(api.account_me(self.request(**changes)).status_code, 403)
        store.register.assert_not_called()

    def test_v1_delegation_requires_registered_uri_issuer_and_appid(self):
        store = self.enterContext(patch.object(api, "UserStore")).return_value
        store.register.return_value = {"role": "researcher"}
        v1 = dict(iss=f"https://sts.windows.net/{self.tenant}/", aud="api://" + self.api,
                  ver="1.0", appid=self.web, azp=None, unique_name="user@example.invalid")
        self.assertEqual(api.account_me(self.request(**v1)).status_code, 200)
        self.keys.assert_called_with(self.tenant, "1.0")
        self.assertEqual(store.register.call_args.args[0].email, "user@example.invalid")
        store.reset_mock()
        for changes in [dict(aud=self.api), dict(aud="api://" + self.web), dict(exp=0),
                        dict(iss=f"https://login.microsoftonline.com/{self.tenant}/v2.0"),
                        dict(iss=f"https://sts.windows.net/{self.owner}/")]:
            self.assertEqual(api.account_me(self.request(**{**v1, **changes})).status_code, 401)
        for changes in [dict(tid=self.web), dict(appid=self.api), dict(appid=None, azp=self.web),
                        dict(scp="read"), dict(idtyp="app")]:
            self.assertEqual(api.account_me(self.request(**{**v1, **changes})).status_code, 403)
        store.register.assert_not_called()

    def test_bootstrap_rejects_public_storage_without_writing(self):
        with patch.dict(os.environ, {
            "POSTERIQ_BOOTSTRAP_PROVIDER": "aad:" + self.tenant,
            "POSTERIQ_BOOTSTRAP_SUBJECT": self.owner,
            "POSTERIQ_BOOTSTRAP_EMAIL": "admin@example.invalid",
            "POSTERIQ_STORAGE_CONNECTION_STRING": "offline",
        }), patch("user_store.BlobServiceClient.from_connection_string") as factory:
            service = factory.return_value
            container = service.get_container_client.return_value
            container.get_container_properties.return_value.public_access = "blob"
            response = api.account_me(self.request(preferred_username="admin@example.invalid"))
            self.assertEqual(response.status_code, 503)
            container.create_container.assert_not_called()
            service.get_blob_client.return_value.upload_blob.assert_not_called()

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
