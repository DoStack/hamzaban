from django.db import migrations


def retitle(apps, schema_editor):
    SystemConfig = apps.get_model("constants", "SystemConfig")
    SystemConfig.objects.filter(key="WALLET_IPG_ENABLED").update(description="روشن یا خاموش بودن درگاه پرداخت")


class Migration(migrations.Migration):
    dependencies = [
        ("constants", "0004_wallet_settings"),
    ]

    operations = [
        migrations.RunPython(retitle, migrations.RunPython.noop),
    ]
