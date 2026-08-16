from django.db import migrations, models


def map_direction_values(apps, schema_editor):
    Trip = apps.get_model("transportation", "Trip")
    Trip.objects.filter(direction="import").update(direction="go")
    Trip.objects.filter(direction="export").update(direction="return")
    Trip.objects.filter(direction="domestic").update(direction="go")


class Migration(migrations.Migration):

    dependencies = [
        ("transportation", "0004_trip_special_instructions"),
    ]

    operations = [
        migrations.AddField(
            model_name="trip",
            name="description",
            field=models.TextField(blank=True, help_text="General trip description."),
        ),
        migrations.RunPython(map_direction_values, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="trip",
            name="direction",
            field=models.CharField(
                choices=[("go", "Go"), ("return", "Return")],
                default="go",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="trip",
            name="origin",
            field=models.CharField(blank=True, max_length=150),
        ),
        migrations.AlterField(
            model_name="trip",
            name="reference",
            field=models.CharField(blank=True, max_length=50, unique=True),
        ),
    ]
