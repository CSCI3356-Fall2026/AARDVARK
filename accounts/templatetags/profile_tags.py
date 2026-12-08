from django import template

register = template.Library()


@register.filter
def initials(value):
    if hasattr(value, 'first_name'):
        parts = [value.first_name.strip(), value.last_name.strip()]
        parts = [part for part in parts if part]
        if not parts:
            parts = (value.get_full_name() or value.username).split()
    else:
        parts = str(value or '').split()
    return ((parts[0][0] + (parts[-1][0] if len(parts) > 1 else '')).upper() if parts else 'BC')
