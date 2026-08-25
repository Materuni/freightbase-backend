from django.db import migrations, models
import django.db.models.deletion
import uuid


def copy_notifications(apps, schema_editor):
    Old = apps.get_model("notifications", "Notification")
    New = apps.get_model("notifications", "NotificationMessage")
    Delivery = apps.get_model("notifications", "NotificationDelivery")
    for row in Old.objects.all():
        msg = New.objects.create(
            id=row.id,
            created_at=row.created_at,
            updated_at=row.updated_at,
            recipient_id=row.recipient_id,
            notification_type="general",
            title=row.title,
            body=row.body,
            level=row.level,
            link=row.link,
            read_at=row.read_at,
        )
        Delivery.objects.create(
            message=msg,
            channel="in_app",
            status="sent",
            sent_at=row.created_at,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("notifications", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="NotificationMessage",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("notification_type", models.CharField(default="general", max_length=30)),
                ("title", models.CharField(max_length=200)),
                ("body", models.CharField(blank=True, max_length=500)),
                ("level", models.CharField(choices=[("info", "Info"), ("success", "Success"), ("warning", "Warning")], default="info", max_length=10)),
                ("link", models.CharField(blank=True, max_length=200)),
                ("read_at", models.DateTimeField(blank=True, null=True)),
                ("recipient", models.ForeignKey(db_constraint=False, on_delete=django.db.models.deletion.CASCADE, related_name="notification_messages", to="accounts.user")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="NotificationDelivery",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("channel", models.CharField(choices=[("in_app", "In-app"), ("email", "Email"), ("sms", "SMS")], max_length=10)),
                ("status", models.CharField(choices=[("queued", "Queued"), ("sent", "Sent"), ("failed", "Failed"), ("skipped", "Skipped")], default="queued", max_length=10)),
                ("error_message", models.TextField(blank=True)),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("message", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="deliveries", to="notifications.notificationmessage")),
            ],
        ),
        migrations.RunPython(copy_notifications, migrations.RunPython.noop),
        migrations.DeleteModel(name="Notification"),
        migrations.AddIndex(
            model_name="notificationmessage",
            index=models.Index(fields=["recipient", "read_at"], name="notificatio_recipie_idx"),
        ),
    ]
