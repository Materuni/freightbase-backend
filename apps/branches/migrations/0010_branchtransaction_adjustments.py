from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("branches", "0009_branchtransaction_idempotency_key")]

    operations = [
        migrations.AlterField(
            model_name="branchtransaction",
            name="transaction_type",
            field=models.CharField(choices=[
                ("deposit", "Deposit"), ("transfer_out", "Transfer Out"), ("transfer_in", "Transfer In"),
                ("expense", "Expense"), ("external_payment", "External Payment"), ("reversal", "Reversal"),
                ("adjustment_in", "Adjustment Up"), ("adjustment_out", "Adjustment Down"),
            ], max_length=20),
        ),
    ]
