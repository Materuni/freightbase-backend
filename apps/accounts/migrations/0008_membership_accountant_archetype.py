from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0007_workspaceinvite"),
    ]

    operations = [
        migrations.AlterField(
            model_name="membership",
            name="archetype",
            field=models.CharField(
                choices=[
                    ("none", "None"),
                    ("hod", "Head of Department"),
                    ("finance", "Head of Finance"),
                    ("cashier", "Cashier"),
                    ("accountant", "Accountant"),
                ],
                default="none",
                max_length=20,
            ),
        ),
    ]
