"""Run with azurite-blob on PATH. Creates its own disposable loopback-only storage."""
import base64
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

import azure.functions as func
from azure.storage.blob import BlobServiceClient
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import function_app as api

TEST_MODULES = Path(__file__).resolve().parents[1] / "deploy/test/node_modules"


class DisposableStorage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Never pass personal cloud settings to the emulator or browser.
        cls.enterClassContext(patch.dict(os.environ, {
            key: value for key, value in os.environ.items()
            if not key.upper().startswith(("POSTERIQ_", "AZURE_", "OPENAI_", "AZURITE_"))
        }, clear=True))
        cls.enterClassContext(patch("knowledge_manager.KNOWLEDGE_CONTAINER", "knowledge"))
        for factory in ("get_openai_client", "get_document_intelligence_client"):
            cls.enterClassContext(patch.object(api, factory, side_effect=AssertionError("Live service disabled")))
        folder = cls.enterClassContext(tempfile.TemporaryDirectory())
        key = base64.b64encode(secrets.token_bytes(32)).decode()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        # Run Node directly for project-local installs, including Windows.
        local = TEST_MODULES / "azurite/dist/src/blob/main.js"
        command = ["node", str(local)] if local.is_file() else ["azurite-blob"]
        process = subprocess.Popen([*command, "--location", folder, "--silent", "--disableTelemetry",
                                    "--blobHost", "127.0.0.1",
                                    "--blobPort", str(port), "--skipApiVersionCheck"],
                                   env={**os.environ, "AZURITE_ACCOUNTS": "fixture:" + key})
        cls.addClassCleanup(process.wait, 10)
        cls.addClassCleanup(process.terminate)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=.2).close()
                break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Azurite did not start")
        connection = (f"DefaultEndpointsProtocol=http;AccountName=fixture;AccountKey={key};"
                      f"BlobEndpoint=http://127.0.0.1:{port}/fixture;")
        cls.enterClassContext(patch.dict(os.environ, {
            "POSTERIQ_STORAGE_CONNECTION_STRING": connection, "POSTERIQ_POSTERS_CONTAINER": "posters",
            "POSTERIQ_BOOTSTRAP_PROVIDER": "", "POSTERIQ_BOOTSTRAP_SUBJECT": "", "POSTERIQ_BOOTSTRAP_EMAIL": ""}))
        cls.service = BlobServiceClient.from_connection_string(connection)
        for name in ["posteriq-users", "posteriq-user-posters", "posters"]:
            cls.service.create_container(name)


