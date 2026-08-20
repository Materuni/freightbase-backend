from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0008_membership_accountant_archetype"),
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
                ],
                default="none",
                max_length=20,
            ),
        ),
    ]
