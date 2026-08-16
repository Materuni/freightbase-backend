from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("transportation", "0005_trip_auto_reference_go_return"),
    ]

    operations = [
        migrations.AddField(
            model_name="trip",
            name="quotation_mode",
            field=models.CharField(
                choices=[("manual", "Manual"), ("auto", "Auto")],
                default="manual",
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="trip",
            name="total_quotation",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="Total trip quotation when quotation_mode is auto (split equally across trucks).",
                max_digits=14,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="trip",
            name="advance_payment_percentage",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="Optional advance payment percentage (0–100).",
                max_digits=5,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="truckassignment",
            name="cargo_type",
            field=models.CharField(
                choices=[("loose", "Loose"), ("container", "Container")],
                default="loose",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="truckassignment",
            name="cargo_weight",
            field=models.DecimalField(
                blank=True,
                decimal_places=3,
                help_text="Cargo weight in tonnes (loose cargo).",
                max_digits=10,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="truckassignment",
            name="rate_per_tonne",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="Rate per tonne for loose cargo quotation calculation.",
                max_digits=14,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="truckassignment",
            name="cargo_description",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="truckassignment",
            name="container_type",
            field=models.CharField(
                blank=True,
                choices=[
                    ("20ft", "20ft"),
                    ("40ft", "40ft"),
                    ("20ft_hc", "20ft High Cube"),
                    ("40ft_hc", "40ft High Cube"),
                ],
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="truckassignment",
            name="container_number",
            field=models.CharField(blank=True, max_length=50),
        ),
        migrations.AddField(
            model_name="truckassignment",
            name="special_instructions",
            field=models.TextField(blank=True),
        ),
    ]
