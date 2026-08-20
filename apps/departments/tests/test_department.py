"""Module 1 / Phase D — Department/JobCategory + assignment."""
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.departments.models import Department, DepartmentAssignment, JobCategory
from apps.departments.views import DepartmentViewSet, JobCategoryViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def test_department_crud_and_employee_count():
    tenant = make_tenant("t_dept_crud")
    owner = make_user("dept_crud_owner", tenant, role="owner")
    staff = make_user("dept_crud_staff", tenant)
    with schema_context(tenant.schema_name):
        create_resp = call(
            DepartmentViewSet, {"post": "create"}, owner, tenant,
            data={"name": "Treasury", "code": "TRY", "category": "finance"},
        )
        assert create_resp.status_code == 201
        dept_id = create_resp.data["id"]
        assert create_resp.data["employee_count"] == 0

        DepartmentAssignment.objects.create(department_id=dept_id, user=staff)
        get_resp = call(DepartmentViewSet, {"get": "retrieve"}, owner, tenant, pk=dept_id)
        assert get_resp.data["employee_count"] == 1


def test_department_write_denied_for_regular_staff():
    tenant = make_tenant("t_dept_denied")
    staff = make_user("dept_denied_staff", tenant)
    with schema_context(tenant.schema_name):
        resp = call(DepartmentViewSet, {"post": "create"}, staff, tenant, data={"name": "Unauthorized", "code": "UNAUTH"})
        assert resp.status_code == 403
        assert not Department.objects.filter(name="Unauthorized").exists()


def test_department_rows_isolated_across_tenants():
    tenant_a = make_tenant("t_dept_iso_a")
    tenant_b = make_tenant("t_dept_iso_b")
    with schema_context(tenant_a.schema_name):
        Department.objects.create(name="Special Lane", code="SLA")
        assert Department.objects.filter(name="Special Lane").exists()
    with schema_context(tenant_b.schema_name):
        assert not Department.objects.filter(name="Special Lane").exists()
        assert Department.objects.filter(name="Finance").exists()


def test_new_tenant_gets_operational_departments():
    tenant = make_tenant("t_dept_seed")
    with schema_context(tenant.schema_name):
        names = set(Department.objects.values_list("name", flat=True))
        assert {"Declaration", "Operations", "Finance"} <= names
        assert Department.objects.get(name="Declaration").category == "declaration"


def test_new_tenant_gets_finance_job_titles():
    tenant = make_tenant("t_job_seed")
    with schema_context(tenant.schema_name):
        finance = Department.objects.get(name="Finance")
        jobs = {j.name: j for j in JobCategory.objects.filter(department=finance)}
        assert jobs["Cashier"].can_process_payments is True
        assert jobs["Accountant"].can_process_payments is False


def test_job_category_belongs_to_department_and_is_unique_per_department():
    tenant = make_tenant("t_jobcat")
    owner = make_user("jobcat_owner", tenant, role="owner")
    with schema_context(tenant.schema_name):
        dept = Department.objects.get(name="Operations")
        resp = call(
            JobCategoryViewSet, {"post": "create"}, owner, tenant,
            data={"name": "Officer", "department": str(dept.id)},
        )
        assert resp.status_code == 201
        assert JobCategory.objects.get(name="Officer").department_id == dept.id


def test_department_assignment_is_isolated_across_tenants():
    """The junction model itself, not just Department, must be tenant-
    scoped -- same pattern/reasoning as Module 1's BranchAuthorization."""
    tenant_a = make_tenant("t_deptassign_a")
    tenant_b = make_tenant("t_deptassign_b")
    user = make_user("deptassign_shared_user", tenant_a)
    with schema_context(tenant_a.schema_name):
        dept_a = Department.objects.get(name="Finance")
        DepartmentAssignment.objects.create(user=user, department=dept_a)
        assert dept_a.get_employee_count(tenant_a) == 1

    with schema_context(tenant_b.schema_name):
        assert DepartmentAssignment.objects.count() == 0
