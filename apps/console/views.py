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
    return (Tenant.all_objects.exclude(schema_name="public").exclude(status="deleted")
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
        tenants = Tenant.all_objects.exclude(schema_name="public").exclude(status="deleted")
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
        tenant = get_object_or_404(Tenant.all_objects.exclude(schema_name="public").exclude(status="deleted"), pk=pk)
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

def _provider_label(name):
    from apps.integrations.payments import provider_label
    return provider_label(name)


def _payment_row(p):
    return {"id": str(p.id), "tenant": str(p.tenant_id), "tenant_name": getattr(p.tenant, "name", None),
            "amount": str(p.amount), "currency": p.currency, "method": p.method,
            "method_label": p.get_method_display(), "reference": p.reference, "paid_on": _iso(p.paid_on),
            "months": p.months, "period_start": _iso(p.period_start), "period_end": _iso(p.period_end),
            "provider": p.provider, "provider_label": _provider_label(p.provider), "provider_reference": p.provider_reference,
            "checkout": str(p.checkout.id) if hasattr(p, "checkout") else None, "status": p.status, "notes": p.notes,
            "recorded_by": _person(p.recorded_by), "created_at": _iso(p.created_at)}


def _activity_row(a):
    return {"id": str(a.id), "action": a.action, "summary": a.summary, "details": a.details,
            "actor": _person(a.actor), "actor_role": a.actor_role,
            "tenant": str(a.tenant_id) if a.tenant_id else None,
            "tenant_name": a.tenant.name if a.tenant_id else None, "created_at": _iso(a.created_at)}


class PaymentListView(ConsoleView):
    capability = "view_payments"

    def get(self, request):
        qs = PlatformPayment.objects.select_related("tenant", "recorded_by", "checkout")
        q = (request.query_params.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(tenant__name__icontains=q) | Q(reference__icontains=q) | Q(provider_reference__icontains=q))
        source = request.query_params.get("source")
        if source == "manual":
            qs = qs.filter(provider="manual")
        elif source == "online":
            qs = qs.exclude(provider="manual")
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


# ── phase 2: plans & trial length ──────────────────────────────────────

def _plan_row(p, show_money, features=None):
    row = {"code": p.code, "name": p.name, "description": p.description, "user_cap": p.user_cap,
           "is_featured": p.is_featured, "sort_order": p.sort_order, "status": p.status,
           "workspaces": Subscription.objects.filter(plan=p).exclude(status="cancelled")
                                             .exclude(tenant__schema_name="public").count()}
    if show_money:
        row.update(monthly_price=str(p.monthly_price), currency=p.currency)
    if features is not None:
        row["features"] = features
    return row


def _plan_features(plan, all_features):
    on = dict(PlanEntitlement.objects.filter(plan=plan).values_list("entitlement__code", "enabled_by_default"))
    return [{"code": f.code, "name": f.name, "included": bool(on.get(f.code, False))} for f in all_features]


class PlanManageView(ConsoleView):
    """GET full plan list (with archived + features) for manage_plans; POST creates."""
    capability = "manage_plans"

    def get(self, request):
        from apps.billing.models import PlatformConfiguration
        features = list(Entitlement.objects.all().order_by("name"))
        plans = Plan.all_objects.exclude(status="deleted").order_by("sort_order", "monthly_price")
        from django.conf import settings
        from apps.integrations.payments import online_payments_enabled
        config = PlatformConfiguration.get_solo()
        return Response({
            "plans": [_plan_row(p, True, _plan_features(p, features)) for p in plans],
            "trial_duration_days": config.trial_duration_days,
            "bank_instructions": config.bank_instructions,
            "online_payments": online_payments_enabled(),
            "payment_provider": _provider_label(settings.PAYMENT_PROVIDER) if online_payments_enabled() else "",
        })

    def post(self, request):
        try:
            plan = services.save_plan(request.user, request.data)
        except (ValueError, TypeError) as exc:
            return _bad(exc)
        return Response(_plan_row(plan, True), status=status.HTTP_201_CREATED)


class PlanEditView(ConsoleView):
    capability = "manage_plans"

    def patch(self, request, code):
        try:
            plan = services.save_plan(request.user, request.data, code=code)
        except (ValueError, TypeError) as exc:
            return _bad(exc)
        return Response(_plan_row(plan, True))

    def post(self, request, code, action):
        d = request.data
        try:
            if action == "archive":
                services.set_plan_status(request.user, code, False)
            elif action == "restore":
                services.set_plan_status(request.user, code, True)
            elif action == "features":
                services.set_plan_feature(request.user, code, d.get("code") or "", bool(d.get("included")))
            else:
                return Response({"detail": "Unknown action."}, status=status.HTTP_404_NOT_FOUND)
        except (ValueError, TypeError) as exc:
            return _bad(exc)
        return Response({"ok": True})


class TrialSettingView(ConsoleView):
    capability = "manage_plans"

    def patch(self, request):
        try:
            config = services.set_trial_days(request.user, request.data.get("trial_duration_days"))
        except (ValueError, TypeError) as exc:
            return _bad(exc if isinstance(exc, ValueError) else ValueError("Enter a number of days."))
        return Response({"trial_duration_days": config.trial_duration_days})


# ── phase 2: people across workspaces ─────────────────────────────────

def _user_row(u):
    return {
        **_person(u), "phone": u.phone, "is_active": u.is_active, "last_login": _iso(u.last_login),
        "date_joined": _iso(u.date_joined), "platform_role": u.platform_role,
        "workspaces": [{"id": str(m.tenant_id), "name": m.tenant.name, "role": m.role,
                        "role_label": m.get_role_display(), "status": m.status,
                        "workspace_status": m.tenant.status}
                       for m in u.memberships.all() if m.tenant.schema_name != "public"],
    }


class UserSearchView(ConsoleView):
    capability = "view_users"

    def get(self, request):
        from django.db.models import Prefetch
        from apps.accounts.models import Membership
        qs = User.objects.prefetch_related(
            Prefetch("memberships", queryset=Membership.all_objects.select_related("tenant"))).order_by("-date_joined")
        q = (request.query_params.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
                           | Q(phone__icontains=q) | Q(memberships__tenant__name__icontains=q)).distinct()
        state = request.query_params.get("state")
        if state == "active":
            qs = qs.filter(is_active=True)
        elif state == "inactive":
            qs = qs.filter(is_active=False)
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([_user_row(u) for u in page])


class UserActionView(ConsoleView):
    capability = "manage_users"

    def post(self, request, pk, action):
        user = get_object_or_404(User, pk=pk)
        try:
            if action == "deactivate":
                services.set_user_active(request.user, user, False, request.data.get("reason", ""))
            elif action == "reactivate":
                services.set_user_active(request.user, user, True)
            elif action == "reset-link":
                link, delivery = services.password_reset_link(request.user, user)
                return Response({"link": link, "emailed": delivery not in (None, False, "email-failed", "email-noop")})
            else:
                return Response({"detail": "Unknown action."}, status=status.HTTP_404_NOT_FOUND)
        except ValueError as exc:
            return _bad(exc)
        return Response({"ok": True})


# ── phase 2: console team & invites ───────────────────────────────────

def _invite_row(i):
    return {"id": str(i.id), "email": i.email, "name": i.name, "role": i.role,
            "role_label": dict(User.PLATFORM_ROLES).get(i.role, i.role),
            "invited_by": _person(i.invited_by), "created_at": _iso(i.created_at),
            "expires_at": _iso(i.expires_at), "is_open": i.is_open}


def _invite_response(invite, token, code, delivery):
    from apps.console.team import invite_link
    return {**_invite_row(invite), "link": invite_link(token), "code": code,
            "emailed": delivery not in (None, False, "email-failed", "email-noop")}


class TeamView(ConsoleView):
    capability = "manage_team"

    def get(self, request):
        from apps.console.models import PlatformInvite
        members = User.objects.exclude(platform_role="").order_by("first_name", "email")
        invites = [i for i in PlatformInvite.objects.select_related("invited_by")
                   .filter(accepted_at__isnull=True, revoked_at__isnull=True) if i.is_open]
        return Response({
            "members": [{**_me(m), "is_active": m.is_active, "last_login": _iso(m.last_login),
                         "is_you": m.pk == request.user.pk} for m in members],
            "invites": [_invite_row(i) for i in invites],
            "roles": [{"code": c, "label": l} for c, l in User.PLATFORM_ROLES],
        })


class TeamInviteView(ConsoleView):
    capability = "manage_team"

    def post(self, request, pk=None, action=None):
        from apps.console import team
        from apps.console.models import PlatformInvite
        try:
            if pk is None:
                d = request.data
                result = team.create_invite(request.user, d.get("email", ""), d.get("role", ""), d.get("name", ""))
                return Response(_invite_response(*result), status=status.HTTP_201_CREATED)
            invite = get_object_or_404(PlatformInvite, pk=pk)
            if action == "revoke":
                team.revoke_invite(request.user, invite.pk)
                return Response({"ok": True})
            if action == "resend":
                if not invite.is_open and not invite.revoked_at:
                    raise ValueError("This invitation was already used.")
                result = team.create_invite(request.user, invite.email, invite.role, invite.name)
                return Response(_invite_response(*result))
            return Response({"detail": "Unknown action."}, status=status.HTTP_404_NOT_FOUND)
        except ValueError as exc:
            return _bad(exc)


class TeamMemberView(ConsoleView):
    capability = "manage_team"

    def patch(self, request, pk):
        from apps.console import team
        try:
            member = team.change_role(request.user, pk, request.data.get("role", ""))
        except ValueError as exc:
            return _bad(exc)
        return Response(_me(member))

    def delete(self, request, pk):
        from apps.console import team
        try:
            team.remove_member(request.user, pk)
        except ValueError as exc:
            return _bad(exc)
        return Response(status=status.HTTP_204_NO_CONTENT)


class InviteLookupView(APIView):
    """Public: what an invite is for, from its link token or email + code."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        from apps.console import team
        d = request.data
        try:
            invite = team.find_invite(token=d.get("token", ""), email=d.get("email", ""), code=d.get("code", ""))
        except ValueError as exc:
            return _bad(exc)
        return Response({"email": invite.email, "name": invite.name, "role": invite.role,
                         "role_label": dict(User.PLATFORM_ROLES).get(invite.role, invite.role),
                         "invited_by": invite.invited_by.display_name if invite.invited_by else None,
                         "has_account": User.objects.filter(email__iexact=invite.email).exists(),
                         "expires_at": _iso(invite.expires_at)})


class InviteAcceptView(APIView):
    """Public: accept an invite and sign straight in to the console."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        from apps.console import team
        d = request.data
        try:
            user = team.accept_invite(token=d.get("token", ""), email=d.get("email", ""), code=d.get("code", ""),
                                      first_name=d.get("first_name", ""), last_name=d.get("last_name", ""),
                                      password=d.get("password") or "")
        except ValueError as exc:
            return _bad(exc)
        refresh = RefreshToken.for_user(user)
        refresh["scope"] = "console"
        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])
        return Response({"access": str(refresh.access_token), "refresh": str(refresh), "user": _me(user)},
                        status=status.HTTP_201_CREATED)



