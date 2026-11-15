"""Trip references become number/year ("001/2026") instead of "TR2026001".

Existing trips keep their number: TR<year><n> becomes n / year. A trip whose
old reference is in another shape (demo or imported data), or would clash,
takes the next free number of its departure year (or the year it was
created in), oldest first.
"""
import re

from django.db import migrations, models
from django.utils import timezone

_OLD = re.compile(r"^TR(\d{4})(\d+)$")


def split_references(apps, schema_editor):
    Trip = apps.get_model("transportation", "Trip")
    taken = set()
    highest = {}
    leftover = []
    rows = list(Trip._base_manager.order_by("created_at", "id").only("id", "reference", "departure_date", "created_at"))
    for row in rows:
        row.old_reference = row.reference
        match = _OLD.match(row.reference or "")
        key = (int(match.group(1)), int(match.group(2))) if match else None
        if key is None or key[1] < 1 or key in taken:
            leftover.append(row)
            continue
        taken.add(key)
        highest[key[0]] = max(highest.get(key[0], 0), key[1])
        row.trip_year, row.trip_number = key
    for row in leftover:
        if row.departure_date:
            year = row.departure_date.year
        elif row.created_at:
            year = timezone.localtime(row.created_at).year
        else:
            year = timezone.localdate().year
        highest[year] = highest.get(year, 0) + 1
        row.trip_year, row.trip_number = year, highest[year]
    for row in rows:
        Trip._base_manager.filter(pk=row.pk).update(
            trip_year=row.trip_year, trip_number=row.trip_number,
            reference=f"{row.trip_number:03d}/{row.trip_year}",
        )


def restore_references(apps, schema_editor):
    Trip = apps.get_model("transportation", "Trip")
    for row in Trip._base_manager.only("id", "trip_number", "trip_year"):
        Trip._base_manager.filter(pk=row.pk).update(reference=f"TR{row.trip_year}{row.trip_number:03d}")


class Migration(migrations.Migration):

    dependencies = [
        ("transportation", "0008_rename_transportat_trailer_idx_transportat_trailer_7de1f3_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="trip", name="trip_number",
            field=models.PositiveIntegerField(null=True, editable=False),
        ),
        migrations.AddField(
            model_name="trip", name="trip_year",
            field=models.PositiveSmallIntegerField(null=True, editable=False),
        ),
        migrations.RunPython(split_references, restore_references),
        migrations.AlterField(
            model_name="trip", name="trip_number",
            field=models.PositiveIntegerField(editable=False),
        ),
        migrations.AlterField(
            model_name="trip", name="trip_year",
            field=models.PositiveSmallIntegerField(editable=False),
        ),
        migrations.AlterField(
            model_name="trip", name="reference",
            field=models.CharField(max_length=50, unique=True, editable=False),
        ),
        migrations.AddConstraint(
            model_name="trip",
            constraint=models.UniqueConstraint(fields=("trip_year", "trip_number"), name="trip_number_unique_per_year"),
        ),
    ]
