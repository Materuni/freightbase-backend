from django.db import migrations, models
import uuid


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0010_user_phone_verified_at"),
    ]

    operations = [
        migrations.CreateModel(
            name="OTPCode",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("phone", models.CharField(max_length=20)),
                ("code_hash", models.CharField(max_length=128)),
                ("purpose", models.CharField(choices=[("registration", "Registration")], default="registration", max_length=20)),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("expires_at", models.DateTimeField()),
                ("consumed_at", models.DateTimeField(blank=True, null=True)),
                ("channel", models.CharField(choices=[("sms", "SMS")], default="sms", max_length=10)),
            ],
            options={
                "abstract": False,
            },
        ),
    ]
