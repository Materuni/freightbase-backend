from django.conf import settings

from apps.tenants import subdomains
from apps.tenants.models import Domain


def tenant_needs_company_setup(tenant) -> bool:
    name = (tenant.name or "").strip()
    if not name or name == "My Workspace":
        return True
    return name.endswith("'s Workspace")


def workspace_status_payload(tenant) -> dict:
    domain_row = tenant.domains.filter(is_primary=True).first()
    subdomain = domain_row.domain.split(".")[0] if domain_row else ""
    return {
        "schema_status": tenant.schema_status,
        "subdomain": subdomain,
        "workspace_domain": domain_row.domain if domain_row else "",
        "company_name": tenant.name,
        "company_size": tenant.company_size,
        "needs_company_setup": tenant_needs_company_setup(tenant),
    }


def apply_workspace_update(tenant, data: dict, *, user=None) -> dict:
    update_fields = []
    if "company_name" in data and data.get("company_name"):
        tenant.name = data["company_name"]
        update_fields.append("name")
    if "company_size" in data:
        tenant.company_size = data["company_size"] or ""
        update_fields.append("company_size")
    if update_fields:
        tenant.save(update_fields=update_fields)

    subdomain_changed = False
    handoff_code = None
    if data.get("subdomain"):
        domain_row = tenant.domains.filter(is_primary=True).first()
        new_domain = f"{data['subdomain']}.{settings.BASE_DOMAIN}"
        if domain_row and domain_row.domain != new_domain:
            # Keep the previous hostname as a non-primary alias so
            # TenantMainMiddleware still resolves the tab the user is on
            # (deferred handoff stays on the old API host).
            domain_row.is_primary = False
            domain_row.save(update_fields=["is_primary"])
            Domain.objects.update_or_create(
                domain=new_domain,
                defaults={"tenant": tenant, "is_primary": True},
            )
            Domain.objects.filter(tenant=tenant).exclude(domain=new_domain).update(is_primary=False)
            subdomain_changed = True
            if user is not None:
                from apps.accounts.models import LoginHandoff

                handoff_code = LoginHandoff.issue(user, tenant).code

    payload = workspace_status_payload(tenant)
    if subdomain_changed:
        payload["subdomain_changed"] = True
        payload["handoff_code"] = handoff_code
    return payload
