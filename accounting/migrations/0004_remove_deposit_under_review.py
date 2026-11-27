from django.db import migrations, models


def pending(apps, schema_editor):
    DepositRequest = apps.get_model("accounting", "DepositRequest")
    DepositRequest.objects.filter(status="UNDER_REVIEW").update(status="PENDING")


class Migration(migrations.Migration):

    dependencies = [
        ("accounting", "0003_bank_account_details"),
    ]

    operations = [
        migrations.RunPython(pending, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="depositrequest",
            name="status",
            field=models.CharField(
                choices=[
                    ("PENDING", "در انتظار"),
                    ("APPROVED", "تأییدشده"),
                    ("REJECTED", "ردشده"),
                    ("CANCELLED", "لغوشده"),
                ],
                default="PENDING",
                max_length=16,
                verbose_name="وضعیت",
            ),
        ),
    ]
