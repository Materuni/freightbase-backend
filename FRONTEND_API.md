# Freightbase API — frontend contract

Swagger UI and the raw OpenAPI schema are the **live contract**. There is no
maintained Postman collection. If a field, status code, or path in Swagger
disagrees with this file, Swagger wins.

## URLs

| Env | Swagger UI | OpenAPI schema |
|---|---|---|
| Production | https://api.shehena.co.tz/api/docs/ | https://api.shehena.co.tz/api/schema/ |
| Local | http://localhost:8010/api/docs/ | http://localhost:8010/api/schema/ |
| Tenant try-it-out | `https://<tenant>.api.shehena.co.tz/api/docs/` | same host `/api/schema/` |

The landing page at `https://api.shehena.co.tz/` links to `/api/docs/`.

The pre-cutover hosts (`api.shehena.kezmak.co.tz` and `*.api.shehena.kezmak.co.tz`)
still answer the same app during the domain transition. New work should use
`shehena.co.tz`.

## Two hosts

Tenant isolation is **subdomain-based**, not JWT-claim-based.

- **Apex** (`api.shehena.co.tz` / `localhost:8010`): register, resolve, OTP,
  onboarding complete, invite preview/accept, subdomain checks, workspace-host,
  workspace-status, public plans.
- **Tenant** (`<tenant>.api.shehena.co.tz` / `<tenant>.localhost:8010`): login,
  handoff, refresh, me, team, and every operations module (trips, clearance,
  finance, cash, fleet, …). `GET /api/v1/plans/` is also readable here.

In Swagger, use **Authorize** (`Bearer <access>`) and the **Servers** dropdown
to switch between apex and a tenant host before Try it out. Trying a tenant
route against the apex host 404s.

## Signup

1. `POST /api/v1/auth/register/` on the **apex** — `{admin_full_name, admin_email, admin_password}`.
   Returns `onboarding_token` (not a workspace access token).
2. Send `Authorization: Bearer <onboarding_token>` on:
   - `POST /api/v1/auth/otp/request/` `{phone}` — throttled **3/min**
   - `POST /api/v1/auth/otp/verify/` `{phone, code}` — throttled **10/min**
3. `POST /api/v1/auth/onboarding/complete/` — returns `handoff_code` + `subdomain`.
4. `POST /api/v1/auth/handoff/` on the **tenant** host `{code}` — returns
   `access` / `refresh` plus `role` and `archetype`.

Poll `GET /api/v1/auth/workspace-status/` while the tenant schema is
provisioning (`schema_status`).

## Existing login

- Apex: `POST /api/v1/auth/resolve/` `{email, password}` → list of workspaces
  each with a one-time `code`.
- Tenant: `POST /api/v1/auth/handoff/` `{code}`, or direct
  `POST /api/v1/auth/login/` `{email, password}` on that workspace host.

Refresh: `POST /api/v1/auth/refresh/` `{refresh}` on the tenant host.
Access tokens last 30 minutes; refresh tokens 7 days (rotated).

## Pagination

List endpoints use page-number pagination, not cursors:

- `?page=` (1-based)
- `?page_size=` (default 20, max 100)

## Auth header

```
Authorization: Bearer <access>
```

Onboarding endpoints use the onboarding JWT from register, not the tenant
access token.

## Document numbers

Clearance files and trips are numbered within the year and shown as
number/year, with the client on the line beneath (not inside the number):

- Clearance file: `file_ref` `"406/2026"`, or `"007/2026"` below 100 (`file_number` 7, `file_year` 2026).
- Trip: `reference` `"001/2026"` (`trip_number` 1, `trip_year` 2026).

Show `file_ref` / `reference`; never build the string on the client. Both lists
find a row by it (`?search=406/2026`) and filter by year (`?file_year=`,
`?trip_year=`). Cash requests, invoices, fuel orders, bond files, bond invoices
and letters keep their `CR-2026-0001` style.

`GET /api/v1/number-sequences/?year=` lists the next number per document type
(`key`, `label`, `year`, `next_number`, `next_formatted`).
`PATCH /api/v1/number-sequences/<key>/` `{next_number, year?}` sets it, for a
company carrying on from its own numbering (Owner/Admin/HOD; refused with 400
on `next_number` if that number is already in use). Keys: `clearance_file`,
`trip`, `cash_request`, `invoice`, `fuel_order`, `bond_file`, `bond_invoice`,
`letter`.

## Invoices as a billing list

Each invoice says what it bills: `clearance_file_ref` (`"406/2026"`) or
`trip_reference` (`"001/2026"`), with `client_name` — lead the row with that
number and the client beneath, like the clearance and trips lists.

- `?search=` finds by invoice number, client name, file number or trip number.
- `?outstanding=true` — sent and not fully paid. `?overdue=true` — those past
  their due date. `is_overdue` is on each row. Also `?currency=`,
  `?clearance_file=`, `?invoice_date_after=`, `?invoice_date_before=`.
- `GET /api/v1/invoices/receivables/` → `by_currency`: one row per currency
  (`currency`, `outstanding`, `invoices`, `overdue`, `overdue_invoices`),
  counting the same invoices as the two filters. Amounts in different
  currencies are never added; the older `total_outstanding` / `aging` keys do
  add them and are kept only for the dashboard.

Bond invoices carry `client_name`. `POST /bond-invoices/<id>/add-payment/`
takes `amount_paid`, `payment_date`, `payment_method`, `notes`.

## Clearance Billing and Transport Billing

`GET /api/v1/clearance-billing/` and `GET /api/v1/transport-billing/` — the
same shape for both.

