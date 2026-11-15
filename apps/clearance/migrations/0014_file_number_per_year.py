"""Clearance file numbers become number + year ("406/2026") instead of one
"CF-2026-0406" string.

Existing files keep their number: CF-<year>-<n> becomes n / year. A file
whose old number is in another shape (demo or imported data), or would clash,
takes the next free number of the year it was created in, oldest first.
"""
import re

from django.db import migrations, models
from django.utils import timezone

_OLD = re.compile(r"^CF-(\d{4})-(\d+)$")


def split_numbers(apps, schema_editor):
    ClearanceFile = apps.get_model("clearance", "ClearanceFile")
    taken = set()
    highest = {}
    leftover = []
    rows = list(ClearanceFile._base_manager.order_by("created_at", "id").only("id", "file_number", "created_at"))
    for row in rows:
        match = _OLD.match(row.file_number or "")
        key = (int(match.group(1)), int(match.group(2))) if match else None
        if key is None or key[1] < 1 or key in taken:
            leftover.append(row)
            continue
        taken.add(key)
        highest[key[0]] = max(highest.get(key[0], 0), key[1])
        row.file_year, row.file_seq = key
    for row in leftover:
        year = timezone.localtime(row.created_at).year if row.created_at else timezone.localdate().year
        highest[year] = highest.get(year, 0) + 1
        row.file_year, row.file_seq = year, highest[year]
    for row in rows:
        ClearanceFile._base_manager.filter(pk=row.pk).update(
            file_year=row.file_year, file_seq=row.file_seq, file_ref=f"{row.file_seq}/{row.file_year}",
        )


def restore_strings(apps, schema_editor):
    ClearanceFile = apps.get_model("clearance", "ClearanceFile")
    for row in ClearanceFile._base_manager.only("id", "file_seq", "file_year"):
        ClearanceFile._base_manager.filter(pk=row.pk).update(
            file_number=f"CF-{row.file_year}-{row.file_seq:04d}",
        )


class Migration(migrations.Migration):

    dependencies = [
        ("clearance", "0013_seed_thosma_status_catalog"),
    ]

    operations = [
        migrations.AddField(
            model_name="clearancefile", name="file_seq",
            field=models.PositiveIntegerField(null=True, editable=False),
        ),
        migrations.AddField(
            model_name="clearancefile", name="file_year",
            field=models.PositiveSmallIntegerField(null=True, editable=False),
        ),
        migrations.AddField(
            model_name="clearancefile", name="file_ref",
            field=models.CharField(max_length=20, default="", editable=False),
            preserve_default=False,
        ),
        # The old string stays (nullable, no longer unique) until the numbers
        # are copied across, so the step can be undone.
        migrations.AlterField(
            model_name="clearancefile", name="file_number",
            field=models.CharField(max_length=50, null=True, editable=False),
        ),
        migrations.RunPython(split_numbers, restore_strings),
        migrations.RemoveField(model_name="clearancefile", name="file_number"),
        migrations.RenameField(model_name="clearancefile", old_name="file_seq", new_name="file_number"),
        migrations.AlterField(
            model_name="clearancefile", name="file_number",
            field=models.PositiveIntegerField(editable=False),
        ),
        migrations.AlterField(
            model_name="clearancefile", name="file_year",
            field=models.PositiveSmallIntegerField(editable=False),
        ),
        migrations.AlterField(
            model_name="clearancefile", name="file_ref",
            field=models.CharField(max_length=20, db_index=True, editable=False),
        ),
        migrations.AddConstraint(
            model_name="clearancefile",
            constraint=models.UniqueConstraint(
                fields=("file_year", "file_number"), name="clearance_file_number_unique_per_year",
            ),
        ),
    ]
