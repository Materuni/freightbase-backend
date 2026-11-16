"""Platform console API (console.<domain> -> api.<domain>/api/v1/console/).
Public schema only; every view needs a console session and a platform role
(see permissions.py). Money fields are left out for roles without view_money."""
from collections import defaultdict
from datetime import timedelta

from django.contrib.auth import authenticate, get_user_model
from django.db.models import Count, Max, Q, Sum
from django.db.models.functions import TruncWeek
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.billing.models import Entitlement, Plan, PlanEntitlement, Subscription, TenantEntitlementOverride
from apps.console import services
from apps.console.models import PlatformAuditLog, PlatformPayment
from apps.console.permissions import IsConsoleUser, can, capabilities_for, requires, role_of
from apps.core.pagination import StandardPageNumberPagination
from apps.tenants.models import Tenant

User = get_user_model()


def _person(user):
    return {"id": str(user.id), "name": user.display_name, "email": user.email} if user else None


def _me(user):
    role = role_of(user)
    return {**_person(user), "role": role, "role_label": dict(User.PLATFORM_ROLES).get(role, ""),
            "capabilities": capabilities_for(role)}


def _workspaces():
    return (Tenant.objects.exclude(schema_name="public")
            .select_related("subscription__plan")
            .prefetch_related("domains")
            .annotate(users=Count("memberships", filter=Q(memberships__status="active"), distinct=True),
                      last_active=Max("memberships__user__last_login")))


def _subdomain(tenant):
    domains = list(tenant.domains.all())
    primary = next((d for d in domains if d.is_primary), domains[0] if domains else None)
    return primary.domain.split(".")[0] if primary else tenant.schema_name


def _iso(v):
    return v.isoformat() if v else None


def _workspace_row(t, show_money):
    sub = getattr(t, "subscription", None)
    row = {
        "id": str(t.id), "name": t.name, "subdomain": _subdomain(t), "schema_status": t.schema_status,
        "status": t.status, "created_at": _iso(t.created_at), "users": getattr(t, "users", 0),
        "last_active": _iso(getattr(t, "last_active", None)), "contact_email": t.contact_email,
        "contact_phone": t.contact_phone, "company_size": t.company_size,
        "plan": sub.plan.code if sub else t.plan, "plan_name": sub.plan.name if sub else t.get_plan_display(),
        "subscription_status": sub.status if sub else None,
        "trial_ends_at": _iso(sub.trial_ends_at) if sub else None,
        "current_period_end": _iso(sub.current_period_end) if sub else None,
    }
    if show_money and sub:
        row["monthly_price"] = str(sub.plan.monthly_price)
        row["currency"] = sub.plan.currency
        row["last_payment_at"] = _iso(sub.last_payment_at)
    return row


def _bad(exc):
    return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class ConsoleView(APIView):
    permission_classes = [IsConsoleUser]
    capability = None


# ── session ─────────────────────────────────────────────────────────────

