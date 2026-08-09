# Module 11: Documents

**Status:** 🟡 Present, thinner
**Owner:** _unassigned_
**Thosmamis reference:** `apps/documents/{models/document.py, views/{document_views.py, generic_views.py}, mixins.py, serializer_mixins.py, services/file_validation.py, storage.py}`
**Freightbase location:** `apps/documents/{models/document.py, views.py}`
**Verification:** models + views read directly in both repos

## Current state in Freightbase

`Document` uses a genuinely correct, standard Django `GenericForeignKey` (`content_type` FK to `ContentType` + `object_id` CharField(64), indexed together) — the earlier models-only pass undersold this as just "a GenericForeignKey pattern"; having read the model directly, it's implemented the right way, not a homegrown shortcut. `DocumentViewSet` already has working `download` (streams the file as an attachment) and `create` (upload) actions, with query-param-based filtering by `app_label`/`model_name`/`object_id` to scope documents to a specific record.

**What reading Thosmamis's views revealed beyond fields:** Thosmamis exposes document upload/list through **reusable mixins** (`DocumentUploadMixin`, `DocumentListMixin`) that other modules' views compose directly — e.g. `apps/clearance/views/clearance_document_views.py` gets `ClearanceFileDocumentUploadView`/`ListView` almost for free by subclassing these mixins, giving each module its own scoped URL (`/clearance/files/<id>/documents/`) rather than callers going through a generic top-level endpoint with query params. Freightbase's approach (one `DocumentViewSet`, filtered by query params) is functionally equivalent but a different API shape — worth deciding explicitly rather than discovering the inconsistency module-by-module as other modules add document support (Module 3's `ClearanceFileDocumentUploadView`-equivalent gap should point back here rather than inventing its own pattern).

## Gap list

| Item | Thosmamis has | Freightbase has | Priority |
|---|---|---|---|
| Public/private visibility | `is_public` flag | Not present | P2 |
| `replace` action | Swap a document's file while keeping its record/history | Not present — would need delete + re-upload, losing any history | P2 |
| `remove` action | Soft-remove (DELETE method, dedicated action, likely with permission/audit distinct from a plain destroy) | Standard `ModelViewSet.destroy()` only — confirm whether this is a hard delete (it should not be, per Thosmamis's precedent of soft-deleting elsewhere) | P2 |
| File validation service | `services/file_validation.py` — likely enforces size/type limits server-side | Not confirmed — verify `DocumentUploadSerializer` has equivalent validation | P1 — server-side validation matters more once this is public-facing across multiple tenants |
| Per-module reusable upload/list mixins | `DocumentUploadMixin`/`DocumentListMixin`, composed into e.g. `ClearanceFileDocumentUploadView` | Single generic `DocumentViewSet` with query-param filtering | P2 — API-shape decision, not a capability gap (see above) |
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
- [ ] Decide the reusable-mixin-vs-generic-viewset API shape question above **before** Module 3 (and other modules) build their own document endpoints — pick one pattern and document it here so it isn't decided three different ways by three different module PRs
- [ ] Confirm/add server-side file size and type validation (mirror `file_validation.py`'s checks) in `DocumentUploadSerializer`
- [ ] Confirm `remove` is a soft delete, not `ModelViewSet`'s default hard delete
- [ ] Tests: cross-tenant document isolation (a signed URL or path for tenant A's document must not resolve for tenant B), permission checks per attached-module type, upload validation rejects oversized/disallowed files

## Acceptance criteria
- [ ] Documents are stored on S3-compatible object storage, not local disk, in production
- [ ] Cross-tenant document access is impossible even with a guessed file path/URL
