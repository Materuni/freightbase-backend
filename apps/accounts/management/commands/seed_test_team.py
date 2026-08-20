from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_tenants.utils import schema_context

SAMPLE_PASSWORD = "TestPass123!"
EMAIL_DOMAIN = "freightbase.test"


class Command(BaseCommand):
    help = (
        "Create 1 HOD + 2 staff users per department on the workspace owned by "
        "--owner-email (for local testing)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--owner-email", required=True)
        parser.add_argument(
            "--schema",
            default="",
            help="Tenant schema_name if the owner belongs to more than one workspace.",
        )

    def handle(self, *args, **options):
        from apps.accounts.models import Membership, User

        owner_email = options["owner_email"].strip()
        owner = User.objects.filter(email__iexact=owner_email).first()
        if owner is None:
            raise CommandError(f"No user with email {owner_email}.")

        memberships = list(
            Membership.objects.filter(user=owner, role="owner", status="active").select_related("tenant")
        )
        if not memberships:
            raise CommandError(f"{owner_email} is not an active owner of any workspace.")

        if options["schema"]:
            membership = next((m for m in memberships if m.tenant.schema_name == options["schema"]), None)
            if membership is None:
                raise CommandError(f"{owner_email} is not an owner of schema '{options['schema']}'.")
        elif len(memberships) == 1:
            membership = memberships[0]
        else:
            names = ", ".join(f"{m.tenant.schema_name} ({m.tenant.name})" for m in memberships)
            raise CommandError(f"Owner belongs to multiple workspaces; pass --schema. Choices: {names}")

        tenant = membership.tenant
        self._ensure_seat_room(tenant)

        with schema_context(tenant.schema_name):
            rows = self._seed(tenant)

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {len(rows)} test users on '{tenant.name}' ({tenant.schema_name}). "
            f"Shared password: {SAMPLE_PASSWORD}"
        ))
        self.stdout.write("email\tpassword\tdepartment\tseat\taccess\tarchetype")
        for row in rows:
            self.stdout.write(
                f"{row['email']}\t{SAMPLE_PASSWORD}\t{row['department']}\t{row['seat']}\t{row['role']}\t{row['archetype']}"
            )

    def _ensure_seat_room(self, tenant):
        from apps.billing.models import Plan, Subscription
        sub = Subscription.objects.filter(tenant=tenant).select_related("plan").first()
        if sub is None:
            return
        enterprise = Plan.objects.filter(code="enterprise").first()
        if enterprise and sub.plan_id != enterprise.id:
            sub.plan = enterprise
            sub.save(update_fields=["plan"])
            self.stdout.write(self.style.WARNING(
                f"Moved {tenant.schema_name} onto the Enterprise plan so sample users fit under the seat cap."
            ))

    def _seed(self, tenant):
        from apps.accounts.models import Membership, User
        from apps.accounts.serializers.team import apply_department_assignment
        from apps.accounts.utils import username_from_email
        from apps.departments.models import Department, JobCategory

        departments = list(Department.objects.filter(status="active").order_by("name"))
        if not departments:
            raise CommandError(f"Tenant '{tenant.schema_name}' has no active departments.")

        slug = tenant.schema_name.replace("_", "-")
        created = []
        with transaction.atomic():
            for dept in departments:
                code = (dept.code or dept.name).lower().replace(" ", "")
                seats = [
                    ("hod", "head", "Head", False),
                    ("staff1", "staff", "Staff One", dept.category == "finance"),
                    ("staff2", "staff", "Staff Two", False),
                ]
                for key, seat, last_name, can_pay in seats:
                    email = f"{slug}.{code}.{key}@{EMAIL_DOMAIN}"
                    user = User.objects.filter(email__iexact=email).first()
                    if user is None:
                        user = User(
                            username=username_from_email(email),
                            email=email,
                            first_name=dept.name,
                            last_name=last_name,
                        )
                        user.set_password(SAMPLE_PASSWORD)
                        user.save()
                    membership, _ = Membership.objects.get_or_create(
                        user=user, tenant=tenant,
                        defaults={"role": "staff", "status": "active"},
                    )
                    if membership.status != "active":
                        membership.status = "active"
                        membership.save(update_fields=["status"])
                    job = None
                    if can_pay:
                        job = JobCategory.objects.filter(department=dept, name="Cashier").first()
                    apply_department_assignment(
                        user, dept, job, seat=seat, can_pay=can_pay, tenant=tenant,
                    )
                    membership.refresh_from_db()
                    created.append({
                        "email": user.email,
                        "department": dept.name,
                        "seat": "Head" if seat == "head" else "Staff",
                        "role": membership.role,
                        "archetype": membership.archetype,
                    })
        return created
