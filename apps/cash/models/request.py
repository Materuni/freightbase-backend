from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import models, transaction
from django.utils import timezone
from apps.core.models import StatusModel
from apps.sequences.prefixed import register_prefixed, save_with_number
from apps.core.payments import locked_payment, non_negative_charges


class CashRequest(StatusModel):
    """A staff request for operating cash — fuel, tolls, repairs, office
    needs — distinct from client-facing Invoices in the Finance module.
    Single-level approve/reject; multi-step approval chains and bulk payment
    batching are a later-stage feature, not needed for a first working
    version of this workflow."""

    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]
    URGENCY = [("normal", "Normal"), ("urgent", "Urgent")]
    PAYMENT_METHOD = [("cash", "Cash"), ("bank", "Bank Transfer"), ("cheque", "Cheque"), ("mobile", "Mobile Money")]
    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("partially_paid", "Partially Paid"), ("paid", "Paid")]
    APPROVAL_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")]

    request_number = models.CharField(max_length=50, unique=True, editable=False)
    description = models.TextField()
    category = models.ForeignKey("cash.RequestCategory", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests")
    service_provider = models.ForeignKey("cash.ServiceProvider", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests")
    trip = models.ForeignKey("transportation.Trip", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests")
    clearance_file = models.ForeignKey("clearance.ClearanceFile", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests")
    vehicle = models.ForeignKey("fleet.Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests")

    # Classification flags, for reporting/dashboard breakdowns (Module 12) —
    # independent of the trip/clearance_file/vehicle FKs above, since a
    # request can reference one of those and still not be "about" it (e.g. a
    # transportation-linked office supply purchase).
    is_office_request = models.BooleanField(default=False)
    is_file_request = models.BooleanField(default=False)
    is_transportation_request = models.BooleanField(default=False)
    is_iou_request = models.BooleanField(default=False)

    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    amount_requested = models.DecimalField(max_digits=14, decimal_places=2)
    amount_approved = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    urgency = models.CharField(max_length=10, choices=URGENCY, default="normal")
    preferred_payment_method = models.CharField(max_length=10, choices=PAYMENT_METHOD, default="cash")
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="not_paid")
    transaction_charges = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    requested_by = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="cash_requests_made")
    approval_status = models.CharField(max_length=10, choices=APPROVAL_STATUS, default="pending")
    approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests_approved")
    approved_at = models.DateTimeField(null=True, blank=True)
    approval_notes = models.TextField(blank=True)

    # Snapshotted from CashSystemConfiguration at creation time (via amount_requested),
    # never recomputed afterward — so a tenant reconfiguring approval_levels
    # mid-flight doesn't retroactively change how many approvals an
    # already-in-progress request needs. See design.md §5's edge case.
    required_approval_levels = models.PositiveSmallIntegerField(default=1)

    # Set only by process_payment() — the branch that actually paid this
    # request. Null until paid. Auto-assigned from the processor's primary
    # accessible branch (User.get_primary_branch), matching Thosmamis cashiers
    # and finance HOD: no client-supplied branch on pay.
    branch = models.ForeignKey("branches.Branch", null=True, blank=True, on_delete=models.PROTECT, related_name="cash_requests")

    # Set only when paid as part of a bulk batch (Phase B) — lets a single
    # request's payment be identified as belonging to a batch, e.g. for
    # display, without the batch needing its own M2M.
    bulk_payment_batch = models.ForeignKey(
        "cash.BulkPaymentBatch", null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_requests",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.request_number

    def next_required_level(self):
        """Which approval level needs a decision next, or None if this
        request isn't awaiting one (already approved/rejected)."""
        if self.approval_status != "pending":
            return None
        decided = set(self.approvals.values_list("level", flat=True))
        for level in range(1, self.required_approval_levels + 1):
            if level not in decided:
                return level
        return None

    def record_approval_decision(self, *, level, decided_by, status, approved_amount=None, notes=""):
        """The level-aware core of approve/reject: create the RequestApproval
        row for `level`, then advance to the next level or finalize
        approval_status. A rejection at any level halts the chain
        immediately (design.md §3) — it never creates further levels."""
        if level != self.next_required_level():
            raise ValueError(f"Level {level} is not the next required approval level for this request.")

        from .request_approval import RequestApproval
        RequestApproval.objects.create(
            cash_request=self, level=level, approver=decided_by, status=status,
            approved_amount=approved_amount, notes=notes,
        )

        if status == "rejected":
            self.approval_status = "rejected"
        elif level >= self.required_approval_levels:
            self.approval_status = "approved"
            self.amount_approved = approved_amount if approved_amount is not None else self.amount_requested
        else:
            # More levels remain — overall status stays 'pending'; this
            # level's own record lives on RequestApproval, nothing on
            # CashRequest itself needs to change yet.
            return self

        self.approved_by = decided_by
        self.approved_at = timezone.now()
        self.approval_notes = notes
        self.save(update_fields=["approval_status", "approved_by", "approved_at", "amount_approved", "approval_notes", "updated_at"])
        return self

    def approve(self, user, *, amount=None, notes=""):
        """Convenience wrapper: decide at whichever level is next. Correct
        for both single-level tenants (always level 1) and two-level ones
        (called once per level, in order)."""
        level = self.next_required_level()
        if level is None:
            raise ValueError("This request is not pending approval.")
        return self.record_approval_decision(level=level, decided_by=user, status="approved", approved_amount=amount, notes=notes)

    def reject(self, user, *, notes=""):
        """Reject while pending, or after full approval if nothing has been paid yet
        (Thosmamis: reject an approved request before payment)."""
        if self.payment_status in ("paid", "partially_paid"):
            raise ValueError("Cancel the payment before rejecting this request.")
        if self.approval_status == "rejected":
            raise ValueError("This request is already rejected.")

        from .request_approval import RequestApproval

        if self.approval_status == "approved":
            last = self.approvals.filter(status="approved").order_by("-level").first()
            if last:
                last.status = "rejected"
                last.approved_amount = 0
                last.notes = notes or last.notes
                last.approver = user
                last.save(update_fields=["status", "approved_amount", "notes", "approver"])
            else:
                RequestApproval.objects.create(
                    cash_request=self, level=self.required_approval_levels, approver=user,
                    status="rejected", approved_amount=0, notes=notes,
                )
            self.approval_status = "rejected"
            self.amount_approved = 0
            self.approved_by = user
            self.approved_at = timezone.now()
            self.approval_notes = notes
            self.save(update_fields=[
                "approval_status", "amount_approved", "approved_by", "approved_at",
                "approval_notes", "updated_at",
            ])
            return self

        level = self.next_required_level()
        if level is None:
            raise ValueError("This request is not pending approval.")
        return self.record_approval_decision(level=level, decided_by=user, status="rejected", notes=notes)

    @locked_payment
    def process_payment(self, *, processed_by, branch, payment_method=None, amount=None, transaction_charges=None, notes=""):
        """Pay this request from `branch`, debiting real money.

        Fund validation happens *inside* the row lock this method acquires
        on `branch` — not checked once earlier and trusted, and not just
        wrapped in `atomic()` the way Thosmamis's actual payment path does
        it (see architecture.md's 2026-08-09 correction on Module 8's data
        flow map). `InsufficientBalance` propagates to the caller with
        `.available`/`.required` already populated from the locked read, so
        the view can build a structured error without a second query.
        """
        from apps.branches.models import Branch, BranchTransaction

        if self.approval_status != "approved":
            raise ValueError("Cash request is not approved for payment.")
        if self.payment_status == "paid":
            raise ValueError("Cash request has already been fully paid.")

        remaining = Decimal(str(self.amount_approved)) - Decimal(str(self.amount_paid))
        if remaining <= 0:
            raise ValueError("No remaining amount to pay on this request.")

        pay_amount = Decimal(str(amount)) if amount is not None else remaining
        if pay_amount <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        if pay_amount > remaining:
            raise ValueError(f"Payment amount exceeds remaining balance ({remaining}).")

        method = payment_method or self.preferred_payment_method
        charges = non_negative_charges(transaction_charges)
        debits_branch_cash = method in ("cash", "mobile")
        debit_total = pay_amount + charges

        with transaction.atomic():
            if debits_branch_cash:
                locked_branch = Branch.objects.select_for_update().get(pk=branch.pk)
                before = locked_branch.get_balance_by_currency(self.currency)
                locked_branch.update_balance(self.currency, debit_total, operation="subtract")
                after = locked_branch.get_balance_by_currency(self.currency)
                txn_type = "expense"
                txn_amount = debit_total
            else:
                # BANK/CHEQUE settle outside branch petty cash — recorded for
                # the audit trail, but no branch balance is touched, matching
                # Thosmamis's expense-vs-external_payment split exactly.
                locked_branch = branch
                before = after = None
                txn_type = "external_payment"
                txn_amount = pay_amount

            BranchTransaction.objects.create(
                branch=locked_branch,
                transaction_type=txn_type,
                currency=self.currency,
                amount=txn_amount,
                principal_amount=pay_amount,
                fee_amount=charges,
                payment_method=method,
                balance_before=before,
                balance_after=after,
                status="Active",
                current_status="Approved",
                description=f"Cash request payment: {self.request_number}" + (f" — {notes}" if notes else ""),
                source_content_type=ContentType.objects.get_for_model(self),
                source_object_id=str(self.id),
                created_by=processed_by,
                decided_by=processed_by,
            )

            self.amount_paid = Decimal(str(self.amount_paid)) + pay_amount
            self.payment_status = "paid" if self.amount_paid >= Decimal(str(self.amount_approved)) else "partially_paid"
            self.branch = locked_branch
            self.transaction_charges = Decimal(str(self.transaction_charges or 0)) + charges
            self.save(update_fields=["amount_paid", "payment_status", "branch", "transaction_charges", "updated_at"])

        return self

    @locked_payment
    def cancel_payment(self, *, cancelled_by, reason=""):
        """Reverse every not-yet-reversed expense/external_payment
        transaction this request's payment(s) created, crediting the branch
        back for the 'expense' ones (the 'external_payment' ones never
        touched a branch balance, so reversing them is a record only).

        Ported from Thosmamis's real, working `cancel_payment()` — unlike
        the bulk-pay path (see memory.md's 2026-08-09 finding), the
        single-request payment/cancel pair in Thosmamis is correct; this
        follows it, adjusted to this app's field names and the `reversed_by`
        double-reversal guard Module 1 didn't have until this phase.
        """
        from apps.branches.models import Branch, BranchTransaction

        if self.payment_status not in ("paid", "partially_paid"):
            raise ValueError("This request has no payment to cancel.")

        content_type = ContentType.objects.get_for_model(self)
        to_reverse = list(BranchTransaction.objects.filter(
            source_content_type=content_type, source_object_id=str(self.id),
            transaction_type__in=["expense", "external_payment"],
            is_reversal=False, reversed_by__isnull=True,
        ))
        if not to_reverse:
            raise ValueError("No payment transactions found to reverse for this request.")

        reversed_total = Decimal("0.00")
        with transaction.atomic():
            for original in to_reverse:
                # Only a cash/mobile payment came out of the branch balance, so
                # only its reversal puts money back and gets a balance snapshot.
                before = after = None
                if original.transaction_type == "expense":
                    locked_branch = Branch.objects.select_for_update().get(pk=original.branch_id)
                    before = locked_branch.get_balance_by_currency(original.currency)
                    locked_branch.update_balance(original.currency, original.amount, operation="add")
                    after = locked_branch.get_balance_by_currency(original.currency)

                reversal = BranchTransaction.objects.create(
                    branch_id=original.branch_id,
                    transaction_type="reversal",
                    currency=original.currency,
                    amount=original.amount,
                    payment_method=original.payment_method,
                    is_reversal=True, balance_before=before, balance_after=after,
                    status="Active",
                    current_status="Approved",
                    description=f"Reversed payment for {self.request_number}" + (f" — {reason}" if reason else ""),
                    source_content_type=content_type,
                    source_object_id=str(self.id),
                    created_by=cancelled_by,
                    decided_by=cancelled_by,
                )
                original.reversed_by = reversal
                original.save(update_fields=["reversed_by"])
                reversed_total += original.amount

            self.amount_paid = Decimal("0.00")
            self.transaction_charges = Decimal("0.00")
            self.payment_status = "not_paid"
            self.save(update_fields=["amount_paid", "transaction_charges", "payment_status", "updated_at"])

        return reversed_total

    def payment_transactions(self):
        """Disbursement rows created for this request (including reversed ones)."""
        from apps.branches.models import BranchTransaction

        content_type = ContentType.objects.get_for_model(self)
        return BranchTransaction.objects.filter(
            source_content_type=content_type,
            source_object_id=str(self.id),
            transaction_type__in=["expense", "external_payment"],
        ).select_related("branch", "created_by").order_by("created_at")

    @locked_payment
    def cancel_single_payment(self, *, transaction_id, cancelled_by, reason=""):
        """Reverse one disbursement tranche (Thosmamis cancel with transaction_id)."""
        from apps.branches.models import Branch, BranchTransaction

        if self.payment_status not in ("paid", "partially_paid"):
            raise ValueError("This request has no payment to cancel.")

        content_type = ContentType.objects.get_for_model(self)
        try:
            original = BranchTransaction.objects.get(
                pk=transaction_id,
                source_content_type=content_type,
                source_object_id=str(self.id),
                transaction_type__in=["expense", "external_payment"],
                is_reversal=False,
            )
        except BranchTransaction.DoesNotExist:
            raise ValueError("Payment transaction not found for this request.") from None

        if original.reversed_by_id:
            raise ValueError("This payment has already been cancelled.")

        principal = original.principal_amount if original.principal_amount is not None else original.amount
        fee = original.fee_amount if original.fee_amount is not None else Decimal("0.00")

        with transaction.atomic():
            # Only a cash/mobile payment came out of the branch balance, so
            # only its reversal puts money back and gets a balance snapshot.
            before = after = None
            if original.transaction_type == "expense":
                locked_branch = Branch.objects.select_for_update().get(pk=original.branch_id)
                before = locked_branch.get_balance_by_currency(original.currency)
                locked_branch.update_balance(original.currency, original.amount, operation="add")
                after = locked_branch.get_balance_by_currency(original.currency)

            reversal = BranchTransaction.objects.create(
                branch_id=original.branch_id,
                transaction_type="reversal",
                currency=original.currency,
                amount=original.amount,
                payment_method=original.payment_method,
                is_reversal=True, balance_before=before, balance_after=after,
                status="Active",
                current_status="Approved",
                description=f"Reversed payment for {self.request_number}" + (f" — {reason}" if reason else ""),
                source_content_type=content_type,
                source_object_id=str(self.id),
                created_by=cancelled_by,
                decided_by=cancelled_by,
            )
            original.reversed_by = reversal
            original.save(update_fields=["reversed_by"])

            paid = max(Decimal(str(self.amount_paid)) - Decimal(str(principal)), Decimal("0.00"))
            charges = max(Decimal(str(self.transaction_charges or 0)) - Decimal(str(fee)), Decimal("0.00"))
            approved = Decimal(str(self.amount_approved or 0))
            if paid <= 0:
                status = "not_paid"
            elif paid < approved:
                status = "partially_paid"
            else:
                status = "paid"
            self.amount_paid = paid
            self.transaction_charges = charges
            self.payment_status = status
            self.save(update_fields=["amount_paid", "transaction_charges", "payment_status", "updated_at"])

        return original

    def withdraw_request(self, *, withdrawn_by, reason=""):
        """Allow the creator to cancel a request that has not been approved
        or paid yet. Marks the record suspended so it stays visible in
        history but drops out of pending approval queues."""
        if withdrawn_by.id != self.requested_by_id:
            raise PermissionError("Only the request creator can cancel this request.")
        if self.approval_status != "pending":
            raise ValueError("Only pending requests can be canceled.")
        if self.payment_status != "not_paid" or Decimal(str(self.amount_paid)) > 0:
            raise ValueError("Cannot cancel a request that has payments.")
        self.approval_notes = reason or "Canceled by requester."
        self.suspend(changed_by=withdrawn_by, extra_fields=["approval_notes"])
        return self

    def save(self, *args, **kwargs):
        if self._state.adding:
            from .system_config import CashSystemConfiguration
            config = CashSystemConfiguration.get_or_create_default()
            self.required_approval_levels = config.required_levels_for(self.amount_requested)
        if not self.request_number:
            return save_with_number(
                self, "request_number", key="cash_request", code="CR",
                save=lambda: super(CashRequest, self).save(*args, **kwargs),
            )
        return super().save(*args, **kwargs)


register_prefixed(CashRequest, "request_number", key="cash_request", code="CR", label="Cash requests")