class StorageTests(DisposableStorage):
    def setUp(self):
        self.claims = self.enterContext(patch.object(api, "verified_claims"))
        self.a, self.b = str(uuid.uuid4()), str(uuid.uuid4())

    def call(self, handler, oid, method="GET", payload=None, status=200, version=None, **params):
        self.claims.return_value = {"tid": "tenant", "oid": oid, "preferred_username": "same@example.invalid"}
        req = func.HttpRequest(method=method, url="/api", body=json.dumps(payload).encode(),
                               route_params=params, headers={"If-Match": version} if version else {})
        response = handler(req)
        self.assertEqual(response.status_code, status, response.get_body()[:200])
        if response.mimetype == "image/png":
            return response.get_body()
        return json.loads(response.get_body())

    def test_initial_setup_requires_verified_bootstrap_and_keeps_containers_private(self):
        # DisposableStorage is a new local emulator. Use a separate container
        # namespace for this test so no other test's registry is affected.
        service = self.service
        class Isolated:
            def get_container_client(self, name):
                return service.get_container_client("setup-" + name)

            def get_blob_client(self, name, blob):
                return service.get_blob_client("setup-" + name, blob)

        isolated = Isolated()
        names = ["posteriq-users", "posteriq-user-posters"]
        with patch("user_store.BlobServiceClient.from_connection_string", return_value=isolated):
            with patch.dict(os.environ, {"POSTERIQ_BOOTSTRAP_PROVIDER": "aad:tenant",
                                         "POSTERIQ_BOOTSTRAP_SUBJECT": self.a,
                                         "POSTERIQ_BOOTSTRAP_EMAIL": "same@example.invalid"}):
                self.call(api.account_me, self.b, status=503)
                self.assertFalse(any(isolated.get_container_client(n).exists() for n in names))
                for _ in range(2):
                    self.assertEqual(self.call(api.account_me, self.a)["role"], "super_administrator")
                for name in names:
                    self.assertIsNone(isolated.get_container_client(name).get_container_properties().public_access)
            self.assertEqual(self.call(api.account_me, self.a)["role"], "super_administrator")
            self.assertEqual(self.call(api.account_me, self.b)["role"], "researcher")

    def test_registration_bootstrap_delegation_and_revocation(self):
        a = self.call(api.account_me, self.a)
        b = self.call(api.account_me, self.b)
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(a["role"], "researcher")
        self.call(api.account_users, self.a, status=403)
        with patch.dict(os.environ, {"POSTERIQ_BOOTSTRAP_PROVIDER":"aad:tenant",
                                     "POSTERIQ_BOOTSTRAP_SUBJECT":self.a,
                                     "POSTERIQ_BOOTSTRAP_EMAIL":"same@example.invalid"}):
            self.assertEqual(self.call(api.account_me, self.b)["role"], "researcher")
            self.assertEqual(self.call(api.account_me, self.a)["role"], "super_administrator")
        self.assertEqual(self.call(api.account_me, self.a)["role"], "super_administrator")
        self.call(api.account_assign, self.a, "PATCH", {"role":"administrator"}, target=b["id"])
        self.call(api.account_users, self.b)
        self.call(api.account_assign, self.b, "PATCH", {"role":"researcher"}, 403, target=a["id"])
        self.call(api.account_assign, self.a, "PATCH", {"role":"super_administrator"}, 403, target=b["id"])
        other = self.call(api.account_me, str(uuid.uuid4()))
        self.call(api.account_assign, self.b, "PATCH", {"role":"guidance_manager"}, target=other["id"])
        self.call(api.account_assign, self.a, "PATCH", {"role":"researcher"}, target=b["id"])
        self.call(api.account_users, self.b, status=403)
        self.call(api.get_knowledge, self.b, status=403)
        registry = self.service.get_blob_client("posteriq-users", "registry.json")
        state = json.loads(registry.download_blob().readall())
        self.assertEqual(sum(e["action"] == "bootstrap" for e in state["audit"]), 1)
        self.assertEqual(state["audit"][-1]["previous"], "administrator")

    def test_owner_isolation_and_versions(self):
        payload = {"title":"Résumé ☀", "draft":{"version":1,"sections":[]}, "owner":self.b}
        record = self.call(api.account_posters, self.a, "POST", payload)
        params = {"poster_id":record["id"]}
        listing = self.call(api.account_posters, self.a)["posters"]
        self.assertEqual(listing, [{k:v for k,v in record.items() if k != "draft"}])
        self.assertEqual(self.call(api.account_posters, self.b)["posters"], [])
        self.assertEqual(self.call(api.account_poster, self.a, **params), record)
        for method in ["GET", "PUT", "DELETE"]:
            self.call(api.account_poster, self.b, method, payload, 404, record["etag"], **params)
        for bad in [None, "*", " * ", '"a","b"']:
            self.call(api.account_poster, self.a, "PUT", payload, 400, bad, **params)
        updated = self.call(api.account_poster, self.a, "PUT", dict(payload, title="New"),
                            version=record["etag"], **params)
        for method in ["PUT", "DELETE"]:
            self.call(api.account_poster, self.a, method, payload, 409, record["etag"], **params)
        self.call(api.account_poster, self.a, "DELETE", version=updated["etag"], **params)
        self.call(api.account_poster, self.a, status=404, **params)

    def test_pdf_preview_and_analysis_isolation(self):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((36, 36), "sample")
            data = pdf.tobytes()
        body = (b'--test\r\nContent-Disposition: form-data; name="file"; filename="test.pdf"\r\n'
                b'Content-Type: application/pdf\r\n\r\n' + data + b'\r\n--test--\r\n')
        self.claims.return_value = {"tid":"tenant", "oid":self.a}
        response = api.upload_poster(func.HttpRequest(method="POST", url="/api/posters", body=body,
                                     headers={"Content-Type":"multipart/form-data; boundary=test"}))
        self.assertEqual(response.status_code, 201)
        poster_id = json.loads(response.get_body())["poster_id"]
        self.assertTrue(self.call(api.preview_poster, self.a, poster_id=poster_id).startswith(b"\x89PNG"))
        for handler in (api.preview_poster, api.extract_poster, api.review_poster):
            self.call(handler, self.b, status=404, poster_id=poster_id)


if __name__ == "__main__":
    unittest.main()
