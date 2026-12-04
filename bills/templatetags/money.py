from django import template


register = template.Library()


@register.filter
def euros(cents):
    euros_part, cents_part = divmod(cents, 100)
    return f"€{euros_part:,}.{cents_part:02d}"
