# Cross-Cutting: Payments & Billing Hardening

**Status:** 🔴 Not started (collection layer) — model layer already exists and is well designed
**Owner:** _unassigned_

## Current state

`apps/billing` already has the right shape: `Plan` (fully admin-editable, never hardcoded), `Entitlement` / `PlanEntitlement` / `TenantEntitlementOverride` (feature gating without a deploy), and `Subscription` (trialing/active/past_due/limited/cancelled, with a `payment_method` field already modeling mobile_money/bank_transfer/card/manual). The register flow creates a trial subscription automatically on tenant signup and self-service plan change works.

What's missing: `ChangePlanView` explicitly does **not** process a payment — it's documented in the code itself as "a trust-based upgrade path... until then." No payment gateway is wired in anywhere (confirmed: no Stripe/PayPal/Flutterwave/Pesapal/M-Pesa/AzamPay/Selcom references in the codebase or requirements).

## Decisions needed before implementation

- [ ] **Primary payment method for launch.** Given the client base (TZ/ZM), mobile money (M-Pesa, Tigo Pesa, Airtel Money via an aggregator like AzamPay/Selcom/Flutterwave) is likely the primary path, with bank transfer as a manual fallback and card as a later addition. Confirm with the business side before building.
- [ ] **Billing cadence.** Monthly only, or annual discount option? `Plan.monthly_price` implies monthly; confirm before modeling annual.
- [ ] **Dunning policy.** What happens when `past_due` isn't resolved — grace period length before moving to `limited`? Does `limited` block login, block writes, or just show a banner?
- [ ] **Invoicing for tenants.** Does the platform need to generate its own invoices/receipts to tenants (separate from each tenant's own `finance` app invoicing to *their* customers)? These are two different invoice concepts — don't conflate them.

## Implementation checklist

**Phase A — Gateway integration**
- [ ] Choose and integrate a payment aggregator per the decision above (webhook-based confirmation, not client-side trust)
- [ ] Add a `Payment` / `PaymentAttempt` model in `apps.billing` recording gateway reference, amount, status, tenant, subscription — this is the platform's own billing ledger, separate from any tenant's `finance` app
- [ ] Webhook endpoint (public schema — payment confirmations arrive before/outside tenant context) to update `Subscription.status`, `last_payment_at`, `last_payment_reference`
- [ ] Update `ChangePlanView` (or split into `RequestPlanChangeView` + payment confirmation flow) so plan changes that increase cost require a successful payment before taking effect; downgrades can likely apply immediately or at period end — decide and document

**Phase B — Lifecycle automation**
- [ ] Scheduled task (Celery beat) to flip `trialing` → `limited` when `trial_ends_at` passes without a payment method on file
- [ ] Scheduled task to flip `active` → `past_due` when a renewal charge fails, and `past_due` → `limited` after the grace period
- [ ] `notify_trial_expiring` management command already exists — confirm it's wired to Celery beat and extend for past_due/limited notifications too

**Phase C — Enforcement**
- [ ] Confirm `limited` status actually restricts something meaningful (read-only mode, or blocked login) — check current behavior, it may currently be purely informational
- [ ] Add an in-app billing page (frontend) showing current status, next charge date, payment method, and a way to update it

## Acceptance criteria
- [ ] A test tenant can complete a real (sandbox-mode) payment and see their subscription move to `active`
- [ ] A failed renewal correctly moves a tenant through `past_due` → `limited` on schedule
- [ ] No plan upgrade takes effect without a corresponding successful payment record
