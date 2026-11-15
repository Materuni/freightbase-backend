from django.db import migrations, models


class Migration(migrations.Migration):
    """When the vessel actually arrived (Thosmamis vessel_arrived_on). The
    expected arrival stays in opened_date, which the ETA filter already reads."""

    dependencies = [
        ("clearance", "0016_clearancefile_created_by_updated_by"),
    ]

    operations = [
        migrations.AddField(
            model_name="clearancefile",
            name="vessel_arrived_on",
            field=models.DateField(blank=True, null=True),
        ),
    ]
