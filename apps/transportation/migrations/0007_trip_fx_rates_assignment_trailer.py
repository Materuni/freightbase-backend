from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("transportation", "0006_trip_quotation_mode_assignment_cargo"),
    ]

    operations = [
        migrations.AddField(
            model_name="trip",
            name="fx_rates",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text=(
                    "Multipliers to trip currency: amount_in_currency * rate = amount_in_trip_currency. "
                    "Example for USD trips: {'USD': 1.0, 'TZS': 0.0004} (1 USD = 2500 TZS)."
                ),
            ),
        ),
        migrations.AddField(
            model_name="trip",
            name="fx_rates_updated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="trip",
            name="fx_rates_updated_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="trip_fx_rates_updated",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="truckassignment",
            name="trailer",
            field=models.ForeignKey(
                blank=True,
                help_text="Optional trailer paired with the horse to form the truck unit.",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="trailer_trip_assignments",
                to="fleet.vehicle",
            ),
        ),
        migrations.AddIndex(
            model_name="truckassignment",
            index=models.Index(fields=["trailer"], name="transportat_trailer_idx"),
        ),
    ]
