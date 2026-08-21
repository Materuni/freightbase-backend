"""Projected end-of-month payroll preview and generate.

Uses `Salary.calculate_deductions()` as the single deduction engine — do not
reintroduce Thosmamis's parallel EOM loan filter. See rules.md.
"""
from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from django.template.loader import render_to_string
from django.utils import timezone

from apps.accounts.models import Membership, User
from apps.departments.models.assignment import home_department_for
from apps.finance.models import PayrollProfile, Salary


DEFAULT_APPROVAL_NOTES = "Approved from physically signed EOM projection"


def parse_month_year(data):
    today = date.today()
    try:
        month = int(data.get("month") or today.month)
        year = int(data.get("year") or today.year)
    except (TypeError, ValueError):
        raise ValueError("month and year must be integers.")
    if month < 1 or month > 12:
        raise ValueError("month must be between 1 and 12.")
    if year < 2000 or year > 2100:
        raise ValueError("year is out of range.")
    return month, year


def parse_employee_ids(raw):
    """Accept a list, a single value, or comma-separated UUID strings."""
    if raw in (None, "", []):
        return []
    if not isinstance(raw, (list, tuple)):
        raw = [raw]
    ids = []
    for item in raw:
        for part in str(item).split(","):
            part = part.strip()
            if part:
                ids.append(part)
    return ids


def _serialize_money(value):
    return str(Decimal(str(value or "0")).quantize(Decimal("0.01")))


def _loan_deductions_payload(salary):
    lines = []
    for line in salary.loan_deduction_lines():
        lines.append({
            "loan_id": str(line["loan"].id),
            "loan_amount": _serialize_money(line["loan"].amount),
            "monthly_payment": _serialize_money(line["monthly_payment"]),
            "remaining_balance": _serialize_money(line["remaining_balance"]),
            "deduction_amount": _serialize_money(line["deduction_amount"]),
            "currency": line["loan"].currency,
        })
    return lines


def _eligible_profiles(employee_ids=None):
    qs = PayrollProfile.objects.select_related("employee").filter(base_salary__gt=0)
    if employee_ids:
        qs = qs.filter(employee_id__in=employee_ids)
    return list(qs)


def build_projected_eom(month, year, employee_ids=None):
    existing_ids = set(
        Salary.internal.filter(month=month, year=year).values_list("employee_id", flat=True)
    )
    rows = []
    totals_by_currency = {}

    for profile in _eligible_profiles(employee_ids):
        if profile.employee_id in existing_ids:
            continue
        estimate = Salary(employee=profile.employee, month=month, year=year)
        deductions = estimate.calculate_deductions()
        bonuses = Decimal("0.00")
        net = max(profile.base_salary - deductions + bonuses, Decimal("0.00"))
        department = home_department_for(profile.employee)
        currency = profile.currency
        bucket = totals_by_currency.setdefault(currency, {
            "total_employees": 0,
            "total_base_salary": Decimal("0.00"),
            "total_deductions": Decimal("0.00"),
            "total_bonuses": Decimal("0.00"),
            "total_net_salary": Decimal("0.00"),
        })
        bucket["total_employees"] += 1
        bucket["total_base_salary"] += profile.base_salary
        bucket["total_deductions"] += deductions
        bucket["total_bonuses"] += bonuses
        bucket["total_net_salary"] += net

        rows.append({
            "employee": {
                "id": str(profile.employee_id),
                "full_name": profile.employee.display_name,
                "email": profile.employee.email,
                "department": department.name if department else None,
                "payment_method": profile.payment_method,
                "account_number": (profile.account_number or "").strip() or None,
            },
            "base_salary": _serialize_money(profile.base_salary),
            "deductions": _serialize_money(deductions),
            "bonuses": _serialize_money(bonuses),
            "net_salary": _serialize_money(net),
            "currency": currency,
            "loan_deductions": _loan_deductions_payload(estimate),
        })

    currencies = list(totals_by_currency.keys())
    if len(currencies) == 1:
        summary_currency = currencies[0]
        summary_totals = totals_by_currency[summary_currency]
    else:
        summary_currency = "MIXED" if currencies else "TZS"
        summary_totals = {
            "total_employees": len(rows),
            "total_base_salary": sum((b["total_base_salary"] for b in totals_by_currency.values()), Decimal("0.00")),
            "total_deductions": sum((b["total_deductions"] for b in totals_by_currency.values()), Decimal("0.00")),
            "total_bonuses": sum((b["total_bonuses"] for b in totals_by_currency.values()), Decimal("0.00")),
            "total_net_salary": sum((b["total_net_salary"] for b in totals_by_currency.values()), Decimal("0.00")),
        }

    return {
        "month": month,
        "year": year,
        "summary": {
            "total_employees": summary_totals["total_employees"] if currencies else 0,
            "total_base_salary": _serialize_money(summary_totals["total_base_salary"]),
            "total_deductions": _serialize_money(summary_totals["total_deductions"]),
            "total_bonuses": _serialize_money(summary_totals["total_bonuses"]),
            "total_net_salary": _serialize_money(summary_totals["total_net_salary"]),
            "currency": summary_currency,
            "currencies": currencies,
            "by_currency": {
                code: {
                    "total_employees": bucket["total_employees"],
                    "total_base_salary": _serialize_money(bucket["total_base_salary"]),
                    "total_deductions": _serialize_money(bucket["total_deductions"]),
                    "total_bonuses": _serialize_money(bucket["total_bonuses"]),
                    "total_net_salary": _serialize_money(bucket["total_net_salary"]),
                    "currency": code,
                }
                for code, bucket in totals_by_currency.items()
            },
        },
        "employees": rows,
    }


