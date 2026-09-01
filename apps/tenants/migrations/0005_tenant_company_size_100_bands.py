from django.db import migrations, models


def remap_company_size_bands(apps, schema_editor):
    Tenant = apps.get_model("tenants", "Tenant")
    Tenant.objects.filter(company_size="51-200").update(company_size="51-100")
    Tenant.objects.filter(company_size="201+").update(company_size="100+")


def unremap_company_size_bands(apps, schema_editor):
    Tenant = apps.get_model("tenants", "Tenant")
    Tenant.objects.filter(company_size="51-100").update(company_size="51-200")
    Tenant.objects.filter(company_size="100+").update(company_size="201+")


class Migration(migrations.Migration):
    dependencies = [
        ("tenants", "0004_tenant_company_size_bands"),
    ]

    operations = [
        migrations.RunPython(remap_company_size_bands, unremap_company_size_bands),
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
                    ("51-100", "51–100 employees"),
                    ("100+", "100+ employees"),
                ],
                default="",
                max_length=10,
            ),
        ),
    ]
