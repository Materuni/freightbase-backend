from django_tenants.models import DomainMixin


class Domain(DomainMixin):
    """Required by django-tenants. Powers per-tenant subdomains/custom domains
    for public pages later; the authenticated app resolves the tenant via JWT."""
    pass
