from django.db import migrations, models


def remap_legacy_company_size(apps, schema_editor):
    Tenant = apps.get_model("tenants", "Tenant")
    Tenant.objects.filter(company_size="11-50").update(company_size="26-50")


class Migration(migrations.Migration):

    dependencies = [
        ("tenants", "0003_tenant_company_size"),
    ]

    operations = [
        migrations.RunPython(remap_legacy_company_size, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="tenant",
            name="company_size",
            field=models.CharField(
                blank=True,
                choices=[
                    ("", "Not specified"),
                    ("1-10", "1–10 employees"),
                    ("11-25", "11–25 employees"),
                    ("26-50", "26–50 employees"),
                    ("51-200", "51–200 employees"),
                    ("201+", "201+ employees"),
                ],
                default="",
                max_length=10,
            ),
        ),
    ]
