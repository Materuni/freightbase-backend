from django.db import migrations


def seed_departments(apps, schema_editor):
    from apps.departments.services.catalog_seed import seed_operational_departments

    seed_operational_departments(Department=apps.get_model("departments", "Department"))


class Migration(migrations.Migration):

    dependencies = [
        ("departments", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_departments, migrations.RunPython.noop),
    ]
