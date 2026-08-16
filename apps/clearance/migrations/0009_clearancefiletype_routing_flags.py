from django.db import migrations, models


def seed_exbond_routing(apps, schema_editor):
    ClearanceFileType = apps.get_model("clearance", "ClearanceFileType")
    for name in ("Ex-bond", "Exbond", "Reexport", "Re-export"):
        ClearanceFileType.objects.filter(name__iexact=name).update(
            skip_operations_stage=True,
            direct_to_finance_from_declaration=True,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("clearance", "0008_filetransfer"),
    ]

    operations = [
        migrations.AddField(
            model_name="clearancefiletype",
            name="skip_operations_stage",
            field=models.BooleanField(
                default=False,
                help_text="If true, Declaration HOD routes directly to Finance (Operations is skipped).",
            ),
        ),
        migrations.AddField(
            model_name="clearancefiletype",
            name="direct_to_finance_from_declaration",
            field=models.BooleanField(
                default=False,
                help_text="If true, after Declaration the next lane is Finance.",
            ),
        ),
        migrations.RunPython(seed_exbond_routing, migrations.RunPython.noop),
    ]
