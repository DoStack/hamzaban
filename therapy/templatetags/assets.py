from pathlib import Path

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def versioned(path):
    """Static URL with the file time, so a changed design is a new address."""
    found = finders.find(path)
    url = static(path)
    if not found:
        return url
    version = int(Path(found).stat().st_mtime)
    return f"{url}?v={version}"
