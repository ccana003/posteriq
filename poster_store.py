"""Owner-scoped editable poster storage; callers must supply verified identities."""
import base64
import json
import os
import uuid
from datetime import datetime, timezone
from azure.core import MatchConditions
from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import BlobServiceClient, ContentSettings
from user_store import identity_key

class PosterStore:
    def __init__(self, container=None):
        self.container = container if container is not None else BlobServiceClient.from_connection_string(
            os.environ["POSTERIQ_STORAGE_CONNECTION_STRING"]).get_container_client("posteriq-user-posters")

    def _blob(self, identity, poster_id):
        return self.container.get_blob_client(identity_key(identity) + "/" + str(uuid.UUID(poster_id)) + ".json")

    def create(self, identity, title, draft):
        poster_id = str(uuid.uuid4())
        return self.save(identity, poster_id, title, draft, None)

    def save(self, identity, poster_id, title, draft, etag):
        if not isinstance(title, str) or not title.strip() or len(title) > 500 or not isinstance(draft, dict):
            raise ValueError("Invalid poster title or draft")
        record = {"id": str(uuid.UUID(poster_id)), "title": title.strip(), "draft": draft,
                  "modified_at": datetime.now(timezone.utc).isoformat()}
        data = json.dumps(record, allow_nan=False, ensure_ascii=False).encode()
        if len(data) > 25 * 1024 * 1024:
            raise ValueError("Draft exceeds 25 MB")
        options = {"overwrite": False} if etag is None else {
            "overwrite": True, "etag": etag, "match_condition": MatchConditions.IfNotModified}
        # List titles without downloading every poster and its embedded figures.
        metadata = {"title64": base64.b64encode(record["title"].encode()).decode(),
                    "modified_at": record["modified_at"]}
        blob = self._blob(identity, poster_id)
        if etag is not None and not blob.exists():
            raise ResourceNotFoundError("Poster not found")
        result = blob.upload_blob(
            data, metadata=metadata, content_settings=ContentSettings(content_type="application/json"), **options)
        return dict(record, etag=result["etag"])

    def get(self, identity, poster_id):
        download = self._blob(identity, poster_id).download_blob()
        return dict(json.loads(download.readall()), etag=download.properties.etag)

    def list(self, identity):
        prefix = identity_key(identity) + "/"
        records = []
        for blob in self.container.list_blobs(name_starts_with=prefix, include=["metadata"]):
            try:
                if not blob.name.endswith(".json"):
                    continue
                poster_id = str(uuid.UUID(blob.name[len(prefix):-5]))
            except ValueError:
                continue
            metadata = blob.metadata or {}
            if metadata.get("title64") and metadata.get("modified_at"):
                records.append({"id": poster_id, "title": base64.b64decode(metadata["title64"]).decode(),
                                "modified_at": metadata["modified_at"], "etag": blob.etag if blob.etag.startswith('"') else f'"{blob.etag}"'})
            else:
                try:
                    record = self.get(identity, poster_id)
                except ResourceNotFoundError:
                    continue  # Deleted during listing.
                records.append({k: record[k] for k in ("id", "title", "modified_at", "etag")})
        return sorted(records, key=lambda r: r["modified_at"], reverse=True)

    def delete(self, identity, poster_id, etag):
        if not etag:
            raise ValueError("Current version required")
        blob = self._blob(identity, poster_id)
        if not blob.exists():
            raise ResourceNotFoundError("Poster not found")
        blob.delete_blob(etag=etag, match_condition=MatchConditions.IfNotModified)
