import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("tenants", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PlatformAuditLog",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("actor_role", models.CharField(blank=True, max_length=20)),
                ("action", models.CharField(db_index=True, max_length=50)),
                ("summary", models.CharField(max_length=255)),
                ("details", models.JSONField(blank=True, default=dict)),
                ("actor", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL,
                                            related_name="platform_actions", to=settings.AUTH_USER_MODEL)),
                ("tenant", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                             related_name="platform_actions", to="tenants.tenant")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="PlatformPayment",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14)),
                ("currency", models.CharField(default="TZS", max_length=3)),
                ("method", models.CharField(choices=[("bank_transfer", "Bank transfer"), ("mobile_money", "Mobile money"),
                                                     ("card", "Card"), ("cash", "Cash"), ("other", "Other")],
                                            default="bank_transfer", max_length=20)),
                ("reference", models.CharField(blank=True, help_text="Bank reference or receipt number", max_length=120)),
                ("paid_on", models.DateField()),
                ("months", models.PositiveSmallIntegerField(default=1, help_text="Subscription months this payment covers")),
                ("period_start", models.DateField(blank=True, null=True)),
                ("period_end", models.DateField(blank=True, null=True)),
                ("provider", models.CharField(choices=[("manual", "Recorded by hand")], default="manual", max_length=30)),
                ("provider_reference", models.CharField(blank=True, max_length=120)),
                ("status", models.CharField(choices=[("confirmed", "Confirmed"), ("void", "Voided")], default="confirmed",
                                            max_length=10)),
                ("notes", models.TextField(blank=True)),
                ("recorded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                  related_name="platform_payments_recorded", to=settings.AUTH_USER_MODEL)),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                             related_name="platform_payments", to="tenants.tenant")),
            ],
            options={"ordering": ["-paid_on", "-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="platformpayment",
            constraint=models.UniqueConstraint(
                condition=models.Q(("provider_reference", ""), _negated=True),
                fields=("provider", "provider_reference"),
                name="unique_platform_payment_provider_reference",
            ),
        ),
    ]
