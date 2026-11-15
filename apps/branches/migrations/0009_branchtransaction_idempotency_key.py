from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("branches", "0008_backfill_balance_snapshots")]

    operations = [
        migrations.AddField(
            model_name="branchtransaction",
            name="idempotency_key",
            field=models.CharField(blank=True, editable=False, max_length=64, null=True, unique=True),
        ),
    ]
