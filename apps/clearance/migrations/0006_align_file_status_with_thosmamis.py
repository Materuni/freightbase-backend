from django.db import migrations, models


LEGACY_TO_THOSMAMIS = {
    "opened": "Opened",
    "assigned": "Assigned",
    "submitted": "Submitted",
    "pending": "Pending",
    "under_finance": "Pending_under_finance",
    "closed": "Closed",
}


def migrate_file_status_values(apps, schema_editor):
    ClearanceFile = apps.get_model("clearance", "ClearanceFile")
    for row in ClearanceFile.objects.all().only("id", "file_status"):
        new_value = LEGACY_TO_THOSMAMIS.get(row.file_status, row.file_status)
        if new_value != row.file_status:
            ClearanceFile.objects.filter(pk=row.pk).update(file_status=new_value)


class Migration(migrations.Migration):

    dependencies = [
        ("clearance", "0005_clearancefile_description"),
    ]

    operations = [
        migrations.AlterField(
            model_name="clearancefile",
            name="file_status",
            field=models.CharField(
                choices=[
                    ("opened", "Opened"),
                    ("assigned", "Assigned"),
                    ("submitted", "Submitted"),
                    ("pending", "Pending"),
                    ("under_finance", "Under Finance"),
                    ("closed", "Closed"),
                ],
                default="opened",
                max_length=30,
            ),
        ),
        migrations.RunPython(migrate_file_status_values, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="clearancefile",
            name="file_status",
            field=models.CharField(
                choices=[
                    ("Opened", "Opened"),
                    ("Not Assigned", "Not Assigned"),
                    ("Sent", "Sent"),
                    ("Assigned", "Assigned"),
                    ("Submitted", "Submitted"),
                    ("Pending", "Pending"),
                    ("Pending_under_finance", "Pending under Finance"),
                    ("Pending_under_md", "Pending under MD"),
                    ("Closed", "Closed"),
                    ("Delete", "Delete"),
                ],
                default="Opened",
                max_length=30,
            ),
        ),
    ]
