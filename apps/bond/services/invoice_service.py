from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.bond.models import BondInvoice, InBondFile


class BondInvoiceService:
    """Billing-cycle math and invoice generation for bond files. Matches
    Thosmamis's `BondInvoiceService` (`apps/bond/services/invoices.py`)
    byte-for-byte for the date arithmetic -- this class of bug (calendar-
    month-boundary cycles instead of anchor-date-clamped ones) is exactly
    the kind worth taking from a reference implementation rather than
    reinventing."""

    @staticmethod
    def _add_months_clamped(base_date: date, months: int) -> date:
        month_index = (base_date.month - 1) + months
        target_year = base_date.year + (month_index // 12)
        target_month = (month_index % 12) + 1
        target_day = min(base_date.day, monthrange(target_year, target_month)[1])
        return date(target_year, target_month, target_day)

    @classmethod
    def current_cycle(cls, anchor_date: date, today: date | None = None):
        today = today or timezone.localdate()
        this_month_day = min(anchor_date.day, monthrange(today.year, today.month)[1])
        this_month_anchor = date(today.year, today.month, this_month_day)
        cycle_start = this_month_anchor if today >= this_month_anchor else cls._add_months_clamped(this_month_anchor, -1)
        cycle_end = cls._add_months_clamped(cycle_start, 1) - timedelta(days=1)
        return cycle_start, cycle_end

    @classmethod
    def get_due_state(cls, bond: InBondFile, today: date | None = None) -> dict:
        today = today or timezone.localdate()
        if not bond.bond_transportation_date or today < bond.bond_transportation_date:
            return {
                "is_invoice_due": False, "current_cycle_start": None,
                "current_cycle_end": None, "invoice_exists_for_cycle": False,
            }

        uncleared_count = bond.chassis_units.filter(status="active", cleared=False).count()
        cycle_start, cycle_end = cls.current_cycle(bond.bond_transportation_date, today=today)
        exists = BondInvoice.objects.filter(
            inbond_file=bond, cycle_start=cycle_start, cycle_end=cycle_end,
        ).exists()
        return {
            "is_invoice_due": uncleared_count > 0 and not exists,
            "current_cycle_start": cycle_start,
            "current_cycle_end": cycle_end,
            "invoice_exists_for_cycle": exists,
            "uncleared_units": uncleared_count,
        }

    @classmethod
    @transaction.atomic
    def generate_due_cycle_invoice(cls, bond: InBondFile, *, user=None, today: date | None = None):
        today = today or timezone.localdate()
        state = cls.get_due_state(bond, today=today)
        if not state["current_cycle_start"]:
            return None, False

        units = state.get("uncleared_units", 0)
        amount = (Decimal(units) * Decimal(str(bond.agency_fee or "0"))).quantize(Decimal("0.01"))

        invoice, created = BondInvoice.objects.select_for_update().get_or_create(
            inbond_file=bond, cycle_start=state["current_cycle_start"], cycle_end=state["current_cycle_end"],
            defaults={
                "invoice_date": today, "amount": amount, "number_of_units": units,
                "notes": "Auto-generated bond billing-cycle invoice.",
            },
        )
        return invoice, created

    @classmethod
    def generate_due_for_all_bonds(cls, today: date | None = None) -> int:
        today = today or timezone.localdate()
        created_count = 0
        bonds = InBondFile.objects.filter(close_status="pending").exclude(bond_transportation_date__isnull=True)
        for bond in bonds.iterator():
            _, created = cls.generate_due_cycle_invoice(bond, today=today)
            if created:
                created_count += 1
        return created_count
