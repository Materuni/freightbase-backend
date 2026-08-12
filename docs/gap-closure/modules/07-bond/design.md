# Module 7: Bond — Design

## 1. API surface (Phase A)

| Method | Path | Permission | Purpose |
|---|---|---|---|
| POST | `/api/v1/bond/in-bond-files/{id}/generate-due-invoice/` | `IsTenantMember` | Generates the current cycle's invoice if due and not already created. Rejects: no due cycle (400) |
| GET | `/api/v1/bond/bond-invoices/` | `IsTenantMember` | Read-only list/retrieve, `filterset_fields=["inbond_file","payment_status"]` |
| POST | `/api/v1/bond/bond-invoices/{id}/add-payment/` | `IsTenantMember` | Body: `{"amount_paid": "...", "payment_date": "...", "payment_method": "...", "chassis_units": [ids], "notes": "..."}`. Rejects: amount ≤ 0 (400), amount would overpay past the invoice's outstanding balance (400) |

## 2. Business rules & validation

- **Invoice amount is a snapshot, not live-computed** — `amount = number_of_units * inbond_file.agency_fee` at generation time, matching Thosmamis's own `generate_due_cycle_invoice()`. A later change to `agency_fee` never retroactively changes an already-generated invoice.
- **One active invoice per cycle per bond file** — enforced by a real `UniqueConstraint`, not just service-layer care, matching Thosmamis's `uniq_active_bond_invoice_cycle`.
- **`payment_status` is never set directly** — only `BondInvoice.record_payment()` writes it, computed from `Sum(payments.amount_paid)` vs. `amount`: `0` → `not_paid`, `< amount` → `partially_paid`, `>= amount` → `paid`. Rejects a payment that would push cumulative paid past `amount` (deliberate tightening — Thosmamis's model has no such guard because it never had a working create path to guard in the first place; see `rules.md`).
- **Cycle math is date-anchored to `bond_transportation_date`**, not calendar-month boundaries — ported byte-for-byte from Thosmamis's `BondInvoiceService.current_cycle()`/`_add_months_clamped()` (clamped day-of-month arithmetic, e.g. a bond that started on the 31st correctly rolls to the last day of shorter months). This is exactly the kind of date-math bug class worth getting from the reference implementation rather than reinventing.

## 3. Edge cases & error handling

- **A bond file with no `bond_transportation_date`:** `get_due_state()` returns `is_invoice_due=False` — no cycle can be computed without an anchor date, matches Thosmamis.
- **Generating an invoice before the transportation date:** also `is_invoice_due=False` — matches Thosmamis's explicit `if today < bond.bond_transportation_date` guard.
- **A payment split across multiple `BondPaymentHistory` rows:** `payment_status` reflects the running total, not the most recent payment — recomputed from the full `Sum()` every time, not incrementally, avoiding drift if a payment is later corrected/deleted.

## 1b. API surface (Phase B)

| Method | Path | Permission | Purpose |
|---|---|---|---|
| POST | `/api/v1/bond/in-bond-files/{id}/close/` | `IsTenantMember` | Rejects: already closed (400), any active chassis not yet exited (400) |
| POST | `/api/v1/bond/in-bond-files/{id}/create-exbond/` | `IsTenantMember` | Body: `{"chassis_ids": [...], "pad_number", "exbond_tansad_number", "exbond_tansad_date", "released_date"}`. Rejects: closed bond (400), any chassis missing/not-on-bond/already-cleared/already-on-an-exbond (400) |
| POST | `/api/v1/bond/in-bond-files/{id}/remove-chassis/` | `IsTenantMember` | Body: `{"chassis_ids": [...]}`. Rejects: closed bond (400), any chassis already cleared/released/exited/not-on-bond (400) |
| POST | `/api/v1/bond/ex-bond-files/{id}/update-chassis-status/` | `IsTenantMember` | Body: `{"release_chassis_ids": [...], "exit_chassis_ids": [...]}`. Release applied first; a chassis may appear in both lists in one request. Rejects: closed bond (400), invalid release list (400), exit attempted before release without including it in the same request's release list (400) |

## 2b. Business rules & validation (Phase B)

- **`close` requires every *active* chassis to have exited** — a bond with zero chassis, or whose chassis are all soft-deleted, closes freely. Matches Thosmamis's `active_chassis.exists() and active_chassis.filter(exited=False).exists()` guard exactly.
- **`create-exbond` eligibility is `status=active, cleared=False, exbond__isnull=True`** — a chassis can only be on one ex-bond at a time, and only before it's been cleared onto one.
- **`remove-chassis` soft-deletes rather than unlinks** — see `rules.md`'s 2026-08-12 decision; Freightbase's `ChassisUnit.inbond_file` is a required direct FK, not Thosmamis's M2M, so there is no "unlink, chassis record survives elsewhere" option.
- **Bulk release/exit validates the full exit list *before* applying any release**, but a release batch that partially fails after some releases already committed is not rolled back — this matches Thosmamis's own actual behavior (an early `return Response(...)` inside its `transaction.atomic()` block does not raise, so it does not roll back), ported faithfully rather than "fixed" into different behavior.

## 4. Reused patterns

- Concurrency-safe sequential numbering: `select_for_update` + retry-on-`IntegrityError`, for `BondInvoice._next_invoice_number()` — same pattern as every other numbered document in this program.
- Locked get-or-create for idempotent generation: `BondInvoiceService.generate_due_cycle_invoice()`'s `select_for_update().get_or_create()` on the cycle constraint — same shape as `FuelOrder`'s and `SalaryBulkPaymentBatch`'s idempotent-generation guards elsewhere in this program.
