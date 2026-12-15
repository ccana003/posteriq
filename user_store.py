"""Private blob-backed role registry. No HTTP identity is trusted here."""
import hashlib
import json
import os
from datetime import datetime, timezone

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError
from azure.storage.blob import BlobServiceClient
from user_roles import bootstrap_role, can_assign_role

def identity_key(identity):
    if not identity.provider or not identity.subject:
        raise ValueError("Verified provider and subject required")
    return hashlib.sha256(json.dumps([identity.provider, identity.subject]).encode()).hexdigest()

def now():
    return datetime.now(timezone.utc).isoformat()

class UserStore:
    def __init__(self, blob=None):
        if blob is None:
            service = BlobServiceClient.from_connection_string(os.environ["POSTERIQ_STORAGE_CONNECTION_STRING"])
            blob = service.get_blob_client("posteriq-users", "registry.json")
        self.blob = blob

    def transaction(self, operation):
        # Registry and audit events share one conditional write, preventing lost updates.
        try:
            self.blob.upload_blob(json.dumps({"users": {}, "audit": []}), overwrite=False)
        except ResourceExistsError:
            pass
        for _ in range(5):
            download = self.blob.download_blob()
            state = json.loads(download.readall())
            result, changed = operation(state)
            if not changed:
                return result
            try:
                self.blob.upload_blob(json.dumps(state), overwrite=True,
                    etag=download.properties.etag, match_condition=MatchConditions.IfNotModified)
                return result
            except ResourceModifiedError:
                continue
        raise RuntimeError("Concurrent user changes; retry")

    def register(self, identity):
        key = identity_key(identity)
        def operation(state):
            users = state["users"]
            existing = users.get(key)
            if existing:
                return dict(existing), False
            role = bootstrap_role(identity)
            if role == "super_administrator" and any(u["role"] == role for u in users.values()):
                raise PermissionError("Bootstrap already completed; migration requires operator review")
            user = {"id": key, "email": identity.email, "role": role, "created_at": now()}
            users[key] = user
            state["audit"].append({"at": now(), "actor": key, "target": key, "action": "register", "role": role})
            return dict(user), True
        return self.transaction(operation)

    def list_users(self, actor):
        def operation(state):
            user = state["users"].get(identity_key(actor), {})
            if user.get("role") not in {"administrator", "super_administrator"}:
                raise PermissionError("Administrator required")
            return list(state["users"].values()), False
        return self.transaction(operation)

    def assign(self, actor, target, role):
        actor_key = identity_key(actor)
        def operation(state):
            users = state["users"]
            acting = users.get(actor_key, {})
            selected = users.get(target)
            if not selected or not can_assign_role(acting.get("role"), selected["role"], role):
                raise PermissionError("Role change not permitted")
            previous = selected["role"]
            if previous == role:
                return dict(selected), False
            selected["role"] = role
            state["audit"].append({"at": now(), "actor": actor_key, "target": target,
                "action": "role_change", "previous": previous, "role": role})
            return dict(selected), True
        return self.transaction(operation)
