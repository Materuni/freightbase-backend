from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("fuel", "0007_truckfueltransaction_affects_balance_and_more")]

    operations = [
        migrations.AddField(
            model_name="settlementledgerentry",
            name="idempotency_key",
            field=models.CharField(blank=True, editable=False, max_length=64, null=True, unique=True),
        ),
    ]