class ConsoleLoginView(APIView):
    """Console sign-in: email + password of a user with a platform role.
    The tokens carry scope="console", so they open only the console."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        email = (request.data.get("email") or "").strip().lower()
        password = request.data.get("password") or ""
        user = None
        match = User.objects.filter(email__iexact=email).first() if email else None
        if match is not None:
            user = authenticate(request, username=match.get_username(), password=password)
        if user is None or not role_of(user):
            return Response({"detail": "Wrong email or password, or no console access."},
                            status=status.HTTP_400_BAD_REQUEST)
        refresh = RefreshToken.for_user(user)
        refresh["scope"] = "console"
        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])
        services.log(user, "sign_in", "Signed in to the console")
        return Response({"access": str(refresh.access_token), "refresh": str(refresh), "user": _me(user)})


class ConsoleMeView(ConsoleView):
    def get(self, request):
        return Response(_me(request.user))


# ── overview ────────────────────────────────────────────────────────────

class OverviewView(ConsoleView):
    def get(self, request):
        now = timezone.now()
        today = timezone.localdate()
        show_money = can(request.user, "view_money")
        tenants = Tenant.objects.exclude(schema_name="public")
        subs = Subscription.objects.exclude(tenant__schema_name="public").select_related("plan", "tenant")

        by_status = dict(subs.values_list("status").annotate(n=Count("id")).values_list("status", "n"))
        trials_ending = subs.filter(status="trialing", trial_ends_at__gte=now, trial_ends_at__lte=now + timedelta(days=7))
        stuck = tenants.filter(Q(schema_status="failed") | Q(schema_status="pending", created_at__lt=now - timedelta(minutes=15)))

        def active_since(days):
            return (tenants.filter(memberships__status="active",
                                   memberships__user__last_login__gte=now - timedelta(days=days))
                    .distinct().count())

        weeks_from = now - timedelta(weeks=12)
        signups = (tenants.filter(created_at__gte=weeks_from).annotate(week=TruncWeek("created_at"))
                   .values("week").annotate(n=Count("id")).order_by("week"))

        data = {
            "workspaces": {
                "total": tenants.count(),
                "active": by_status.get("active", 0),
                "trialing": by_status.get("trialing", 0),
                "trial_ending_7d": trials_ending.count(),
                "expired_unpaid": by_status.get("limited", 0),
                "past_due": by_status.get("past_due", 0),
                "cancelled": by_status.get("cancelled", 0),
                "suspended": tenants.filter(status="suspended").count(),
                "setup_problems": stuck.count(),
                "active_7d": active_since(7),
                "active_30d": active_since(30),
                "new_this_month": tenants.filter(created_at__date__gte=today.replace(day=1)).count(),
            },
            "signups_by_week": [{"week": row["week"].date().isoformat(), "count": row["n"]} for row in signups],
            "trials_ending": [_workspace_row(s.tenant, show_money) for s in trials_ending.order_by("trial_ends_at")[:8]],
            "setup_problems": [{"id": str(t.id), "name": t.name, "schema_status": t.schema_status,
                                "created_at": _iso(t.created_at)} for t in stuck.order_by("-created_at")[:8]],
            "recent_signups": [_workspace_row(t, show_money) for t in _workspaces().order_by("-created_at")[:6]],
        }
        if show_money:
            mrr = defaultdict(lambda: 0)
            for s in subs.filter(status="active"):
                mrr[s.plan.currency] += s.plan.monthly_price
            month_start = today.replace(day=1)
            last_month_start = (month_start - timedelta(days=1)).replace(day=1)
            paid = PlatformPayment.objects.filter(status="confirmed")

            def per_currency(qs):
                return {r["currency"]: str(r["t"]) for r in qs.values("currency").annotate(t=Sum("amount"))}

            data["money"] = {
                "mrr": {k: str(v) for k, v in mrr.items()},
                "received_this_month": per_currency(paid.filter(paid_on__gte=month_start)),
                "received_last_month": per_currency(paid.filter(paid_on__gte=last_month_start, paid_on__lt=month_start)),
                "paying_workspaces": by_status.get("active", 0),
            }
        return Response(data)


# ── workspaces ──────────────────────────────────────────────────────────

class WorkspaceListView(ConsoleView):
    capability = "view_workspaces"
    FILTERS = {
        "trialing": Q(subscription__status="trialing"),
        "active": Q(subscription__status="active"),
        "expired": Q(subscription__status="limited"),
        "past_due": Q(subscription__status="past_due"),
        "cancelled": Q(subscription__status="cancelled"),
        "suspended": Q(status="suspended"),
        "setup_problems": Q(schema_status__in=["failed", "pending"]),
    }

    def get(self, request):
        qs = _workspaces()
        q = (request.query_params.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(domains__domain__icontains=q) | Q(contact_email__icontains=q)
                           | Q(contact_phone__icontains=q) | Q(memberships__user__email__icontains=q)).distinct()
        flt = self.FILTERS.get(request.query_params.get("status") or "")
        if flt is not None:
            qs = qs.filter(flt)
        plan = request.query_params.get("plan")
        if plan:
            qs = qs.filter(subscription__plan__code=plan)
        order = {"name": "name", "newest": "-created_at", "last_active": "-last_active",
                 "trial_end": "subscription__trial_ends_at"}.get(request.query_params.get("order") or "", "-created_at")
        qs = qs.order_by(order, "name")
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        show_money = can(request.user, "view_money")
        return paginator.get_paginated_response([_workspace_row(t, show_money) for t in page])


def _usage(tenant):
    """Rough size of what the workspace keeps, read inside its schema."""
    if tenant.schema_status != "ready":
        return None
    from django_tenants.utils import schema_context
    out = {}
    try:
        with schema_context(tenant.schema_name):
            from apps.cash.models import CashRequest
            from apps.clearance.models import ClearanceFile
            from apps.finance.models import Invoice
            from apps.transportation.models import Trip
            for key, model in (("clearance_files", ClearanceFile), ("trips", Trip),
                               ("invoices", Invoice), ("cash_requests", CashRequest)):
                manager = getattr(model, "internal", model.objects)
                out[key] = manager.count()
    except Exception:  # noqa: BLE001 -- usage is informative only
        return None
    return out


class WorkspaceDetailView(ConsoleView):
    capability = "view_workspaces"

    def get(self, request, pk):
        tenant = get_object_or_404(_workspaces(), pk=pk)
        show_money = can(request.user, "view_money")
        sub = getattr(tenant, "subscription", None)
        from apps.accounts.models import Membership
        members = (Membership.objects.filter(tenant=tenant).select_related("user")
                   .order_by("-status", "role", "user__first_name"))
        overrides = {o.entitlement_id: o for o in TenantEntitlementOverride.objects.filter(tenant=tenant)}
        plan_defaults = ({pe.entitlement_id: pe.enabled_by_default
                          for pe in PlanEntitlement.objects.filter(plan=sub.plan)} if sub else {})
        features = []
        for e in Entitlement.objects.all().order_by("name"):
            default = plan_defaults.get(e.id, False)
            o = overrides.get(e.id)
            features.append({"code": e.code, "name": e.name, "description": e.description, "plan_default": default,
                             "override": None if o is None else o.enabled, "note": o.note if o else "",
                             "enabled": default if o is None else o.enabled})
        data = {
            **_workspace_row(tenant, show_money),
            "domains": [d.domain for d in tenant.domains.all()],
            "members": [{"name": m.user.display_name, "email": m.user.email, "phone": m.user.phone,
                         "role": m.role, "archetype": m.archetype, "status": m.status,
                         "last_login": _iso(m.user.last_login)} for m in members],
            "features": features,
            "usage": _usage(tenant),
            "activity": [_activity_row(a) for a in PlatformAuditLog.objects.filter(tenant=tenant)
                         .select_related("actor")[:30]],
            "trial_started_at": _iso(sub.trial_started_at) if sub else None,
        }
        if can(request.user, "view_payments"):
            data["payments"] = [_payment_row(p) for p in tenant.platform_payments.select_related("recorded_by")[:50]]
        return Response(data)


class WorkspaceActionView(ConsoleView):
    """POST /workspaces/<id>/<action>/ -- each action checks its own capability."""

    ACTIONS = {
        "extend-trial": "extend_trial", "change-plan": "change_plan", "payments": "record_payment",
        "suspend": "suspend", "reactivate": "suspend", "rebuild": "rebuild_schema", "features": "toggle_feature",
    }

    def post(self, request, pk, action):
        capability = self.ACTIONS.get(action)
        if capability is None:
            return Response({"detail": "Unknown action."}, status=status.HTTP_404_NOT_FOUND)
        requires(capability)(request.user)
        tenant = get_object_or_404(Tenant.objects.exclude(schema_name="public"), pk=pk)
        d = request.data
        try:
            if action == "extend-trial":
                services.extend_trial(request.user, tenant, int(d.get("days") or 0), d.get("reason", ""))
            elif action == "change-plan":
                services.change_plan(request.user, tenant, d.get("plan") or "", d.get("reason", ""))
            elif action == "payments":
                payment = services.record_payment(
                    request.user, tenant, amount=d.get("amount"), currency=d.get("currency") or "TZS",
                    method=d.get("method") or "bank_transfer", reference=d.get("reference", ""),
                    paid_on=d.get("paid_on") or None, months=d.get("months") or 1, notes=d.get("notes", ""))
                return Response(_payment_row(payment), status=status.HTTP_201_CREATED)
            elif action == "suspend":
                services.set_suspended(request.user, tenant, True, d.get("reason", ""))
            elif action == "reactivate":
                services.set_suspended(request.user, tenant, False, d.get("reason", ""))
            elif action == "rebuild":
                services.rebuild_schema(request.user, tenant)
            elif action == "features":
                enabled = d.get("enabled")
                services.set_feature(request.user, tenant, d.get("code") or "",
                                     None if enabled is None else bool(enabled), d.get("note", ""))
        except (ValueError, TypeError) as exc:
            return _bad(exc)
        return Response({"ok": True})


# ── payments, plans, activity ──────────────────────────────────────────

def _payment_row(p):
    return {"id": str(p.id), "tenant": str(p.tenant_id), "tenant_name": getattr(p.tenant, "name", None),
            "amount": str(p.amount), "currency": p.currency, "method": p.method,
            "method_label": p.get_method_display(), "reference": p.reference, "paid_on": _iso(p.paid_on),
            "months": p.months, "period_start": _iso(p.period_start), "period_end": _iso(p.period_end),
            "provider": p.provider, "status": p.status, "notes": p.notes,
            "recorded_by": _person(p.recorded_by), "created_at": _iso(p.created_at)}


def _activity_row(a):
    return {"id": str(a.id), "action": a.action, "summary": a.summary, "details": a.details,
            "actor": _person(a.actor), "actor_role": a.actor_role,
            "tenant": str(a.tenant_id) if a.tenant_id else None,
            "tenant_name": a.tenant.name if a.tenant_id else None, "created_at": _iso(a.created_at)}


class PaymentListView(ConsoleView):
    capability = "view_payments"

    def get(self, request):
        qs = PlatformPayment.objects.select_related("tenant", "recorded_by")
        q = (request.query_params.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(tenant__name__icontains=q) | Q(reference__icontains=q))
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([_payment_row(p) for p in page])


class PlanListView(ConsoleView):
    def get(self, request):
        show_money = can(request.user, "view_money")
        rows = []
        for p in Plan.objects.all().order_by("sort_order", "monthly_price"):
            row = {"code": p.code, "name": p.name, "description": p.description, "user_cap": p.user_cap,
                   "workspaces": Subscription.objects.filter(plan=p).exclude(tenant__schema_name="public").count()}
            if show_money:
                row.update(monthly_price=str(p.monthly_price), currency=p.currency)
            rows.append(row)
        return Response(rows)


class ActivityView(ConsoleView):
    capability = "view_activity"

    def get(self, request):
        qs = PlatformAuditLog.objects.select_related("actor", "tenant")
        action = request.query_params.get("action")
        if action:
            qs = qs.filter(action=action)
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([_activity_row(a) for a in page])
