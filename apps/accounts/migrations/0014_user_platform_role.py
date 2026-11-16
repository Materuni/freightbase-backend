from django.db import migrations, models


class Migration(migrations.Migration):
    """Platform console access: who may sign in at console.<domain> and as what."""

    dependencies = [
        ("accounts", "0013_user_unique_verified_phone"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="platform_role",
            field=models.CharField(
                blank=True, default="", max_length=20,
                choices=[("founder", "Founder"), ("finance", "Finance"), ("sales", "Sales"), ("support", "Support")],
            ),
        ),
    ]
