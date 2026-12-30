import tempfile
from decimal import Decimal
from io import BytesIO, StringIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import (
    Category,
    Coupon,
    CourierSetting,
    Customer,
    CustomerAddress,
    Order,
    OrderItem,
    Product,
    ProductReview,
    WishlistItem,
)

User = get_user_model()


def _make_test_image(name="sample.png"):
    buf = BytesIO()
    Image.new("RGB", (40, 40), color=(37, 99, 235)).save(buf, format="PNG")
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type="image/png")


class StoreModelsAndSeedTests(TestCase):
    def test_category_slug_auto_generation_handles_collisions(self):
        c1 = Category.objects.create(name="Smart Home")
        c2 = Category.objects.create(name="Smart Home Kit")
        c3 = Category.objects.create(name="Smart   Home", slug="")
        self.assertEqual(c1.slug, "smart-home")
        self.assertEqual(c2.slug, "smart-home-kit")
        self.assertEqual(c3.slug, "smart-home-2")

    def test_order_total_recalculation_and_unique_product_size_constraint(self):
        cat = Category.objects.create(name="Audio")
        p1 = Product.objects.create(
            category=cat,
            name="Headphones",
            sku="aud-1",
            price=Decimal("100.00"),
            discount_percent=Decimal("10.00"),
            available_sizes="Black, Silver",
            stock=5,
        )
        p2 = Product.objects.create(
            category=cat,
            name="Microphone",
            sku="aud-2",
            price=Decimal("50.50"),
            stock=12,
        )
        cust = Customer.objects.create(full_name="Test Buyer", email="buyer@example.com")
        order = Order.objects.create(customer=cust)

        self.assertEqual(p1.sku, "AUD-1")
        self.assertEqual(p1.effective_price, Decimal("90.00"))
        self.assertEqual(p1.size_list, ["Black", "Silver"])
        self.assertTrue(p1.is_low_stock)
        self.assertFalse(p2.is_low_stock)

        OrderItem.objects.create(order=order, product=p1, selected_size="Black", quantity=2)
        OrderItem.objects.create(order=order, product=p1, selected_size="Silver", quantity=1)
        OrderItem.objects.create(order=order, product=p2, quantity=3, unit_price=Decimal("45.00"))
        total = order.recalculate_total()

        # 2*90 + 1*90 + 3*45 = 405.00
        self.assertEqual(total, Decimal("405.00"))
        order.refresh_from_db()
        self.assertEqual(order.total_amount, Decimal("405.00"))

        with self.assertRaises(IntegrityError):
            OrderItem.objects.create(order=order, product=p1, selected_size="Black", quantity=1)

    @override_settings(DEBUG=True)
    def test_seed_db_is_idempotent_and_preserves_logins(self):
        existing = User.objects.create_user(email="admin@admin.com", full_name="Existing")
        original = existing.password
        out = StringIO()
        call_command("seed_db", stdout=out)
        first_counts = (
            User.objects.count(),
            Category.objects.count(),
            Product.objects.count(),
            Customer.objects.count(),
            Order.objects.count(),
        )
        call_command("seed_db", stdout=out)
        second_counts = (
            User.objects.count(),
            Category.objects.count(),
            Product.objects.count(),
            Customer.objects.count(),
            Order.objects.count(),
        )
        self.assertEqual(first_counts, second_counts)

        existing.refresh_from_db()
        self.assertEqual(existing.password, original)
        self.assertFalse(existing.is_staff)
        self.assertEqual(User.objects.count(), 1)
        self.assertTrue(Product.objects.exists())


