from django.core.cache import cache

from constants.models import SystemConfig
from constants.values import DEFAULTS, parse

_MISS = object()


def cache_key(key):
    return f"system-config:{key}"


def invalidate_config(key):
    cache.delete(cache_key(key))


def ensure_defaults():
    created = []
    for item in DEFAULTS:
        _row, was_created = SystemConfig.objects.get_or_create(
            key=item["key"],
            defaults={
                "value": item["value"],
                "value_type": item["value_type"],
                "description": item["description"],
                "category": item["category"],
            },
        )
        if was_created:
            created.append(item["key"])
    return created


def get_config(key):
    hit = cache.get(cache_key(key), _MISS)
    if hit is not _MISS:
        return hit["value"]
    row = SystemConfig.objects.get(key=key)
    value = parse(row.value_type, row.value)
    cache.set(cache_key(key), {"value": value}, None)
    return value