- `?tab=` `to_invoice` (default) | `draft` | `owed` | `overdue` | `paid` | `invoices`
- `?year=` the file's / trip's own year (default this year; `all`), `?client=`,
  `?currency=`, `?search=` (number, client, invoice number), `?from=` / `?to=`
  (invoice date), `?page=`, `?page_size=`.

Response: `tab`, `counts` (rows per tab, for the tab badges), `summary` (one row
per currency: `to_invoice`, `owed`, `overdue`, `ageing` with `no_due_date`,
`current`, `d1_30`, `d31_60`, `d60_plus`), `count`, `next`, `previous`,
`results`.

- `to_invoice` rows: `kind` `file`|`trip`, `id`, `ref`, `client`, `client_name`,
  `currency`, `agreed`, `invoiced`, `not_invoiced`.
- every other tab: `kind` `invoice`, `id`, `invoice_number`, `source_id`, `ref`,
  `client`, `client_name`, `currency`, `invoice_date`, `due_date`,
  `total_amount`, `paid_amount`, `outstanding_amount`, `state`
  (`draft`|`unpaid`|`part_paid`|`overdue`|`paid`), `days_overdue`.

`POST /api/v1/clearance-billing/make-draft/` `{clearance_file}` and
`POST /api/v1/transport-billing/make-draft/` `{trip}` create a draft invoice
for what is not yet invoiced (Finance, Owner, Admin or HOD; 400 with `detail`
when nothing is left). Send it with the existing `POST /invoices/<id>/send/`.

## Client receipts (money received, split across invoices)

One receipt is one payment from one client in one currency. Each split pays
one invoice; what is not split stays as the client's credit.

- `GET /api/v1/client-receipts/` — `?source=clearance|transport` (money on that
  kind of invoice, or not yet on any), `?client=`, `?currency=`,
  `?status=active|cancelled|all`, `?credit=true` (credit left), `?from=`,
  `?to=`, `?search=`. Rows: `receipt_number`, `client`, `client_name`,
  `currency`, `amount`, `unallocated`, `receipt_date`, `payment_method`,
  `reference`, `notes`, `recorded_by`, `recorded_at`, `cancelled`,
  `cancel_reason`, `allocations` (`invoice`, `invoice_number`, `amount`,
  `source`, `source_id`, `ref`).
- `GET /api/v1/client-receipts/open-invoices/?client=&currency=[&source=]` →
  `credit` and the client's `invoices` still owing, oldest first.
- `POST /api/v1/client-receipts/` — `client`, `currency`, `amount`,
  `receipt_date`, `payment_method` (`cash|bank|mobile|cheque`), `reference`,
  `notes`, `allocations: [{invoice, amount}]`. Send an `Idempotency-Key`
  header (a fresh UUID per form open): a repeat returns the first receipt with
  200 instead of 201.
- `POST /api/v1/client-receipts/apply-credit/` — `client`, `currency`,
  `allocations`. Uses the oldest receipt first. Returns the `credit` left.
- `POST /api/v1/client-receipts/<id>/cancel/` — `reason` (required).

Writes are Finance only and answer 400 with a `detail` sentence to show as is.
A split is a normal payment on its invoice (`receipt`, `receipt_number` on
`/payments/`); it cannot be edited or deleted there — cancel the receipt.

## Branch pages

- A branch carries `manager_name`, `parent_branch_name`, `sub_branches_count`
  (active only) and `authorized_users_count`.
- A branch transaction carries `branch_name`, `destination_branch_name`,
  `created_by_name` and `decided_by_name` beside the ids.
- `GET /api/v1/branches/daily-balances/` — `?branch=`, `?search=`, `?date_from=`
  (default 30 days ago), `?date_to=`, `?page=`, `?page_size=`. One row per branch
  and day with approved transactions, newest first: `branch`, `branch_name`,
  `branch_code`, `date`, `closing_tzs`, `closing_usd`, `closing_zmw` (null if
  that currency has never moved), `money_in` and `money_out` (`{currency:
  amount}`). `branches` lists the branches in scope with how many `days` each
  has, for tabs. Staff see only branches they are authorized on.

## Branch transactions: payment method and what was paid

- Every branch transaction has `payment_method`: `cash`, `bank`, `mobile` or
  `cheque`. Cash and mobile money move the branch balance (`expense`); bank and
  cheque settle outside it (`external_payment`). A reversal carries its
  original's method; a transfer-in carries the transfer's.
- `POST /branches/<id>/deposits/` and `/transfers/` take an optional
  `payment_method` (default `cash`).
- `GET /branch-transactions/<id>/` (not the list) adds `principal_amount`,
  `fee_amount` and `source`: what the transaction paid for. A cash request
  comes as `{kind: "cashrequest", label, id, title (request number),
  description, category, currency, amount_requested, amount_approved,
  amount_paid, payment_status, requested_by, approved_by, approved_at}`; any
  other source as `{kind, label, id, title}`; `null` for a deposit or transfer.

## Branch transactions: what each row did to the balance

- Every row (list and detail) has `balance_effect`: `in`, `out` or `none`.
  `none` for pending and rejected rows, bank/cheque payments
  (`external_payment`), and the reversal of a bank/cheque payment — none of
  those touched the branch balance. Sum `amount` by effect to get money in and
  out; do not classify by `transaction_type` (a `reversal` is only money in
  when it undid a cash/mobile payment).
- Over a branch's whole history, `opening + in − out = balance`. The opening is
  what a branch held before its first recorded transaction (seeded or set
  outside the app); it has no transaction, so derive it as `balance − net`.
- Every row that moved a balance now has `balance_before` / `balance_after`
  (reversals, bulk-payment charges and fuel-provider payments used to be
  written without them; migration `0008` backfills the old ones).
