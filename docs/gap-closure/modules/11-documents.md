# Module 11: Documents

**Status:** 🟡 Present, thinner
**Owner:** _unassigned_
**Thosmamis reference:** `apps/documents/models/document.py`, `mixins.py`, `serializer_mixins.py`, `storage.py`
**Freightbase location:** `apps/documents/models/document.py`

## Current state in Freightbase

`Document` exists and is structurally close to Thosmamis: generic attachment via `object_id` (a GenericForeignKey pattern — note Freightbase correctly uses `CharField(64)` for `object_id` instead of Thosmamis's `PositiveIntegerField`, since Freightbase's models use UUID primary keys, not integers — this is a correct adaptation, not a gap), file, original_filename, file_size, mime_type, document_type, description.

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Public/private visibility | `is_public` flag | Not present | P2 |
| Module-specific permission rules | `mixins.py` / `serializer_mixins.py` implement per-module document permission logic (who can view/upload documents on a clearance file vs. a trip vs. a bond file, etc.) | Not confirmed at this depth — verify | P1 |
| Storage abstraction | `storage.py` — likely wraps S3/DigitalOcean Spaces vs. local storage cleanly | Uses `document_upload_path` function — confirm S3-compatible storage is wired for production (check `STORAGES` in settings, currently `FileSystemStorage` per `freightbase/settings/base.py` — **this needs to change before production**, media on local disk doesn't survive container redeploys or scale past one instance) | P0 |
| Creation-time document capture | Thosmamis's `ClearanceFileCreationDocument` (see Module 3) is a specialized case of this | See Module 3 | — |

## Tenant-configuration decisions
- [ ] None specific to this module — storage backend and permission rules are platform-level decisions, not per-tenant configuration (though S3 bucket paths should obviously be tenant-namespaced for isolation, same as the DB schema is).

## Implementation checklist

- [ ] **Wire S3-compatible storage (DigitalOcean Spaces, matching Thosmamis's existing setup) for `media` storage in `freightbase/settings/production.py`** — this is currently `FileSystemStorage` per base settings and will not survive a redeploy or scale past one web instance. Flag this as urgent regardless of module-parity priority.
- [ ] Confirm tenant-namespaced storage paths (e.g. `<tenant-schema>/documents/...`) so one tenant's files are never addressable via another's guessed URL
- [ ] Add `is_public` flag if there's a real use case (e.g. documents shared with a client portal) — confirm with business before building
- [ ] Verify and, if missing, port module-specific document permission logic (who can upload/view documents attached to a clearance file vs. trip vs. bond file)
- [ ] Tests: cross-tenant document isolation (a signed URL or path for tenant A's document must not resolve for tenant B), permission checks per attached-module type

## Acceptance criteria
- [ ] Documents are stored on S3-compatible object storage, not local disk, in production
- [ ] Cross-tenant document access is impossible even with a guessed file path/URL