class StorefrontFullFlowTests(TestCase):
    def setUp(self):
        self.customer_user = User.objects.create_user(
            email="customer1@example.com",
            password="CustomerPass123",
            full_name="Customer One",
            role=User.Role.CUSTOMER,
        )
        self.other_user = User.objects.create_user(
            email="customer2@example.com",
            password="CustomerPass123",
            full_name="Customer Two",
            role=User.Role.CUSTOMER,
        )
        self.category = Category.objects.create(name="Apparel & Gear", is_active=True)
        self.product_discounted = Product.objects.create(
            category=self.category,
            name="Cotton Polo Shirt",
            sku="DRS-101",
            price=Decimal("100.00"),
            discount_percent=Decimal("20.00"),
            available_sizes="M, L, XL",
            stock=15,
            low_stock_threshold=5,
            status=Product.Status.ACTIVE,
        )
        self.product_low = Product.objects.create(
            category=self.category,
            name="USB-C Cable",
            sku="CBL-102",
            price=Decimal("15.00"),
            available_sizes="1m, 2m, 3m",
            stock=3,
            low_stock_threshold=5,
            status=Product.Status.ACTIVE,
        )
        self.product_out = Product.objects.create(
            category=self.category,
            name="Ballpoint Pen",
            sku="PEN-103",
            price=Decimal("5.00"),
            stock=0,
            status=Product.Status.ACTIVE,
        )
        self.draft_product = Product.objects.create(
            category=self.category,
            name="Hidden Draft Item",
            sku="DRF-01",
            price=Decimal("50.00"),
            stock=10,
            status=Product.Status.DRAFT,
        )

    def test_home_page_has_deal_carousel_five_filters_and_dual_buttons(self):
        response = self.client.get(reverse("store:home"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Light 3D Storefront")
        self.assertNotContains(response, "Hidden Draft Item")
        self.assertContains(response, 'class="deal-track"')
        self.assertContains(response, 'class="deal-art"')
        self.assertContains(response, "Cotton Polo Shirt")
        self.assertContains(response, "Add to Cart")
        self.assertContains(response, "Buy Now")

        for label in ("All Product", "In Stock Only", "Stock Out", "Stock Out Soon", "Special Discount"):
            self.assertContains(response, label)

        # Verify each filter tab behaves accurately on the catalog grid
        out_resp = self.client.get(reverse("store:home"), {"filter": "stock_out"})
        self.assertEqual([p.name for p in out_resp.context["products"]], ["Ballpoint Pen"])

        soon_resp = self.client.get(reverse("store:home"), {"filter": "stock_out_soon"})
        self.assertEqual([p.name for p in soon_resp.context["products"]], ["USB-C Cable"])

        in_stock_resp = self.client.get(reverse("store:home"), {"filter": "in_stock"})
        self.assertEqual(
            {p.name for p in in_stock_resp.context["products"]},
            {"Cotton Polo Shirt", "USB-C Cable"},
        )

        disc_resp = self.client.get(reverse("store:home"), {"filter": "special_discount"})
        self.assertEqual([p.name for p in disc_resp.context["products"]], ["Cotton Polo Shirt"])

    def test_catalog_filters_preserve_category_search_and_sort_but_reset_page(self):
        response = self.client.get(reverse("store:home"), {
            "category": self.category.slug, "q": "Cotton", "sort": "price_desc", "page": 1,
        })
        self.assertContains(
            response,
            f'href="?category={self.category.slug}&amp;q=Cotton&amp;sort=price_desc&amp;filter=in_stock#catalog"',
        )
        self.assertContains(response, "store/products/bag.webp")

    def test_search_and_category_show_results_without_unrelated_deals(self):
        response = self.client.get(reverse("store:home"), {
            "category": self.category.slug, "q": "Cable",
        })
        self.assertContains(response, "in Apparel &amp; Gear")
        self.assertNotContains(response, 'class="deal-track"')
        self.assertNotContains(response, "Cotton Polo Shirt")

    def test_sold_out_discounts_are_not_promoted_or_orderable_by_guests(self):
        self.product_out.discount_percent = Decimal("30")
        self.product_out.save()
        response = self.client.get(reverse("store:home"))
        self.assertEqual(list(response.context["special_discount_products"]), [self.product_discounted])
        filtered = self.client.get(reverse("store:home"), {"filter": "stock_out"})
        self.assertContains(filtered, "Out of stock")
        self.assertNotContains(filtered, "Add to Cart")
        self.assertNotContains(filtered, "Buy Now")
        detail = self.client.get(reverse("store:product-detail", args=[self.product_out.pk]))
        self.assertContains(detail, "This product is currently out of stock.")

    def test_wishlist_only_counts_visible_products_and_includes_ratings(self):
        self.client.force_login(self.customer_user)
        WishlistItem.objects.create(user=self.customer_user, product=self.draft_product)
        ProductReview.objects.create(
            user=self.other_user, product=self.product_low, rating=4, comment="Works well"
        )
        response = self.client.post(
            reverse("store:wishlist-toggle", args=[self.product_low.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.json()["wishlist_count"], 1)
        wishlist = self.client.get(reverse("store:wishlist"))
        self.assertEqual(wishlist.context["wishlist_count"], 1)
        self.assertNotContains(wishlist, self.draft_product.name)
        self.assertContains(wishlist, "<strong>4.0</strong>")

    def test_profile_forms_have_distinct_phone_labels(self):
        self.client.force_login(self.customer_user)
        response = self.client.get(reverse("store:profile"))
        for field_id in ("id_phone", "address_phone"):
            self.assertContains(response, f'id="{field_id}"', count=1)
            self.assertContains(response, f'for="{field_id}"', count=1)

    def test_order_history_pagination_includes_total(self):
        self.client.force_login(self.customer_user)
        buyer = Customer.objects.create(user=self.customer_user, full_name="Buyer", email=self.customer_user.email)
        for _ in range(11):
            Order.objects.create(customer=buyer)
        response = self.client.get(reverse("store:my-orders"))
        self.assertContains(response, "Page 1 of 2 &bull; 11 total")

    def test_price_sort_uses_discounted_price_and_demo_art(self):
        # The $100 shirt is $80 after discount, below the $90 monitor.
        monitor = Product.objects.create(
            category=self.category, name="UltraWide Monitor", sku="ELC-MN-102",
            price=Decimal("90.00"), stock=1, status=Product.Status.ACTIVE,
        )
        for sort, expected in (
            ("price_asc", [self.product_out, self.product_low, self.product_discounted, monitor]),
            ("price_desc", [monitor, self.product_discounted, self.product_low, self.product_out]),
        ):
            response = self.client.get(reverse("store:home"), {"sort": sort})
            self.assertEqual(list(response.context["products"]), expected)
            self.assertContains(response, "store/products/ELC-MN-102.webp")

    def test_live_ajax_cart_multiplies_price_and_updates_drawer_and_buy_now(self):
        self.client.force_login(self.customer_user)

        # 1st add via AJAX (effective price is $80.00 due to 20% discount)
        resp1 = self.client.post(
            reverse("store:cart-add", args=[self.product_discounted.pk]),
            {"quantity": "1", "selected_size": "M"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(resp1.status_code, 200)
        data1 = resp1.json()
        self.assertEqual(data1["product_cart_qty"], 1)
        self.assertEqual(data1["product_cart_total"], "$80.00")

        # 2nd add same product -> live qty becomes 2 and price doubles to $160.00
        resp2 = self.client.post(
            reverse("store:cart-add", args=[self.product_discounted.pk]),
            {"quantity": "1", "selected_size": "M"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        data2 = resp2.json()
        self.assertEqual(data2["product_cart_qty"], 2)
        self.assertEqual(data2["product_cart_total"], "$160.00")

        # Home page HTML also reflects 2 and $160.00 on refresh
        home_resp = self.client.get(reverse("store:home"))
        self.assertContains(home_resp, "$160.00")

        # Update cart quantity directly using cart_key
        upd_resp = self.client.post(
            reverse("store:cart-update", args=[self.product_discounted.pk]),
            {"cart_key": f"{self.product_discounted.pk}:M", "quantity": "3"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(upd_resp.json()["cart_subtotal"], "$240.00")

        # Buy Now adds product and goes straight to /cart/
        buy_resp = self.client.post(
            reverse("store:buy-now", args=[self.product_low.pk]),
            {"quantity": "1", "selected_size": "2m"},
        )
        self.assertRedirects(buy_resp, reverse("store:cart"))

    def test_wishlist_toggle_and_wishlist_page(self):
        self.client.force_login(self.customer_user)
        toggle_resp = self.client.post(
            reverse("store:wishlist-toggle", args=[self.product_discounted.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(toggle_resp.status_code, 200)
        self.assertTrue(toggle_resp.json()["wishlisted"])
        self.assertEqual(WishlistItem.objects.count(), 1)

        wl_resp = self.client.get(reverse("store:wishlist"))
        self.assertContains(wl_resp, "Cotton Polo Shirt")

        toggle_off = self.client.post(
            reverse("store:wishlist-toggle", args=[self.product_discounted.pk]),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertFalse(toggle_off.json()["wishlisted"])
        self.assertEqual(WishlistItem.objects.count(), 0)

    def test_verified_buyer_only_reviews_and_checkout_stock_pdf(self):
        self.client.force_login(self.customer_user)

        # Before purchasing, customer cannot post a review
        unbought_resp = self.client.post(
            reverse("store:product-review", args=[self.product_discounted.pk]),
            {"rating": "5", "comment": "Looks nice"},
            follow=True,
        )
        self.assertContains(unbought_resp, "Only customers who have purchased")
        self.assertEqual(ProductReview.objects.count(), 0)

        # Add 2 units of size L and 1 unit of size M (total 3 from stock 15)
        self.client.post(
            reverse("store:cart-add", args=[self.product_discounted.pk]),
            {"quantity": "2", "selected_size": "L"},
        )
        self.client.post(
            reverse("store:cart-add", args=[self.product_discounted.pk]),
            {"quantity": "1", "selected_size": "M"},
        )

        # Checkout
        checkout_resp = self.client.post(
            reverse("store:checkout"),
            {
                "phone": "+880 1711-998877",
                "city": "Dhaka",
                "address": "Road 12, Banani",
                "delivery_zone": Order.DeliveryZone.INSIDE_DHAKA,
                "notes": "Call before delivery",
            },
        )
        order = Order.objects.first()
        self.assertRedirects(checkout_resp, reverse("store:order-receipt", args=[order.pk]))
        # Subtotal 240.00 + default Inside Dhaka courier charge 80.00 = 320.00
        self.assertEqual(order.subtotal_amount, Decimal("240.00"))
        self.assertEqual(order.courier_charge, Decimal("80.00"))
        self.assertEqual(order.total_amount, Decimal("320.00"))
        self.product_discounted.refresh_from_db()
        self.assertEqual(self.product_discounted.stock, 12)

        # Now verified buyer CAN rate & comment
        review_resp = self.client.post(
            reverse("store:product-review", args=[self.product_discounted.pk]),
            {"rating": "5", "comment": "Great cotton fabric and perfect fit!"},
            follow=True,
        )
        self.assertEqual(ProductReview.objects.count(), 1)
        self.assertContains(review_resp, "Great cotton fabric and perfect fit!")

        # Another customer who did NOT buy still cannot review
        self.client.force_login(self.other_user)
        other_review_resp = self.client.post(
            reverse("store:product-review", args=[self.product_discounted.pk]),
            {"rating": "1", "comment": "Fake review"},
            follow=True,
        )
        self.assertContains(other_review_resp, "Only customers who have purchased")
        self.assertEqual(ProductReview.objects.count(), 1)

        # Owner can download valid PDF containing size
        self.client.force_login(self.customer_user)
        pdf_resp = self.client.get(reverse("store:order-pdf", args=[order.pk]))
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")
        self.assertTrue(pdf_resp.content.startswith(b"%PDF-"))

    def test_admin_can_upload_product_image_and_displays_on_home(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                admin = User.objects.create_superuser(
                    email="admin@admin.com",
                    password="admin@admin.com",
                    full_name="System Admin",
                )
                self.client.force_login(admin)
                resp = self.client.post(
                    reverse("panel:product-create"),
                    {
                        "category": self.category.pk,
                        "name": "Face Cream Jar",
                        "sku": "CRM-500",
                        "price": "25.00",
                        "discount_percent": "10",
                        "available_sizes": "100gm, 200gm",
                        "stock": "20",
                        "low_stock_threshold": "5",
                        "status": Product.Status.ACTIVE,
                        "description": "Moisturizing cream",
                        "image": _make_test_image("cream.png"),
                    },
                )
                self.assertRedirects(resp, reverse("panel:product-list"))
                created = Product.objects.get(sku="CRM-500")
                self.assertTrue(bool(created.image))
                self.assertEqual(created.size_list, ["100gm", "200gm"])

                home_resp = self.client.get(reverse("store:home"))
                self.assertContains(home_resp, created.image.url)
                self.assertContains(home_resp, "100gm")
                self.assertContains(home_resp, "200gm")

    def test_product_image_file_deleted_on_replace_clear_and_delete(self):
        import os

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                admin = User.objects.create_superuser(
                    email="admin@admin.com",
                    password="admin@admin.com",
                    full_name="System Admin",
                )
                self.client.force_login(admin)

                with self.captureOnCommitCallbacks(execute=True):
                    self.client.post(
                        reverse("panel:product-create"),
                        {
                            "category": self.category.pk,
                            "name": "Lamp",
                            "sku": "LMP-1",
                            "price": "30.00",
                            "stock": "10",
                            "low_stock_threshold": "2",
                            "status": Product.Status.ACTIVE,
                            "image": _make_test_image("first.png"),
                        },
                    )
                prod = Product.objects.get(sku="LMP-1")
                first_path = prod.image.path
                self.assertTrue(os.path.exists(first_path))

                # Replace image -> old file removed from project folder
                with self.captureOnCommitCallbacks(execute=True):
                    self.client.post(
                        reverse("panel:product-update", args=[prod.pk]),
                        {
                            "category": self.category.pk,
                            "name": "Lamp",
                            "sku": "LMP-1",
                            "price": "30.00",
                            "stock": "10",
                            "low_stock_threshold": "2",
                            "status": Product.Status.ACTIVE,
                            "image": _make_test_image("second.png"),
                        },
                    )
                prod.refresh_from_db()
                second_path = prod.image.path
                self.assertFalse(os.path.exists(first_path))
                self.assertTrue(os.path.exists(second_path))

                # Clear image -> second file removed from project folder
                with self.captureOnCommitCallbacks(execute=True):
                    self.client.post(
                        reverse("panel:product-update", args=[prod.pk]),
                        {
                            "category": self.category.pk,
                            "name": "Lamp",
                            "sku": "LMP-1",
                            "price": "30.00",
                            "stock": "10",
                            "low_stock_threshold": "2",
                            "status": Product.Status.ACTIVE,
                            "image-clear": "on",
                        },
                    )
                prod.refresh_from_db()
                self.assertFalse(bool(prod.image))
                self.assertFalse(os.path.exists(second_path))

                # Upload again and delete product -> file removed on product delete
                with self.captureOnCommitCallbacks(execute=True):
                    self.client.post(
                        reverse("panel:product-update", args=[prod.pk]),
                        {
                            "category": self.category.pk,
                            "name": "Lamp",
                            "sku": "LMP-1",
                            "price": "30.00",
                            "stock": "10",
                            "low_stock_threshold": "2",
                            "status": Product.Status.ACTIVE,
                            "image": _make_test_image("third.png"),
                        },
                    )
                prod.refresh_from_db()
                third_path = prod.image.path
                self.assertTrue(os.path.exists(third_path))

                with self.captureOnCommitCallbacks(execute=True):
                    self.client.post(reverse("panel:product-delete", args=[prod.pk]))
                self.assertFalse(os.path.exists(third_path))

    def test_profile_multiple_addresses_coupon_and_outside_dhaka_courier(self):
        # Admin configures courier charges and creates a coupon
        setting = CourierSetting.get_solo()
        setting.inside_dhaka_charge = Decimal("80.00")
        setting.outside_dhaka_charge = Decimal("150.00")
        setting.save()

        Coupon.objects.create(
            code="SAVE10",
            discount_type=Coupon.DiscountType.PERCENT,
            discount_value=Decimal("10.00"),
            min_order_amount=Decimal("50.00"),
            is_active=True,
        )

        self.client.force_login(self.customer_user)

        # Customer updates profile & saves multiple addresses
        prof_resp = self.client.post(
            reverse("store:profile"),
            {
                "full_name": "Updated Customer Name",
                "email": "customer1@example.com",
                "phone": "+880 1799-112233",
            },
        )
        self.assertRedirects(prof_resp, reverse("store:profile"))
        self.customer_user.refresh_from_db()
        self.assertEqual(self.customer_user.full_name, "Updated Customer Name")

        self.client.post(
            reverse("store:address-add"),
            {
                "label": "Home Address",
                "phone": "01711000001",
                "city": "Dhaka",
                "address_line": "House 5, Dhanmondi",
                "is_inside_dhaka": "True",
                "is_default": "on",
            },
        )
        self.client.post(
            reverse("store:address-add"),
            {
                "label": "Office Address",
                "phone": "01811000002",
                "city": "Chattogram",
                "address_line": "Agrabad C/A",
                "is_inside_dhaka": "False",
            },
        )
        self.assertTrue(
            CustomerAddress.objects.filter(label="Home Address", is_inside_dhaka=True, is_default=True).exists()
        )
        self.assertTrue(
            CustomerAddress.objects.filter(label="Office Address", is_inside_dhaka=False).exists()
        )

        # Add product via AJAX and adjust inline stepper (+1, -1)
        self.client.post(
            reverse("store:cart-add", args=[self.product_discounted.pk]),
            {"quantity": "2", "selected_size": "M"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        step_up = self.client.post(
            reverse("store:cart-update", args=[self.product_discounted.pk]),
            {"delta": "1", "selected_size": "M"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(step_up.json()["product_cart_qty"], 3)
        step_down = self.client.post(
            reverse("store:cart-update", args=[self.product_discounted.pk]),
            {"delta": "-1", "selected_size": "M"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(step_down.json()["product_cart_qty"], 2)

        # Cart page shows saved addresses and keeps Coupon cleanly under Cart Items without duplicate box
        cart_resp = self.client.get(reverse("store:cart"))
        self.assertContains(cart_resp, "Home Address")
        self.assertContains(cart_resp, "Office Address")
        self.assertContains(cart_resp, "Coupon Code")
        self.assertNotContains(cart_resp, "Coupon Code (Optional)")

        # Apply coupon SAVE10 (2 * $80 = $160 -> 10% = $16 discount)
        coupon_resp = self.client.post(
            reverse("store:cart-apply-coupon"),
            {"coupon_code": "save10"},
            follow=True,
        )
        self.assertContains(coupon_resp, "SAVE10")
        self.assertContains(coupon_resp, "-$16.00")

        # Checkout choosing Outside Dhaka ($150 courier): $160 - $16 + $150 = $294.00
        checkout_resp = self.client.post(
            reverse("store:checkout"),
            {
                "phone": "01811000002",
                "city": "Chattogram",
                "address": "Agrabad C/A",
                "delivery_zone": Order.DeliveryZone.OUTSIDE_DHAKA,
                "coupon_code": "SAVE10",
                "save_address_label": "Permanent Address",
                "notes": "Deliver by afternoon",
            },
        )
        order = Order.objects.first()
        self.assertRedirects(checkout_resp, reverse("store:order-receipt", args=[order.pk]))
        self.assertEqual(order.subtotal_amount, Decimal("160.00"))
        self.assertEqual(order.discount_amount, Decimal("16.00"))
        self.assertEqual(order.courier_charge, Decimal("150.00"))
        self.assertEqual(order.total_amount, Decimal("294.00"))
        self.assertEqual(order.coupon_code, "SAVE10")
        self.assertTrue(CustomerAddress.objects.filter(label="Permanent Address").exists())

    def test_rich_text_product_details_sanitized_on_edit_and_shown_on_detail(self):
        admin = User.objects.create_superuser(
            email="admin@admin.com",
            password="admin@admin.com",
            full_name="System Admin",
        )
        self.client.force_login(admin)
        resp = self.client.post(
            reverse("panel:product-update", args=[self.product_discounted.pk]),
            {
                "category": self.category.pk,
                "name": self.product_discounted.name,
                "sku": self.product_discounted.sku,
                "price": "100.00",
                "discount_percent": "20.00",
                "available_sizes": "M, L, XL",
                "stock": "15",
                "low_stock_threshold": "5",
                "status": Product.Status.ACTIVE,
                "description": "Summary",
                "product_details": "<h3>Specs</h3><ul><li>100% Cotton</li></ul><script>alert(1)</script>",
            },
        )
        self.assertRedirects(resp, reverse("panel:product-list"))
        self.product_discounted.refresh_from_db()
        self.assertIn("<h3>Specs</h3>", self.product_discounted.product_details)
        self.assertNotIn("<script>", self.product_discounted.product_details)

        detail_resp = self.client.get(reverse("store:product-detail", args=[self.product_discounted.pk]))
        self.assertContains(detail_resp, "Product details")
        self.assertContains(detail_resp, "<h3>Specs</h3>")
        self.assertNotContains(detail_resp, "<script>")

    def test_multiple_sizes_of_same_product_stay_separate_in_cart(self):
        self.client.force_login(self.customer_user)

        for size in ("M", "L", "XL"):
            resp = self.client.post(
                reverse("store:cart-add", args=[self.product_discounted.pk]),
                {"quantity": "1", "selected_size": size},
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
            self.assertEqual(resp.status_code, 200)

        # Increment only Size L using its exact cart_key
        upd_resp = self.client.post(
            reverse("store:cart-update", args=[self.product_discounted.pk]),
            {"cart_key": f"{self.product_discounted.pk}:L", "delta": "1"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        payload = upd_resp.json()
        self.assertEqual(payload["cart_count"], 4)  # M=1, L=2, XL=1
        self.assertEqual(len(payload["items"]), 3)
        by_size = {it["selected_size"]: it["quantity"] for it in payload["items"]}
        self.assertEqual(by_size, {"M": 1, "L": 2, "XL": 1})

        # Home page & Cart page both display all 3 sizes independently
        home_resp = self.client.get(reverse("store:home"))
        self.assertContains(home_resp, "Size M")
        self.assertContains(home_resp, "Size L")
        self.assertContains(home_resp, "Size XL")

        cart_resp = self.client.get(reverse("store:cart"))
        self.assertContains(cart_resp, "Size: <strong>M</strong>")
        self.assertContains(cart_resp, "Size: <strong>L</strong>")
        self.assertContains(cart_resp, "Size: <strong>XL</strong>")

    def test_profile_address_radio_zone_edit_and_default_delete_protection(self):
        setting = CourierSetting.get_solo()
        setting.inside_dhaka_charge = Decimal("85.00")
        setting.outside_dhaka_charge = Decimal("160.00")
        setting.save()

        self.client.force_login(self.customer_user)
        prof_resp = self.client.get(reverse("store:profile"))
        self.assertContains(prof_resp, 'type="radio"')
        self.assertContains(prof_resp, "Inside Dhaka (+$85.00)")
        self.assertContains(prof_resp, "Outside Dhaka (+$160.00)")

        self.client.post(
            reverse("store:address-add"),
            {
                "label": "Home Address",
                "phone": "01711000001",
                "city": "Dhaka",
                "address_line": "Road 10, Mirpur",
                "is_inside_dhaka": "True",
                "is_default": "on",
            },
        )
        self.client.post(
            reverse("store:address-add"),
            {
                "label": "Office Address",
                "phone": "01811000002",
                "city": "Sylhet",
                "address_line": "Zindabazar",
                "is_inside_dhaka": "False",
            },
        )
        home_addr = CustomerAddress.objects.get(label="Home Address")
        office_addr = CustomerAddress.objects.get(label="Office Address")
        self.assertTrue(home_addr.is_default)
        self.assertFalse(office_addr.is_default)

        # Default address cannot be deleted directly
        del_default_resp = self.client.post(
            reverse("store:address-delete", args=[home_addr.pk]),
            follow=True,
        )
        self.assertContains(del_default_resp, "Default delivery address cannot be deleted")
        self.assertTrue(CustomerAddress.objects.filter(pk=home_addr.pk).exists())

        # Any saved address can be edited (while keeping default status protected)
        edit_get = self.client.get(reverse("store:address-edit", args=[home_addr.pk]))
        self.assertEqual(edit_get.status_code, 200)
        edit_post = self.client.post(
            reverse("store:address-edit", args=[home_addr.pk]),
            {
                "label": "Updated Home",
                "phone": "01799000001",
                "city": "Cumilla",
                "address_line": "Kandirpar Main Road",
                "is_inside_dhaka": "False",
            },
        )
        self.assertRedirects(edit_post, reverse("store:profile"))
        home_addr.refresh_from_db()
        self.assertEqual(home_addr.label, "Updated Home")
        self.assertEqual(home_addr.city, "Cumilla")
        self.assertFalse(home_addr.is_inside_dhaka)
        self.assertTrue(home_addr.is_default)

        # Switching default to Office Address allows deleting the old address
        self.client.post(reverse("store:address-default", args=[office_addr.pk]))
        home_addr.refresh_from_db()
        office_addr.refresh_from_db()
        self.assertFalse(home_addr.is_default)
        self.assertTrue(office_addr.is_default)

        del_old_resp = self.client.post(
            reverse("store:address-delete", args=[home_addr.pk]),
            follow=True,
        )
        self.assertRedirects(del_old_resp, reverse("store:profile"))
        self.assertFalse(CustomerAddress.objects.filter(pk=home_addr.pk).exists())

        # Another customer cannot edit or delete someone else's saved address
        other_user = User.objects.create_user(
            email="othercustomer@example.com",
            password="OtherPassword123",
            full_name="Other Buyer",
            role=User.Role.CUSTOMER,
        )
        self.client.force_login(other_user)
        self.assertEqual(
            self.client.get(reverse("store:address-edit", args=[office_addr.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("store:address-delete", args=[office_addr.pk])).status_code,
            404,
        )
