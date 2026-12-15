# Knowledge Manager editing

Follow the [account setup and staging guide](account-integration.md).
All reads and writes require a delegated PosterIQ access token and a current
Guidance Manager, Administrator or Super Administrator role. The legacy anonymous
write switch and knowledge-only sign-in are retired. The API checks the stored
role even when a caller opens a direct link or bypasses navigation.

## Storage and preservation

The manager reads/writes the **existing private knowledge container**. Documents
keep their existing shape:

```json
{
  "source_document": {"title": "Your source", "organization": "Your organization"},
  "guidance_records": [
    {
      "reference_id": "TEAM-READ-001",
      "category": "readability",
      "guidance": {"title": "Readable text", "text": "Use short sentences."},
      "source_section": "Design",
      "source_page": null,
      "applies_to": ["body_text"],
      "keywords": ["readability"]
    }
  ]
}
```

Source metadata, unknown document/record/guidance properties, and unrelated records
are preserved. Source choices are keyed by blob filename, even if titles repeat.
Deleting the final record leaves its source document intact and selectable.
For internally developed guidance choose **PosterIQ internally developed guidance**:
no publication, source section, page, URL or DOI is required. The manager creates
`posteriq-internal.json` conditionally on first use with explicitly internal
provenance. It never invents an external citation or accepts arbitrary new source
filenames. Adding external source documents remains an administrator task: upload
a valid JSON source document, optionally with an empty `guidance_records` list.
If that reserved internal filename already exists, its metadata is preserved.

Knowledge Manager reads Blob Storage when a connection is configured; without it,
it retains local read-only fallback. Writes always use Blob Storage. Poster review
and builder retrieval still use their existing local/blob loading behavior. Do
not ship a local knowledge directory in production if edits should immediately
be used by those existing retrieval paths.

## API contract

All requests require `Authorization: Bearer <access token>`.

- `GET /api/knowledge` returns curated records, source documents and document versions.

- `POST /api/knowledge`: JSON object with `reference_id`, `category`, `title`,
  `text`, `knowledge_file`, optional `source_section`, `source_page`, `applies_to`,
  and `keywords`. An empty/omitted filename selects internal guidance. Returns
  201 and a confirmation; existing reference IDs are never overwritten.
- `PUT /api/knowledge/{reference_id}`: same fields, plus `If-Match` containing
  the exact `etag` returned for that record by GET. IDs and source documents
  cannot be changed by an edit. Optional fields omitted on a PUT are cleared.
- `DELETE /api/knowledge/{reference_id}?knowledge_file=<filename>`: requires the
  record's `If-Match` version and exact source filename. Returns 200 confirmation.

Categories: `scientific_content`, `statistics`, `visual_design`, `readability`,
`accessibility`, `required_elements`. IDs use letters/numbers/dots/underscores/
hyphens, are globally unique case-insensitively, and are at most 100 characters.
Titles/text are required nonblank strings (max 300/20,000 characters). Source
section is optional text (max 500); pages are positive integers or null. Tags are
arrays of nonblank strings (max 100 entries, 200 characters each). Unknown input
fields and invalid types are rejected. JSON request size is limited to 64 KB.

Error statuses: 400 validation, 401 sign-in required/invalid token, 403 missing
editor role or delegated scope, 404 missing record, 409 duplicate ID/write busy,
412 stale version/storage conflict, 413 request too large, 428 missing version,
503 missing configuration or unavailable service/storage. The frontend keeps
unsaved form contents on failure and displays the server's message. Sign in before
saving/deleting; successful writes reload the list and show a confirmation.

### Concurrency and recovery

GET returns a document ETag with each record. PUT/DELETE require that exact ETag,
and the upload uses Azure's conditional `IfNotModified` match. Changes anywhere
in the source document invalidate previously loaded versions. Reload before
retrying a stale edit; copy any unsaved wording first. The UI intentionally does
not silently merge or overwrite another editor's work.

A container-wide lease on `.knowledge-manager.lock` serializes write transactions
and global duplicate-ID checks across documents. The lease is released on handled
success or failure. It is deliberately infinite: if a worker is forcibly killed,
writes fail closed with 409 until an administrator breaks the lease. In Azure
Storage Explorer/Portal, locate that lock blob and **Break lease** after verifying
no Knowledge Manager write is running. Never break a lease during active edits.
Direct storage maintenance must also be done with editing paused: external tools
do not participate in this application lease. Enable Azure Blob versioning/soft
delete and take a backup before deployment for administrative recovery.