def departments_for_preview(payload):
    department_data = {}
    total_net = Decimal("0.00")
    for row in payload.get("employees", []):
        name = row.get("employee", {}).get("department") or "Unassigned"
        if name not in department_data:
            department_data[name] = {
                "employees": [],
                "employee_count": 0,
                "total_salary": Decimal("0.00"),
            }
        net = Decimal(str(row.get("net_salary") or "0"))
        total_net += net
        department_data[name]["employees"].append(row)
        department_data[name]["employee_count"] += 1
        department_data[name]["total_salary"] += net

    sorted_departments = []
    for name in sorted(department_data.keys()):
        info = department_data[name]
        percentage = Decimal("0.00")
        if total_net > 0:
            percentage = (info["total_salary"] / total_net) * Decimal("100")
        info["percentage"] = round(percentage, 2)
        info["total_salary_display"] = _serialize_money(info["total_salary"])
        sorted_departments.append((name, info))
    return sorted_departments, total_net


def render_projected_eom_pdf(payload):
    try:
        from weasyprint import HTML
    except ImportError as exc:
        raise ImportError("PDF generation is not available. Please ensure WeasyPrint is installed.") from exc

    month = payload["month"]
    year = payload["year"]
    sorted_departments, total_net = departments_for_preview(payload)
    html = render_to_string("finance/projected_eom.html", {
        "report_title": f"Projected Salaries - {calendar.month_name[month]} {year}",
        "current_month_name": calendar.month_name[month],
        "current_year": year,
        "sorted_departments": sorted_departments,
        "total_employees": len(payload.get("employees") or []),
        "total_projected_salaries": _serialize_money(total_net),
        "summary": payload.get("summary") or {},
        "generated_at": timezone.now(),
    })
    return HTML(string=html).write_pdf()


def generate_salaries_from_projected(*, month, year, employee_ids, generated_by, approved_by, approval_notes, tenant):
    notes = approval_notes or DEFAULT_APPROVAL_NOTES
    profiles = _eligible_profiles(employee_ids or None)
    currencies = {p.currency for p in profiles}
    if len(currencies) > 1:
        raise ValueError("Cannot generate a salary run that mixes currencies. Select one currency at a time.")

    if approved_by is None:
        approved_by = generated_by
    elif approved_by.pk != generated_by.pk:
        if not Membership.objects.filter(user=approved_by, tenant=tenant, status="active").exists():
            raise ValueError("Selected approved_by user was not found in this workspace.")

    created = []
    errors = []
    for profile in profiles:
        existing = Salary.internal.filter(employee=profile.employee, month=month, year=year).first()
        if existing:
            errors.append({
                "employee": profile.employee.display_name,
                "employee_id": str(profile.employee_id),
                "error": f"Salary already exists for {profile.employee.display_name} for {month}/{year}",
            })
            continue
        try:
            estimate = Salary(employee=profile.employee, month=month, year=year)
            deductions = estimate.calculate_deductions()
            payment_method = "cash" if profile.payment_method == "cash" else "bank"
            salary = Salary(
                employee=profile.employee,
                month=month,
                year=year,
                base_salary=profile.base_salary,
                deductions=deductions,
                bonuses=Decimal("0.00"),
                currency=profile.currency,
                payment_method=payment_method,
                approval_status="approved",
                approved_by=approved_by,
                approved_at=timezone.now(),
                approval_notes=notes,
            )
            salary.save()
            created.append({
                "id": str(salary.id),
                "employee": profile.employee.display_name,
                "employee_id": str(profile.employee_id),
                "base_salary": _serialize_money(salary.base_salary),
                "deductions": _serialize_money(salary.deductions),
                "total_amount": _serialize_money(salary.total_amount),
                "currency": salary.currency,
            })
        except Exception as exc:
            errors.append({
                "employee": profile.employee.display_name,
                "employee_id": str(profile.employee_id),
                "error": str(exc),
            })

    return {
        "message": f"Generated {len(created)} salary records for {month}/{year}",
        "month": month,
        "year": year,
        "created_count": len(created),
        "error_count": len(errors),
        "created_salaries": created,
        "errors": errors,
    }


def resolve_approver(approved_by_user_id):
    if not approved_by_user_id:
        return None
    user = User.objects.filter(pk=approved_by_user_id).first()
    if not user:
        raise ValueError("Selected approved_by user was not found.")
    return user
