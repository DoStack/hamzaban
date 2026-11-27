from django.db import migrations

from constants.values import DEFAULTS


def seed(apps, schema_editor):
    SystemConfig = apps.get_model("constants", "SystemConfig")
    for item in DEFAULTS:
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
        ("constants", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
