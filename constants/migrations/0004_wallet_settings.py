from django.db import migrations


def seed_wallet(apps, schema_editor):
    SystemConfig = apps.get_model("constants", "SystemConfig")
    from constants.values import DEFAULTS

    for item in DEFAULTS:
        if item["category"] != "wallet":
            continue
        SystemConfig.objects.get_or_create(
            key=item["key"],
            defaults={
                "value": item["value"],
                "value_type": item["value_type"],
                "description": item["description"],
                "category": item["category"],
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("constants", "0003_usd_to_eur_rate"),
    ]

    operations = [
        migrations.RunPython(seed_wallet, migrations.RunPython.noop),
    ]
