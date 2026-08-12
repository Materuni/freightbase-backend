# Module 7: Bond — Architecture

## 1. System context

`apps.bond` is an existing `TENANT_APPS` entry with `BondAccount`/`InBondFile`/`ChassisUnit`/`ExBondFile`/`BondExtension` already live and working at the workflow level. This phase extends `InBondFile`/`ChassisUnit` in place and adds `BondInvoice`/`BondPaymentHistory` alongside them — no new app needed. No cross-schema concerns; everything here is tenant-scoped.

## 2. Data model (Phase A)

### `InBondFile` (extended)
| Field | Type | Notes |
|---|---|---|
| `agency_fee` | Decimal, default 0 | new — per-unit recurring fee, drives `BondInvoice.amount` |

### `ChassisUnit` (extended)
| Field | Type | Notes |
|---|---|---|
| `cleared` | Boolean, default False | new — "assigned to an ex-bond," distinct from `released`/`exited`. Gates whether a unit still counts toward a new billing cycle's due units. Set by Phase B's `create-exbond`, not this phase |

### `BondInvoice` (new)
| Field | Type | Notes |
|---|---|---|
| `inbond_file` | FK → `bond.InBondFile`, `CASCADE` | |
| `invoice_number` | CharField, unique, server-generated | concurrency-safe (`select_for_update` + retry, matching every other numbered document in this program) |
| `invoice_date` | Date | |
| `cycle_start` / `cycle_end` | Date | one billing cycle |
| `amount` | Decimal | `number_of_units * inbond_file.agency_fee` at generation time |
| `number_of_units` | Integer | uncleared chassis count at generation time |
| `payment_status` | choice: not_paid/partially_paid/paid, default not_paid | recomputed by `record_payment()`, never set directly |
| `notes` | Text | |

Constraint: one active invoice per `(inbond_file, cycle_start, cycle_end)` — matches Thosmamis's `uniq_active_bond_invoice_cycle`.

### `BondPaymentHistory` (new)
| Field | Type | Notes |
|---|---|---|
| `invoice` | FK → `bond.BondInvoice`, `CASCADE` | |
| `payment_date` | Date, nullable | |
| `amount_paid` | Decimal | |
| `payment_method` | choice: cash/bank_transfer/cheque/other | |
| `chassis_units` | M2M → `bond.ChassisUnit` | audit/record-keeping — which chassis this payment covers |
| `notes` | Text | |
| `created_by` | FK → `accounts.User`, nullable | |

## 3. Data-flow maps (RULES.md §4 template)

### InBondFileViewSet.generate_due_invoice
- **Source:** `POST /api/v1/bond/in-bond-files/{id}/generate-due-invoice/`
- **Used by:** nothing downstream yet; Phase C's `due-invoices` dashboard will surface bonds where this is callable
- **Altered by:** `BondInvoiceService.generate_due_cycle_invoice()` — `select_for_update`-locked `get_or_create` on the `(inbond_file, cycle_start, cycle_end, active)` constraint, so concurrent calls can't double-create
- **Final destination:** `bond_bondinvoice` table, tenant schema
- **Tenant isolation check:** tenant-scoped by schema; confirmed by test

### BondInvoiceViewSet.add_payment
- **Source:** `POST /api/v1/bond/bond-invoices/{id}/add-payment/`
- **Used by:** nothing downstream yet
- **Altered by:** `BondInvoice.record_payment()` — locks the invoice row, creates a `BondPaymentHistory`, recomputes `payment_status` from cumulative payments vs. `amount`
- **Final destination:** `bond_bondinvoice`, `bond_bondpaymenthistory` tables, tenant schema
- **Tenant isolation check:** tenant-scoped by schema; confirmed by test

## 2b. Data model (Phase B)

### `ChassisUnit` (extended again)
| Field | Type | Notes |
|---|---|---|
| `exbond` | FK → `bond.ExBondFile`, nullable, `SET_NULL` | new — set by `create-exbond`; Thosmamis's `ChassisNumber.exbond` has a direct equivalent here |

## 3b. Data-flow maps (Phase B)

### InBondFileViewSet.close / create_exbond / remove_chassis
- **Source:** `POST /api/v1/bond/in-bond-files/{id}/{close|create-exbond|remove-chassis}/`
- **Used by:** nothing downstream yet
- **Altered by:** the view methods directly (matches this program's simpler-guard convention over a dedicated service layer for straightforward state-transition actions, same shape as `ChassisUnitViewSet.release`/`exit`)
- **Final destination:** `bond_inbondfile`, `bond_chassisunit`, `bond_exbondfile` tables, tenant schema
- **Tenant isolation check:** tenant-scoped by schema; confirmed by test

### ExBondFileViewSet.update_chassis_status
- **Source:** `POST /api/v1/bond/ex-bond-files/{id}/update-chassis-status/`
- **Used by:** nothing downstream yet
- **Altered by:** `ChassisUnit.mark_released()`/`mark_exited()`, called from the view after guard checks — same choke-point pattern as `ChassisUnitViewSet`'s existing single-chassis actions, just bulk and scoped to one ex-bond
- **Final destination:** `bond_chassisunit` table, tenant schema
- **Tenant isolation check:** tenant-scoped by schema; confirmed by test

## 4. Coupling points for later phases — documented, not built

**Phase C (automation/dashboards):** `due-extensions`/`due-invoices` reuse `BondInvoiceService.get_due_state()` (already built in Phase A) plus an equivalent `BondExtensionService.get_due_state()` (not yet ported). `generate-letter` needs Module 9 (Letters) to have real depth first — do not build a stub letter-generation path just to unblock this action.
