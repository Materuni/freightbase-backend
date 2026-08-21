"""Thosmamis bank bulk-upload TXT format, ported as-is.

Header, hardcoded bank/branch codes `3,3`, TZS integer rounding, and the
unpaid / same-period / bank-method / account-number validation match
`SalaryBulkExportTxtView` in thosmamis_backend. Beneficiary name uses
`User.display_name` (the Thosma-specific `_THREE_NAME_EMAILS` list is not
ported — see rules.md).
"""
from decimal import Decimal, ROUND_HALF_UP
import calendar

from apps.finance.models import PayrollProfile, Salary


class SalaryBulkTxtError(ValueError):
    def __init__(self, message, extra=None):
        super().__init__(message)
        self.extra = extra or {}


def _profile_for(employee_id):
    return PayrollProfile.objects.filter(employee_id=employee_id).first()


def validate_and_load_salaries(salary_ids):
    if not salary_ids:
        raise SalaryBulkTxtError("salary_ids is required and must not be empty.")

    salaries = list(
        Salary.internal.filter(id__in=salary_ids, payment_status="not_paid")
        .select_related("employee")
        .order_by("-employee__date_joined", "-employee__id")
    )
    if not salaries:
        raise SalaryBulkTxtError("No unpaid active salaries found for the selected IDs.")

    found_ids = {str(s.id) for s in salaries}
    missing = [sid for sid in salary_ids if str(sid) not in found_ids]
    if missing:
        raise SalaryBulkTxtError(
            "Some salaries are not eligible for TXT export (inactive or already paid).",
            extra={"invalid_salary_ids": missing},
        )

    missing_accounts = []
    invalid_payment_method = []
    for salary in salaries:
        profile = _profile_for(salary.employee_id)
        account = (profile.account_number if profile else "") or ""
        method = (profile.payment_method if profile else "") or ""
        if not account.strip():
            missing_accounts.append(salary.employee.display_name)
        if method.strip().lower() != "bank":
            invalid_payment_method.append(salary.employee.display_name)

    if missing_accounts:
        raise SalaryBulkTxtError(
            "Some selected employees are missing account numbers.",
            extra={"employees_missing_account_number": missing_accounts},
        )
    if invalid_payment_method:
        raise SalaryBulkTxtError(
            "Some selected employees are not configured with Bank payment method.",
            extra={"employees_with_non_bank_payment_method": invalid_payment_method},
        )

    periods = {(s.month, s.year) for s in salaries}
    if len(periods) > 1:
        raise SalaryBulkTxtError("Please select salaries from the same month and year for one TXT export.")

    return salaries


def build_salary_bulk_txt_content(salaries):
    header = "Sno,Beneficiary Name,Beneficiary Account Number,Amount,Bank Name,Branch name,Description"
    lines = [header]
    for idx, salary in enumerate(salaries, start=1):
        month_name = calendar.month_name[int(salary.month)]
        raw_amount = Decimal(str(salary.total_amount or "0"))
        if str(salary.currency or "").upper() == "TZS":
            salary_amount = str(raw_amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        else:
            salary_amount = str(raw_amount.normalize())
        beneficiary_name = (salary.employee.display_name or "").strip()
        full_name = beneficiary_name.upper().replace(",", " ")
        profile = _profile_for(salary.employee_id)
        account_number = ((profile.account_number if profile else "") or "").strip()
        row = (
            f"{idx},"
            f"{full_name},"
            f"{account_number},"
            f"{salary_amount},"
            f"{3},"
            f"{3},"
            f"Salary for {month_name} {salary.year}"
        )
        lines.append(row)
    return "\n".join(lines)


def filename_for(salaries):
    month = salaries[0].month
    year = salaries[0].year
    return f"salaries_bulk_{year}_{int(month):02d}.txt"