class PaymentSettingsView(ConsoleView):
    """How workspaces pay by bank: the text on their Billing page."""
    capability = "manage_plans"

    def patch(self, request):
        from apps.billing.models import PlatformConfiguration
        text = (request.data.get("bank_instructions") or "").strip()[:2000]
        config = PlatformConfiguration.get_solo()
        config.bank_instructions = text
        config.save(update_fields=["bank_instructions", "updated_at"])
        services.log(request.user, "bank_instructions", "Bank payment instructions updated")
        return Response({"bank_instructions": config.bank_instructions})


# ── online checkouts (audit) ──────────────────────────────────────────

def _checkout_row(c):
    return {"id": str(c.id), "tenant": str(c.tenant_id), "tenant_name": c.tenant.name,
            "plan": c.plan.name, "months": c.months, "amount": str(c.amount), "currency": c.currency,
            "provider": c.provider, "provider_label": _provider_label(c.provider),
            "provider_reference": c.provider_reference, "status": c.status, "method": c.method,
            "failure_reason": c.failure_reason, "started_by": _person(c.started_by),
            "created_at": _iso(c.created_at), "paid_at": _iso(c.paid_at), "expires_at": _iso(c.expires_at),
            "last_checked_at": _iso(c.last_checked_at), "checks": c.checks,
            "payment": str(c.payment_id) if c.payment_id else None}


