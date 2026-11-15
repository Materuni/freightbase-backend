"""Manage statuses: grouped by name, switched off not deleted, shared across desks."""
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.clearance.models import ClearanceStatusCatalog
from apps.clearance.tests.test_clearance_ops_parity import make_tenant, make_user
from apps.clearance.views.clearance_operational_status import ClearanceStatusManageView, ClearanceStatusSwitchView

pytestmark = pytest.mark.django_db


def _call(view, method, user, tenant, data=None):
    req = getattr(APIRequestFactory(), method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return view.as_view()(req)


def test_create_shared_status_rename_and_switch_off():
    tenant = make_tenant("t_clr_status_manage")
    with schema_context(tenant.schema_name):
        owner = make_user("st_owner", tenant, role="owner")
        resp = _call(ClearanceStatusManageView, "post", owner, tenant,
                     {"name": "Awaiting  Release", "departments": ["Declaration", "Operation"]})
        assert resp.status_code == 201, resp.data
        assert resp.data["departments"] == ["Declaration", "Operation"]
        assert ClearanceStatusCatalog.objects.filter(name="Awaiting Release").count() == 2

        # Duplicate name refused
        dup = _call(ClearanceStatusManageView, "post", owner, tenant, {"name": "awaiting release", "departments": ["Finance"]})
        assert dup.status_code == 400

        # Rename and drop Operation: its row is switched off, not deleted
        resp = _call(ClearanceStatusManageView, "patch", owner, tenant,
                     {"original_name": "Awaiting Release", "name": "Awaiting release order", "departments": ["Declaration"]})
        assert resp.status_code == 200, resp.data
        assert resp.data["departments"] == ["Declaration"]
        assert resp.data["switched_off_departments"] == ["Operation"]
        assert ClearanceStatusCatalog.all_objects.filter(name="Awaiting release order").count() == 2
        assert ClearanceStatusCatalog.internal.filter(name="Awaiting release order").count() == 1

        # Switch off entirely, then back on
        off = _call(ClearanceStatusSwitchView, "post", owner, tenant, {"name": "Awaiting release order", "on": False})
        assert off.status_code == 200 and off.data["active"] is False
        assert not ClearanceStatusCatalog.internal.filter(name="Awaiting release order").exists()
        on = _call(ClearanceStatusSwitchView, "post", owner, tenant, {"name": "Awaiting release order", "on": True})
        assert on.data["active"] is True


def test_staff_can_read_but_not_change():
    tenant = make_tenant("t_clr_status_staff")
    with schema_context(tenant.schema_name):
        staff = make_user("st_staff", tenant, department_category="declaration")
        assert _call(ClearanceStatusManageView, "get", staff, tenant).status_code == 200
        assert _call(ClearanceStatusManageView, "post", staff, tenant,
                     {"name": "X", "departments": ["Finance"]}).status_code == 403
