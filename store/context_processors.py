from store.cart import Cart
from store.models import Category, Product


def storefront_context(request):
    """Provide cart count, wishlist count, and header categories on shop pages."""
    if request.path.startswith("/panel/"):
        return {}

    user = getattr(request, "user", None)
    wishlist_count = (
        user.wishlist_items.filter(product__status=Product.Status.ACTIVE).count()
        if user and user.is_authenticated
        else 0
    )

    return {
        "cart_count": Cart(request).total_quantity,
        "wishlist_count": wishlist_count,
        "header_categories": Category.objects.filter(is_active=True).order_by("name"),
    }
