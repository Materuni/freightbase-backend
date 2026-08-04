from apps.billing.models import TenantEntitlementOverride, PlanEntitlement


def has_entitlement(tenant, entitlement_code: str) -> bool:
    """Resolve whether a tenant has a feature enabled.

    Precedence: a per-tenant override wins outright; otherwise the plan's
    default; otherwise False. Moving a feature between tiers, or granting it
    to one tenant, is a data change here — never a code change.
    """
    override = TenantEntitlementOverride.objects.filter(
        tenant=tenant, entitlement__code=entitlement_code
    ).first()
    if override:
        return override.enabled

    subscription = getattr(tenant, "subscription", None)
    if subscription is None:
        return False

    plan_entitlement = PlanEntitlement.objects.filter(
        plan=subscription.plan, entitlement__code=entitlement_code
    ).first()
    return plan_entitlement.enabled_by_default if plan_entitlement else False
