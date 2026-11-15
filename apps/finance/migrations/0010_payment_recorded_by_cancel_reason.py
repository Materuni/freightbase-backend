import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def recorders_from_receipts(apps, schema_editor):
    """Receipt splits already know who recorded them: copy it onto the payment."""
    Payment = apps.get_model("finance", "Payment")
    for payment in Payment.objects.filter(recorded_by__isnull=True, receipt__isnull=False).select_related("receipt"):
        if payment.receipt.recorded_by_id:
            Payment.objects.filter(pk=payment.pk).update(recorded_by_id=payment.receipt.recorded_by_id)


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0009_exchangeratesetting"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="payment",
            name="recorded_by",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="recorded_invoice_payments", to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="payment",
            name="cancel_reason",
            field=models.TextField(blank=True),
        ),
        migrations.RunPython(recorders_from_receipts, migrations.RunPython.noop),
    ]
