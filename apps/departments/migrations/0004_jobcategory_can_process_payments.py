from django.db import connection, migrations, models
from django_tenants.utils import get_public_schema_name, schema_context


def seed_finance_jobs_and_attach(apps, schema_editor):
    schema_name = connection.schema_name
    if schema_name == get_public_schema_name():
        return

    Department = apps.get_model("departments", "Department")
    JobCategory = apps.get_model("departments", "JobCategory")
    DepartmentAssignment = apps.get_model("departments", "DepartmentAssignment")
    Tenant = apps.get_model("tenants", "Tenant")
    Membership = apps.get_model("accounts", "Membership")

    from apps.departments.services.catalog_seed import seed_finance_job_titles

    seed_finance_job_titles(Department=Department, JobCategory=JobCategory)

    finance = (
        Department.objects.filter(name="Finance").first()
        or Department.objects.filter(category="finance").first()
    )
    if not finance:
        return

    cashier = JobCategory.objects.filter(department=finance, name="Cashier").first()
    accountant = JobCategory.objects.filter(department=finance, name="Accountant").first()
    if cashier and not cashier.can_process_payments:
        cashier.can_process_payments = True
        cashier.save(update_fields=["can_process_payments"])

    memberships = {}
    tenant = None
    with schema_context(get_public_schema_name()):
        try:
            tenant = Tenant.objects.get(schema_name=schema_name)
        except Tenant.DoesNotExist:
            tenant = None
        if tenant:
            memberships = {
                m.user_id: m.archetype
                for m in Membership.objects.filter(tenant_id=tenant.id)
            }

    accountant_user_ids = []
    for assignment in DepartmentAssignment.objects.all():
        if assignment.job_category_id:
            continue
        archetype = memberships.get(assignment.user_id, "none")
        is_finance_home = assignment.department_id == finance.id
        if archetype == "accountant" and is_finance_home and accountant:
            assignment.job_category_id = accountant.id
            assignment.can_pay = bool(
                accountant.can_process_payments and assignment.seat != "head"
            )
            assignment.save(update_fields=["job_category_id", "can_pay"])
            accountant_user_ids.append(assignment.user_id)
        elif assignment.can_pay and assignment.seat != "head" and is_finance_home and cashier:
            assignment.job_category_id = cashier.id
            assignment.save(update_fields=["job_category_id"])

    if tenant:
        with schema_context(get_public_schema_name()):
            Membership.objects.filter(
                tenant_id=tenant.id, archetype="accountant",
            ).update(archetype="none")


class Migration(migrations.Migration):

    dependencies = [
        ("departments", "0003_department_assignment_seats"),
        ("accounts", "0008_membership_accountant_archetype"),
        ("tenants", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="jobcategory",
            name="can_process_payments",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(seed_finance_jobs_and_attach, migrations.RunPython.noop),
    ]
