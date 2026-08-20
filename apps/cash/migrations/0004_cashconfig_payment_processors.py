from django.db import migrations, models

from apps.cash.models.system_config import default_payment_processor_roles


class Migration(migrations.Migration):

    dependencies = [
        ("cash", "0003_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="cashsystemconfiguration",
            name="payment_processor_roles",
            field=models.JSONField(default=default_payment_processor_roles),
        ),
        migrations.AlterField(
            model_name="cashsystemconfiguration",
            name="first_level_approver_role",
            field=models.CharField(
                choices=[
                    ("owner", "Owner"),
                    ("hod", "Any Head of Department"),
                    ("finance", "Head of Finance"),
                ],
                default="hod",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="cashsystemconfiguration",
            name="second_level_approver_role",
            field=models.CharField(
                choices=[
                    ("owner", "Owner"),
                    ("hod", "Any Head of Department"),
                    ("finance", "Head of Finance"),
                ],
                default="finance",
                max_length=20,
            ),
        ),
    ]
