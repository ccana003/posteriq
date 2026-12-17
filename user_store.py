"""Private blob-backed role registry. No HTTP identity is trusted here."""
import hashlib
import json
import os
from datetime import datetime, timezone

from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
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
        self.service = None
        if blob is None:
            service = BlobServiceClient.from_connection_string(os.environ["POSTERIQ_STORAGE_CONNECTION_STRING"])
            self.service = service
            blob = service.get_blob_client("posteriq-users", "registry.json")
        self.blob = blob

    def transaction(self, operation):
        # Registry and audit events share one conditional write, preventing lost updates.
        for _ in range(5):
            try:
                download = self.blob.download_blob()
                state = json.loads(download.readall())
            except ResourceNotFoundError as exc:
                if exc.error_code == "ContainerNotFound":
                    raise RuntimeError("Registry unavailable") from exc
                try:
                    self.blob.upload_blob(json.dumps({"users": {}, "audit": []}), overwrite=False)
                except ResourceExistsError:
                    pass
                continue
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

    def _prepare_storage(self):
        # Called only during explicitly configured bootstrap, after token validation.
        # Create the poster container first so no registry can be initialized while
        # poster storage is unavailable. Never change ACLs on an existing container.
        for name in ("posteriq-user-posters", "posteriq-users"):
            container = self.service.get_container_client(name)
            try:
                properties = container.get_container_properties()
            except ResourceNotFoundError:
                try:
                    container.create_container(public_access=None)
                except ResourceExistsError:
                    pass  # Another instance completed setup.
                properties = container.get_container_properties()
            if properties.public_access:
                raise RuntimeError("Private account storage required")

    def register(self, identity):
        key = identity_key(identity)
        bootstrap = bootstrap_role(identity) == "super_administrator"
        if bootstrap and self.service is not None:
            self._prepare_storage()

        def operation(state):
            users = state["users"]
            existing = users.get(key)
            profile = {"email": identity.email, "name": identity.name}
            user = existing or {"id": key, "created_at": now(), "role": "researcher"}
            changed = not existing or any(user.get(k) != v for k, v in profile.items())
            user.update(profile)
            # Also handle a first sign-in before the operator set bootstrap values.
            if user["role"] != "super_administrator" and bootstrap:
                if any(u["role"] == "super_administrator" for u in users.values()):
                    raise PermissionError("Bootstrap already completed")
                user["role"] = "super_administrator"
                changed = True
                state["audit"].append({"at": now(), "actor": key, "target": key, "action": "bootstrap"})
            if not existing:
                state["audit"].append({"at": now(), "actor": key, "target": key,
                                       "action": "register", "role": user["role"]})
            users[key] = user
            return dict(user), changed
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
