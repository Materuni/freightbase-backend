"""Fuel orders saved with the old first status, "requested" (0001_initial; the
demo seeder still wrote it), become "pending" -- the status the model has used
since 0003. A "requested" order showed the raw word on the pages and could not
be approved, because approval only looks for pending orders."""
from django.db import migrations


def requested_to_pending(apps, schema_editor):
    FuelOrder = apps.get_model("fuel", "FuelOrder")
    FuelOrder.objects.filter(order_status="requested").update(order_status="pending")


class Migration(migrations.Migration):
    dependencies = [("fuel", "0008_settlementledgerentry_idempotency_key")]

    operations = [migrations.RunPython(requested_to_pending, migrations.RunPython.noop)]
