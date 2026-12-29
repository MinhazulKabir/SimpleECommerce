from urllib.parse import urlencode

from django import template
from django.templatetags.static import static

register = template.Library()

BADGE_CLASSES = {
    "active": "badge-success",
    "paid": "badge-success",
    "delivered": "badge-success",
    "admin": "badge-primary",
    "manager": "badge-info",
    "processing": "badge-info",
    "shipped": "badge-primary",
    "pending": "badge-warning",
    "unpaid": "badge-warning",
    "draft": "badge-neutral",
    "staff": "badge-neutral",
    "customer": "badge-neutral",
    "archived": "badge-neutral",
    "cancelled": "badge-danger",
    "refunded": "badge-danger",
}


@register.filter
def badge_class(value):
    """Map model status or role values to semantic CSS badge classes."""
    return BADGE_CLASSES.get(str(value).lower(), "badge-neutral")


@register.filter
def currency(value):
    """Format numeric amounts consistently as currency."""
    try:
        return f"${float(value):,.2f}"
    except (TypeError, ValueError):
        return "$0.00"


@register.simple_tag(takes_context=True)
def sort_query(context, asc_key, desc_key):
    """Build a query string toggling between ascending and descending sort keys."""
    request = context["request"]
    current_sort = context.get("current_sort", "")
    next_sort = desc_key if current_sort == asc_key else asc_key
    params = request.GET.copy()
    params.pop("page", None)
    params["sort"] = next_sort
    return "?" + urlencode(params, doseq=True)


@register.simple_tag
def sort_indicator(current_sort, asc_key, desc_key):
    """Return an active sort direction indicator for DataTable headers."""
    if current_sort == asc_key:
        return "▲"
    if current_sort == desc_key:
        return "▼"
    return "⇅"


# Original illustrations for products supplied with the demo catalog.
DEMO_ART = {
    "ELC-LP-101", "ELC-MN-102", "ELC-SD-103", "AUD-HP-201", "AUD-MC-202",
    "ACC-KB-301", "ACC-MS-302", "ACC-HB-303", "OFC-ST-401", "OFC-LT-402",
    "SMT-PL-501", "SMT-BL-502",
}


@register.filter
def product_art(product, placement=""):
    """Prefer uploaded photos, with a generic shopping bag for unknown items."""
    if product.image:
        return product.image.url
    name = product.sku if product.sku in DEMO_ART else "bag"
    if name == "ELC-LP-101" and placement == "banner":
        name = "pro"
    elif product.name.lower() in ("lighting cable", "lightning cable"):
        name = "cable"
    return static(f"store/products/{name}.webp")
