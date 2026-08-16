import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("clearance", "0007_clearancestatuscatalog_operational_events"),
        ("departments", "0001_initial"),
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="FileTransfer",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("transfer_type", models.CharField(
                    choices=[
                        ("Sent", "Sent"), ("Received", "Received"), ("Submitted", "Submitted"),
                        ("Rejected", "Rejected"), ("Reassigned", "Reassigned"),
                    ],
                    default="Sent", max_length=20,
                )),
                ("description", models.TextField(blank=True)),
                ("file", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transfers", to="clearance.clearancefile")),
                ("from_user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="clearance_transfers_sent", to="accounts.user")),
                ("to_user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="clearance_transfers_received", to="accounts.user")),
                ("from_department", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="clearance_transfers_from", to="departments.department")),
                ("to_department", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="clearance_transfers_to", to="departments.department")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
