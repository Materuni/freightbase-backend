"""File references are padded to three digits, like trip numbers:
"7/2026" becomes "007/2026". The number itself (file_number) is unchanged."""
from django.db import migrations


def _rewrite(apps, template):
    ClearanceFile = apps.get_model("clearance", "ClearanceFile")
    for row in ClearanceFile._base_manager.only("id", "file_number", "file_year"):
        ClearanceFile._base_manager.filter(pk=row.pk).update(
            file_ref=template.format(n=row.file_number, y=row.file_year),
        )


def pad(apps, schema_editor):
    _rewrite(apps, "{n:03d}/{y}")


def unpad(apps, schema_editor):
    _rewrite(apps, "{n}/{y}")


class Migration(migrations.Migration):

    dependencies = [
        ("clearance", "0014_file_number_per_year"),
    ]

    operations = [
        migrations.RunPython(pad, unpad),
    ]
