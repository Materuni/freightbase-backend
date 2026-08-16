from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("clearance", "0004_clearancefilecreationdocument"),
    ]

    operations = [
        migrations.AddField(
            model_name="clearancefile",
            name="description",
            field=models.TextField(blank=True),
        ),
    ]
