import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


STATUS_CATALOG_SEED = [
    ("Declaration", "ASSESSMENT ISSUED"),
    ("Declaration", "ASSESSMENT ISSUED REJECTED"),
    ("Declaration", "RELEASED"),
    ("Declaration", "REGISTRATION CARD DELIVERED"),
    ("Operation", "RELEASED"),
    ("Operation", "DELIVERED"),
    ("Operation", "REGISTRATION CARD DELIVERED"),
    ("Secretary", "DOCUMENTS RECEIVED"),
    ("Secretary", "PENDING DOCUMENTS"),
    ("Finance", "PENDING"),
    ("Finance", "APPROVED"),
    ("Finance", "REJECTED"),
]


def seed_status_catalog(apps, schema_editor):
    ClearanceStatusCatalog = apps.get_model("clearance", "ClearanceStatusCatalog")
    for department_type, name in STATUS_CATALOG_SEED:
        ClearanceStatusCatalog.objects.get_or_create(
            name=name,
            department_type=department_type,
            defaults={"status": "active"},
        )


class Migration(migrations.Migration):

    dependencies = [
        ("clearance", "0006_align_file_status_with_thosmamis"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ClearanceStatusCatalog",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("active", "Active"), ("suspended", "Suspended"), ("archived", "Archived"), ("deleted", "Deleted")], db_index=True, default="active", max_length=20)),
                ("status_changed_at", models.DateTimeField(blank=True, null=True)),
                ("deleted_at", models.DateTimeField(blank=True, null=True)),
                ("name", models.CharField(max_length=100)),
                ("department_type", models.CharField(choices=[("Secretary", "Secretary"), ("Declaration", "Declaration"), ("Operation", "Operation"), ("Finance", "Finance")], max_length=30)),
                ("status_changed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="%(app_label)s_%(class)s_status_changes", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["department_type", "name"],
                "unique_together": {("name", "department_type")},
            },
        ),
        migrations.CreateModel(
            name="ClearanceOperationalStatusEvent",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("rejection_notes", models.TextField(blank=True)),
                ("changed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("file", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="operational_status_events", to="clearance.clearancefile")),
                ("status", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="events", to="clearance.clearancestatuscatalog")),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.RunPython(seed_status_catalog, migrations.RunPython.noop),
    ]
