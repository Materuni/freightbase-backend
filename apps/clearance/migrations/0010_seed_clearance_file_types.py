from django.db import migrations


def seed_file_type_catalog(apps, schema_editor):
    from apps.clearance.services.catalog_seed import seed_clearance_file_type_catalog

    seed_clearance_file_type_catalog(
        ClearanceFileType=apps.get_model("clearance", "ClearanceFileType"),
        ClearanceSubFileType=apps.get_model("clearance", "ClearanceSubFileType"),
    )


class Migration(migrations.Migration):

    dependencies = [
        ("clearance", "0009_clearancefiletype_routing_flags"),
    ]

    operations = [
        migrations.RunPython(seed_file_type_catalog, migrations.RunPython.noop),
    ]
