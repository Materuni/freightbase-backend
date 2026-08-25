from celery import shared_task


@shared_task(bind=True, max_retries=3, default_retry_delay=10)
def provision_tenant_schema(self, tenant_id):
    """Provisions a tenant's Postgres schema out-of-band. Registration no
    longer blocks on django-tenants' full migration sequence."""
    from apps.tenants.models import Tenant

    tenant = Tenant.objects.filter(pk=tenant_id).first()
    if tenant is None:
        return
    try:
        tenant.create_schema(check_if_exists=True, verbosity=0)
    except Exception as exc:
        tenant.schema_status = "failed"
        tenant.save(update_fields=["schema_status"])
        raise self.retry(exc=exc)
    tenant.schema_status = "ready"
    tenant.save(update_fields=["schema_status"])