def _event_row(e):
    return {"id": str(e.id), "source": e.source, "event_type": e.event_type, "verified": e.verified,
            "provider_reference": e.provider_reference, "outcome": e.outcome, "error": e.error,
            "payload": e.payload, "headers": e.headers, "created_at": _iso(e.created_at)}


class CheckoutListView(ConsoleView):
    capability = "view_payments"

    def get(self, request):
        from apps.billing.models import Checkout
        qs = Checkout.objects.select_related("tenant", "plan", "started_by")
        st = request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        q = (request.query_params.get("search") or "").strip()
        if q:
            qs = qs.filter(Q(tenant__name__icontains=q) | Q(provider_reference__icontains=q))
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([_checkout_row(c) for c in page])


class CheckoutDetailView(ConsoleView):
    capability = "view_payments"

    def get(self, request, pk):
        from apps.billing.models import Checkout, PaymentEvent
        c = get_object_or_404(Checkout.objects.select_related("tenant", "plan", "started_by"), pk=pk)
        events = PaymentEvent.objects.filter(Q(checkout=c) | Q(provider=c.provider, provider_reference=c.provider_reference)
                                             if c.provider_reference else Q(checkout=c)).order_by("created_at")
        return Response({**_checkout_row(c), "events": [_event_row(e) for e in events]})

    def post(self, request, pk):
        """Ask the provider now (Finance)."""
        from apps.billing.models import Checkout
        from apps.billing.services.payments import check_checkout
        requires("record_payment")(request.user)
        c = get_object_or_404(Checkout, pk=pk)
        c = check_checkout(c, late_ok=True)
        services.log(request.user, "checkout_checked", f"Asked the provider about checkout {c.provider_reference}",
                     c.tenant, checkout=str(c.id), status=c.status)
        return Response({"status": c.status})


class WebhookLogView(ConsoleView):
    """Every provider message, including rejected and unmatched ones."""
    capability = "view_payments"

    def get(self, request):
        from apps.billing.models import PaymentEvent
        qs = PaymentEvent.objects.filter(source="webhook")
        outcome = request.query_params.get("outcome")
        if outcome:
            qs = qs.filter(outcome=outcome)
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response([_event_row(e) for e in page])
