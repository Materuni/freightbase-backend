from django.db import migrations, models


def mark_existing_tenants_ready(apps, schema_editor):
    Tenant = apps.get_model("tenants", "Tenant")
    Tenant.objects.all().update(schema_status="ready")


class Migration(migrations.Migration):

    dependencies = [
        ("tenants", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="tenant",
            name="schema_status",
            field=models.CharField(
                choices=[("pending", "Pending"), ("ready", "Ready"), ("failed", "Failed")],
                default="pending",
                max_length=10,
            ),
        ),
        migrations.RunPython(mark_existing_tenants_ready, migrations.RunPython.noop),
    ]
