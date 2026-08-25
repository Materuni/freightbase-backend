import pytest
from django.conf import settings

from apps.tenants import subdomains
from apps.tenants.models import Domain, Tenant


@pytest.mark.django_db
def test_suggest_from_company_name_includes_core_variants():
    suggestions = subdomains.suggest_from_company_name("Acme Logistics Ltd")
    labels = {s["subdomain"] for s in suggestions}
    assert "acme-logistics" in labels
    assert "acmelogistics" in labels
    assert "acme" in labels
    assert "all" in labels
    assert "acme-logistics-ltd" not in labels
    assert all(s["available"] for s in suggestions)
    assert all(s["preview_domain"].endswith(f".{settings.BASE_DOMAIN}") for s in suggestions)


@pytest.mark.django_db
def test_suggest_thosma_logistics_prefers_no_suffix_and_compact():
    suggestions = subdomains.suggest_from_company_name("Thosma Logistics Ltd", limit=4)
    subs = [s["subdomain"] for s in suggestions]
    assert subs[:4] == ["thosma-logistics", "thosma", "tll", "thosmalogistics"]


@pytest.mark.django_db
def test_suggest_skips_taken_subdomains():
    Tenant.objects.create(name="Taken", schema_name="acme", schema_status="ready")
    Domain.objects.create(domain=f"acme.{settings.BASE_DOMAIN}", tenant=Tenant.objects.get(schema_name="acme"))

    suggestions = subdomains.suggest_from_company_name("Acme Logistics Ltd")
    assert all(s["subdomain"] != "acme" for s in suggestions)
    assert len(suggestions) >= 1


@pytest.mark.django_db
def test_check_exclude_subdomain_allows_current_tenant_label():
    tenant = Tenant.objects.create(name="Mine", schema_name="my_co", schema_status="ready")
    Domain.objects.create(domain=f"my-workspace.{settings.BASE_DOMAIN}", tenant=tenant, is_primary=True)

    available, reason = subdomains.check("my-workspace", exclude_subdomain="my-workspace")
    assert available is True
    assert reason == ""


@pytest.mark.django_db
def test_suggest_respects_exclude_subdomain():
    tenant = Tenant.objects.create(name="Mine", schema_name="acme_logistics", schema_status="ready")
    Domain.objects.create(domain=f"acme-logistics.{settings.BASE_DOMAIN}", tenant=tenant, is_primary=True)

    suggestions = subdomains.suggest_from_company_name(
        "Acme Logistics Ltd",
        exclude_subdomain="acme-logistics",
    )
    assert any(s["subdomain"] == "acme-logistics" for s in suggestions)


@pytest.mark.django_db
def test_initials_skipped_when_too_short():
    suggestions = subdomains.suggest_from_company_name("AB Co")
    assert all(s["subdomain"] != "ab" for s in suggestions)
