from django.db.models import F

from store.models import Order, Product


def panel_navigation(request):
    """Provide lightweight sidebar badge counts on admin panel pages only."""
    if not request.path.startswith("/panel/") or request.path == "/panel/":
        return {}
    user = getattr(request, "user", None)
    if not (user and user.is_authenticated and user.is_staff):
        return {}

    return {
        "nav_pending_orders": Order.objects.filter(status=Order.Status.PENDING).count(),
        "nav_low_stock": Product.objects.filter(stock__lte=F("low_stock_threshold")).count(),
    }
