from django.db import migrations, models


def seed_status_catalog(apps, schema_editor):
    from apps.clearance.services.catalog_seed import seed_clearance_status_catalog

    seed_clearance_status_catalog(
        ClearanceStatusCatalog=apps.get_model("clearance", "ClearanceStatusCatalog"),
    )


class Migration(migrations.Migration):

    dependencies = [
        ("clearance", "0012_seed_thosma_production_catalog"),
    ]

    operations = [
        migrations.AddField(
            model_name="clearancestatuscatalog",
            name="sort_order",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AlterModelOptions(
            name="clearancestatuscatalog",
            options={"ordering": ["department_type", "sort_order", "name"]},
        ),
        migrations.RunPython(seed_status_catalog, migrations.RunPython.noop),
    ]
