from django.urls import path

from . import views

app_name = "store"

urlpatterns = [
    path("", views.StoreHomeView.as_view(), name="home"),
    path("products/<int:pk>/", views.ProductDetailView.as_view(), name="product-detail"),
    path("products/<int:pk>/review/", views.ProductReviewSubmitView.as_view(), name="product-review"),
    path("profile/", views.CustomerProfileView.as_view(), name="profile"),
    path("profile/addresses/add/", views.AddressAddView.as_view(), name="address-add"),
    path("profile/addresses/<int:pk>/edit/", views.AddressUpdateView.as_view(), name="address-edit"),
    path("profile/addresses/<int:pk>/default/", views.AddressDefaultView.as_view(), name="address-default"),
    path("profile/addresses/<int:pk>/delete/", views.AddressDeleteView.as_view(), name="address-delete"),
    path("wishlist/", views.WishlistListView.as_view(), name="wishlist"),
    path("wishlist/toggle/<int:product_id>/", views.WishlistToggleView.as_view(), name="wishlist-toggle"),
    path("cart/", views.CartView.as_view(), name="cart"),
    path("cart/apply-coupon/", views.CartApplyCouponView.as_view(), name="cart-apply-coupon"),
    path("cart/remove-coupon/", views.CartRemoveCouponView.as_view(), name="cart-remove-coupon"),
    path("cart/add/<int:product_id>/", views.CartAddView.as_view(), name="cart-add"),
    path("cart/buy-now/<int:product_id>/", views.BuyNowView.as_view(), name="buy-now"),
    path("cart/update/<int:product_id>/", views.CartUpdateView.as_view(), name="cart-update"),
    path("cart/remove/<int:product_id>/", views.CartRemoveView.as_view(), name="cart-remove"),
    path("checkout/", views.CheckoutView.as_view(), name="checkout"),
    path("my-orders/", views.MyOrdersView.as_view(), name="my-orders"),
    path("orders/<int:pk>/", views.OrderReceiptView.as_view(), name="order-receipt"),
    path("orders/<int:pk>/pdf/", views.OrderPDFView.as_view(), name="order-pdf"),
]
