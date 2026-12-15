"""Owner-scoped editable poster storage; callers must supply verified identities."""
import json
import os
import uuid
from datetime import datetime, timezone
from azure.core import MatchConditions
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
        if not isinstance(title, str) or not title.strip() or len(title) > 300 or not isinstance(draft, dict):
            raise ValueError("Invalid poster title or draft")
        record = {"id": str(uuid.UUID(poster_id)), "title": title.strip(), "draft": draft,
                  "modified_at": datetime.now(timezone.utc).isoformat()}
        data = json.dumps(record, allow_nan=False).encode()
        if len(data) > 25 * 1024 * 1024:
            raise ValueError("Draft exceeds 25 MB")
        options = {"overwrite": False} if etag is None else {
            "overwrite": True, "etag": etag, "match_condition": MatchConditions.IfNotModified}
        result = self._blob(identity, poster_id).upload_blob(data, content_settings=ContentSettings(content_type="application/json"), **options)
        return dict(record, etag=result["etag"])

    def get(self, identity, poster_id):
        download = self._blob(identity, poster_id).download_blob()
        return dict(json.loads(download.readall()), etag=download.properties.etag)

    def list(self, identity):
        prefix = identity_key(identity) + "/"
        records = []
        for blob in self.container.list_blobs(name_starts_with=prefix):
            record = self.get(identity, blob.name[len(prefix):-5])
            records.append({k: record[k] for k in ("id", "title", "modified_at", "etag")})
        return sorted(records, key=lambda r: r["modified_at"], reverse=True)

    def delete(self, identity, poster_id, etag):
        if not etag:
            raise ValueError("Current version required")
        self._blob(identity, poster_id).delete_blob(etag=etag, match_condition=MatchConditions.IfNotModified)
