from django.db import migrations, models


def copy_finance_payer_flag(apps, schema_editor):
    Config = apps.get_model("cash", "CashSystemConfiguration")
    for row in Config.objects.all():
        roles = row.payment_processor_roles or []
        row.head_of_finance_can_pay = ("finance" in roles) if roles else True
        row.save(update_fields=["head_of_finance_can_pay"])


class Migration(migrations.Migration):

    dependencies = [
        ("cash", "0004_cashconfig_payment_processors"),
    ]

    operations = [
        migrations.AddField(
            model_name="cashsystemconfiguration",
            name="head_of_finance_can_pay",
            field=models.BooleanField(default=True),
        ),
        migrations.RunPython(copy_finance_payer_flag, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="cashsystemconfiguration",
            name="payment_processor_roles",
        ),
    ]
