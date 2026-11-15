"""Safe money movement for any record that pays out of (or back into) a branch.

`@locked_payment` wraps a model method such as `process_payment` or
`cancel_payment`:

* One all-or-nothing step. The record's own row is locked and re-read before
  the method runs, so its "approved / not yet paid / amount left" checks see
  the latest state. Two clicks, two tabs or a retried request queue on the lock:
  the second finds the first already done and is refused, instead of paying
  again from a stale copy (Thosmamis CashRequest._process_payment_locked).
* Idempotency: pass `idempotency_key=` (one per payment attempt -- the client
  makes it when the pay dialog opens). The first branch transaction the
  method records carries the key; the same key again returns the record as it
  stands, with `_idempotent_replay = True`, and records nothing. A unique
  constraint on BranchTransaction.idempotency_key is the backstop.
"""
import functools
from contextvars import ContextVar

from django.db import transaction

_payment_key: ContextVar = ContextVar("payment_idempotency_key", default=None)


def clean_key(value):
    return (str(value).strip()[:64] or None) if value else None


def take_payment_key():
    """Hand the current attempt's key to the first branch transaction saved
    (BranchTransaction.save), once."""
    key = _payment_key.get()
    if key:
        _payment_key.set(None)
    return key


def locked_payment(method):
    @functools.wraps(method)
    def wrapper(self, *args, idempotency_key=None, **kwargs):
        from apps.branches.models import BranchTransaction

        key = clean_key(idempotency_key)
        with transaction.atomic():
            type(self)._base_manager.select_for_update().filter(pk=self.pk).exists()
            used = getattr(self, "payment_key_used", None)
            if key and used is not None:
                # The record keeps keys itself (e.g. fuel ledger entries, which
                # exist even when no branch is involved).
                if used(key):
                    self.refresh_from_db()
                    self._idempotent_replay = True
                    return self
            elif key:
                earlier = BranchTransaction.objects.filter(idempotency_key=key).first()
                if earlier is not None:
                    owns = getattr(self, "owns_payment_transaction", None)
                    mine = owns(earlier) if owns else earlier.source_object_id == str(self.pk)
                    if not mine:
                        raise ValueError("This payment key belongs to another record.")
                    self.refresh_from_db()
                    self._idempotent_replay = True
                    return self
            self.refresh_from_db()
            self._idempotent_replay = False
            token = _payment_key.set(key)
            try:
                return method(self, *args, **kwargs)
            finally:
                _payment_key.reset(token)
    return wrapper


def non_negative_charges(value, label="Transaction charges"):
    from decimal import Decimal, InvalidOperation
    if value in (None, ""):
        return Decimal("0.00")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label} must be a number.")
    if amount < 0:
        raise ValueError(f"{label} cannot be negative.")
    return amount


def reverse_branch_payments(instance, *, cancelled_by, reason, label):
    """Undo every not-yet-reversed payment `instance` recorded on a branch.

    Each original row gets a `reversal` row and is linked to it (reversed_by),
    so it can never be reversed twice. Only cash/mobile payments (`expense`)
    came out of the till, so only those put money back -- under a row lock, with
    a balance snapshot. Bank/cheque (`external_payment`) reversals are recorded
    for the audit trail and move nothing. Call inside @locked_payment."""
    from django.contrib.contenttypes.models import ContentType
    from apps.branches.models import Branch, BranchTransaction

    reason = (reason or "").strip()
    if not reason:
        raise ValueError("Give the reason for cancelling the payment.")
    ct = ContentType.objects.get_for_model(instance)
    originals = list(
        BranchTransaction.objects.select_for_update().filter(
            source_content_type=ct, source_object_id=str(instance.pk), status="Active",
            is_reversal=False, reversed_by__isnull=True,
        ).order_by("created_at")
    )
    for original in originals:
        before = after = None
        if original.transaction_type == "expense":
            branch = Branch.objects.select_for_update().get(pk=original.branch_id)
            before = branch.get_balance_by_currency(original.currency)
            branch.update_balance(original.currency, original.amount, operation="add")
            after = branch.get_balance_by_currency(original.currency)
        reversal = BranchTransaction.objects.create(
            branch_id=original.branch_id, transaction_type="reversal", currency=original.currency,
            amount=original.amount, payment_method=original.payment_method, is_reversal=True,
            balance_before=before, balance_after=after, status="Active", current_status="Approved",
            description=f"Reversed {label}: {reason}",
            source_content_type=ct, source_object_id=str(instance.pk),
            created_by=cancelled_by, decided_by=cancelled_by,
        )
        original.reversed_by = reversal
        original.save(update_fields=["reversed_by", "updated_at"])
    return originals
