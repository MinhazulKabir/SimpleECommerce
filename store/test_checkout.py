from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.test import TestCase
from django.urls import reverse

from .cart import Cart
from .models import Category, Coupon, CustomerAddress, Order, Product
from .services import place_customer_order


class CartIntegrityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(email="cart@example.org", full_name="Buyer")
        cls.product = Product.objects.create(
            category=Category.objects.create(name="Accessories"),
            sku="BAND",
            name="Wristband",
            available_sizes="S, L",
            price=Decimal("7.95"),
            stock=4,
            status=Product.Status.ACTIVE,
        )

    def setUp(self):
        self.cart = Cart(SimpleNamespace(session=SessionStore()))
        self.cart.add(self.product, quantity=2, selected_size="S")

    def test_cart_reads_once_and_invalidates_on_change(self):
        with self.assertNumQueries(1):
            self.cart.items()
            self.assertEqual(self.cart.subtotal, Decimal("15.90"))
            self.assertEqual(self.cart.product_summary_map()[self.product.pk]["quantity"], 2)
        self.cart.add(self.product, selected_size="L")
        with self.assertNumQueries(1):
            self.assertEqual(self.cart.subtotal, Decimal("23.85"))
        self.cart.clear()
        self.assertEqual(self.cart.items(), [])

    def test_stale_variant_requires_review(self):
        Product.objects.filter(pk=self.product.pk).update(available_sizes="L")
        with self.assertRaisesMessage(ValueError, "Review the updated cart"):
            place_customer_order(self.user, self.cart)
        self.assertFalse(Order.objects.exists())
        self.assertFalse(self.cart.items())

    def test_cart_updates_only_existing_product_lines(self):
        self.client.force_login(self.user)
        url = reverse("store:cart-update", args=[self.product.pk])
        response = self.client.post(
            url,
            {"cart_key": f"{self.product.pk}:L", "quantity": 1},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        self.assertEqual(response.json()["cart_count"], 0)

    def test_coupon_limit_and_rollback(self):
        coupon = Coupon.objects.create(
            code="ONCE",
            discount_type=Coupon.DiscountType.FIXED,
            discount_value=Decimal("1.50"),
            usage_limit=1,
        )
        order = place_customer_order(
            self.user,
            self.cart,
            coupon_code=coupon.code,
            city="Dhaka",
            address="Main Road",
            save_address_label="Office",
        )
        self.assertEqual(order.total_amount, order.courier_charge + Decimal("14.40"))
        self.assertEqual(CustomerAddress.objects.count(), 1)
        self.cart.add(self.product, selected_size="L")
        with self.assertRaisesMessage(ValueError, "maximum"):
            place_customer_order(self.user, self.cart, coupon_code=coupon.code)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 2)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(self.cart.total_quantity, 1)
