from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from store.models import Category, Customer, Order, OrderItem, Product

User = get_user_model()


class PanelViewsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="admin@admin.com",
            password="admin@admin.com",
            full_name="System Admin",
        )
        self.staff = User.objects.create_user(
            email="staff@example.com",
            password="StaffPass123!",
            full_name="Staff Member",
            role=User.Role.STAFF,
            is_staff=True,
        )
        self.category = Category.objects.create(name="Electronics", is_active=True)
        self.product = Product.objects.create(
            category=self.category,
            name="Wireless Keyboard",
            sku="KEY-001",
            price=Decimal("75.00"),
            stock=4,
            low_stock_threshold=10,
            status=Product.Status.ACTIVE,
        )
        self.other_product = Product.objects.create(
            category=self.category,
            name="USB-C Mouse",
            sku="MSE-002",
            price=Decimal("40.00"),
            stock=25,
            status=Product.Status.ACTIVE,
        )
        self.customer = Customer.objects.create(
            full_name="Nadia Karim",
            email="nadia@example.com",
            city="Dhaka",
        )

    def test_unauthenticated_panel_access_redirects_to_main_login(self):
        response = self.client.get(reverse("panel:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse("accounts:login")))

    def test_dashboard_renders_metrics_with_bounded_queries(self):
        self.client.force_login(self.admin)
        with self.assertNumQueries(9):
            response = self.client.get(reverse("panel:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Wireless Keyboard")
        self.assertContains(response, "Electronics")

    def test_staff_dashboard_does_not_link_to_admin_only_users(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("panel:dashboard"))
        self.assertContains(response, "Users &amp; Roles")
        self.assertNotContains(response, reverse("panel:user-list"))

    def test_product_sort_matches_displayed_discounted_price(self):
        self.client.force_login(self.admin)
        self.product.discount_percent = Decimal("50")
        self.product.save()
        response = self.client.get(reverse("panel:product-list"), {"sort": "price_asc"})
        self.assertEqual(list(response.context["products"]), [self.product, self.other_product])
        self.assertContains(response, 'data-sort-dir="asc"')

    def test_product_crud_search_filter_and_protected_delete(self):
        self.client.force_login(self.admin)

        # Create
        create_resp = self.client.post(
            reverse("panel:product-create"),
            {
                "category": self.category.pk,
                "name": "4K Monitor",
                "sku": "MON-4K",
                "price": "399.00",
                "stock": "15",
                "low_stock_threshold": "5",
                "status": Product.Status.ACTIVE,
                "description": "Crisp display",
            },
        )
        self.assertRedirects(create_resp, reverse("panel:product-list"))
        created = Product.objects.get(sku="MON-4K")

        # List with search & responsive data-labels
        list_resp = self.client.get(reverse("panel:product-list"), {"q": "MON-4K"})
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "4K Monitor")
        self.assertContains(list_resp, 'data-label="Product"')

        # Protected delete when category has products
        cat_del_resp = self.client.post(
            reverse("panel:category-delete", args=[self.category.pk]),
            follow=True,
        )
        self.assertRedirects(cat_del_resp, reverse("panel:category-list"))
        self.assertContains(cat_del_resp, "Cannot delete this category")
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

        # Delete unreferenced product succeeds
        prod_del_resp = self.client.post(reverse("panel:product-delete", args=[created.pk]))
        self.assertRedirects(prod_del_resp, reverse("panel:product-list"))
        self.assertFalse(Product.objects.filter(pk=created.pk).exists())

    def test_order_create_with_items_and_quick_status_update(self):
        self.client.force_login(self.admin)

        create_resp = self.client.post(
            reverse("panel:order-create"),
            {
                "customer": self.customer.pk,
                "status": Order.Status.PENDING,
                "payment_status": Order.PaymentStatus.UNPAID,
                "delivery_zone": Order.DeliveryZone.INSIDE_DHAKA,
                "courier_charge": "",
                "notes": "Urgent dispatch",
                "items-TOTAL_FORMS": "2",
                "items-INITIAL_FORMS": "0",
                "items-MIN_NUM_FORMS": "0",
                "items-MAX_NUM_FORMS": "1000",
                "items-0-product": self.product.pk,
                "items-0-quantity": "2",
                "items-0-unit_price": "",  # Auto-filled from product.price (75.00)
                "items-1-product": self.other_product.pk,
                "items-1-quantity": "1",
                "items-1-unit_price": "35.00",
            },
        )
        self.assertEqual(Order.objects.count(), 1)
        order = Order.objects.first()
        self.assertRedirects(create_resp, reverse("panel:order-detail", args=[order.pk]))
        self.assertEqual(order.created_by, self.admin)
        self.assertEqual(order.subtotal_amount, Decimal("185.00"))
        self.assertEqual(order.courier_charge, Decimal("80.00"))
        self.assertEqual(order.total_amount, Decimal("265.00"))

        # Quick status update
        status_resp = self.client.post(
            reverse("panel:order-quick-status", args=[order.pk]),
            {
                "status": Order.Status.DELIVERED,
                "payment_status": Order.PaymentStatus.PAID,
            },
        )
        self.assertRedirects(status_resp, reverse("panel:order-detail", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.DELIVERED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)

    def test_order_rejects_duplicate_product_rows(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("panel:order-create"),
            {
                "customer": self.customer.pk,
                "status": Order.Status.PENDING,
                "payment_status": Order.PaymentStatus.UNPAID,
                "delivery_zone": Order.DeliveryZone.INSIDE_DHAKA,
                "notes": "",
                "items-TOTAL_FORMS": "2",
                "items-INITIAL_FORMS": "0",
                "items-MIN_NUM_FORMS": "0",
                "items-MAX_NUM_FORMS": "1000",
                "items-0-product": self.product.pk,
                "items-0-quantity": "1",
                "items-0-unit_price": "75.00",
                "items-1-product": self.product.pk,
                "items-1-quantity": "2",
                "items-1-unit_price": "75.00",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "duplicate data for product")
        self.assertEqual(Order.objects.count(), 0)

    def test_order_requires_at_least_one_item(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("panel:order-create"),
            {
                "customer": self.customer.pk,
                "status": Order.Status.PENDING,
                "payment_status": Order.PaymentStatus.UNPAID,
                "delivery_zone": Order.DeliveryZone.INSIDE_DHAKA,
                "notes": "",
                "items-TOTAL_FORMS": "1",
                "items-INITIAL_FORMS": "0",
                "items-MIN_NUM_FORMS": "0",
                "items-MAX_NUM_FORMS": "1000",
                "items-0-product": "",
                "items-0-quantity": "1",
                "items-0-unit_price": "",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "at least one product item")
        self.assertEqual(Order.objects.count(), 0)

    def test_category_customer_and_user_crud_pages(self):
        self.client.force_login(self.admin)

        # Category create & list
        cat_resp = self.client.post(
            reverse("panel:category-create"),
            {"name": "Wearables", "slug": "", "description": "Watches", "is_active": "on"},
        )
        self.assertRedirects(cat_resp, reverse("panel:category-list"))
        self.assertTrue(Category.objects.filter(slug="wearables").exists())

        # Customer create & detail
        cust_resp = self.client.post(
            reverse("panel:customer-create"),
            {
                "full_name": "Rafiqul Islam",
                "email": "rafiq@example.com",
                "phone": "01700000000",
                "city": "Sylhet",
                "address": "Zindabazar",
                "is_active": "on",
            },
        )
        self.assertRedirects(cust_resp, reverse("panel:customer-list"))
        created_customer = Customer.objects.get(email="rafiq@example.com")
        detail_resp = self.client.get(reverse("panel:customer-detail", args=[created_customer.pk]))
        self.assertEqual(detail_resp.status_code, 200)

        # User create & update
        user_resp = self.client.post(
            reverse("panel:user-create"),
            {
                "email": "manager2@example.com",
                "full_name": "Second Manager",
                "role": User.Role.MANAGER,
                "phone": "",
                "is_staff": "on",
                "is_active": "on",
                "password": "StrongPassword123",
                "confirm_password": "StrongPassword123",
            },
        )
        self.assertRedirects(user_resp, reverse("panel:user-list"))
        created_user = User.objects.get(email="manager2@example.com")
        self.assertTrue(created_user.check_password("StrongPassword123"))

        # Registered customer appears in Customers (with Joined Date), NOT Users & Roles
        self.client.logout()
        self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "Sadia Afrin",
                "email": "sadia.buyer@example.com",
                "phone": "01800000000",
                "city": "Dhaka",
                "address": "Dhanmondi",
                "password": "BuyerPassword123",
                "confirm_password": "BuyerPassword123",
            },
        )
        self.client.force_login(self.admin)
        users_page = self.client.get(reverse("panel:user-list"))
        self.assertNotContains(users_page, "sadia.buyer@example.com")

        customers_page = self.client.get(reverse("panel:customer-list"))
        self.assertContains(customers_page, "Joined Date")
        self.assertContains(customers_page, "Sadia Afrin")

    def test_user_management_permissions_and_self_delete_guard(self):
        # Non-admin staff cannot access user management
        self.client.force_login(self.staff)
        staff_resp = self.client.get(reverse("panel:user-list"))
        self.assertRedirects(staff_resp, reverse("panel:dashboard"))

        # Admin can access and cannot delete themselves
        self.client.force_login(self.admin)
        admin_list = self.client.get(reverse("panel:user-list"))
        self.assertEqual(admin_list.status_code, 200)

        # Admin profile self-edit (GET + POST) and courier settings (GET + POST) + coupon management
        prof_get = self.client.get(reverse("panel:profile"))
        self.assertEqual(prof_get.status_code, 200)
        self.client.post(
            reverse("panel:profile"),
            {"full_name": "Updated Admin Name", "email": "admin@admin.com", "phone": "01900000000"},
        )
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.full_name, "Updated Admin Name")

        courier_get = self.client.get(reverse("panel:courier-settings"))
        self.assertEqual(courier_get.status_code, 200)
        self.client.post(
            reverse("panel:courier-settings"),
            {"inside_dhaka_charge": "90.00", "outside_dhaka_charge": "175.00"},
        )
        from store.models import CourierSetting
        setting = CourierSetting.get_solo()
        self.assertEqual(setting.inside_dhaka_charge, Decimal("90.00"))
        self.assertEqual(setting.outside_dhaka_charge, Decimal("175.00"))

        coupon_resp = self.client.post(
            reverse("panel:coupon-create"),
            {
                "code": "FLASH25",
                "discount_type": "fixed",
                "discount_value": "25.00",
                "min_order_amount": "50.00",
                "is_active": "on",
            },
        )
        self.assertRedirects(coupon_resp, reverse("panel:coupon-list"))

    def test_all_datatable_pages_and_every_sort_key_work_without_errors(self):
        from store.models import Coupon

        Coupon.objects.create(code="TEST10", discount_type="percent", discount_value=Decimal("10.00"))
        order = Order.objects.create(customer=self.customer, created_by=self.admin)
        OrderItem.objects.create(order=order, product=self.product, quantity=1, unit_price=Decimal("75.00"))
        order.recalculate_total()

        self.client.force_login(self.admin)
        datatable_matrix = [
            ("panel:product-list", ["newest", "name", "-name", "category", "-category", "price_asc", "price_desc", "stock_asc", "stock_desc", "status", "-status"]),
            ("panel:category-list", ["name", "-name", "slug", "-slug", "products_asc", "products_desc", "active", "-active", "newest"]),
            ("panel:coupon-list", ["newest", "code", "-code", "value_asc", "value_desc", "min_asc", "min_desc", "used", "-used", "active", "-active"]),
            ("panel:user-list", ["newest", "oldest", "name", "-name", "email", "role", "-role", "active", "-active"]),
        ]
        for url_name, sort_keys in datatable_matrix:
            for sort_key in sort_keys:
                resp = self.client.get(reverse(url_name), {"sort": sort_key, "per_page": "all"})
                self.assertEqual(resp.status_code, 200, f"Failed {url_name} sort={sort_key}")
                self.assertContains(resp, "data-datatable")
                self.assertContains(resp, "Export CSV")

        plain_table_matrix = [
            ("panel:customer-list", ["newest", "oldest", "name", "-name", "phone", "-phone", "city", "-city", "orders_asc", "orders_desc", "spent_asc", "spent_desc", "active", "-active"]),
            ("panel:order-list", ["newest", "oldest", "order_num", "-order_num", "customer", "-customer", "items_asc", "items_desc", "status", "-status", "payment", "-payment", "total_asc", "total_desc"]),
        ]
        for url_name, sort_keys in plain_table_matrix:
            for sort_key in sort_keys:
                resp = self.client.get(reverse(url_name), {"sort": sort_key})
                self.assertEqual(resp.status_code, 200, f"Failed {url_name} sort={sort_key}")
                self.assertNotContains(resp, "data-datatable")
                self.assertNotContains(resp, "Export CSV")

    def test_every_panel_and_store_get_route_returns_200_for_admin(self):
        from store.models import Coupon

        coupon = Coupon.objects.create(code="ALL200", discount_type="fixed", discount_value=Decimal("10.00"))
        order = Order.objects.create(customer=self.customer, created_by=self.admin)
        OrderItem.objects.create(order=order, product=self.product, quantity=1, unit_price=Decimal("75.00"))
        order.recalculate_total()

        self.client.force_login(self.admin)
        urls = [
            "/",
            "/wishlist/",
            "/cart/",
            "/my-orders/",
            "/profile/",
            f"/products/{self.product.pk}/",
            f"/orders/{order.pk}/",
            f"/orders/{order.pk}/pdf/",
            "/panel/",
            "/panel/profile/",
            "/panel/courier-settings/",
            "/panel/products/",
            "/panel/products/new/",
            f"/panel/products/{self.product.pk}/",
            f"/panel/products/{self.product.pk}/edit/",
            f"/panel/products/{self.product.pk}/delete/",
            "/panel/categories/",
            "/panel/categories/new/",
            f"/panel/categories/{self.category.pk}/edit/",
            f"/panel/categories/{self.category.pk}/delete/",
            "/panel/customers/",
            "/panel/customers/new/",
            f"/panel/customers/{self.customer.pk}/",
            f"/panel/customers/{self.customer.pk}/edit/",
            f"/panel/customers/{self.customer.pk}/delete/",
            "/panel/coupons/",
            "/panel/coupons/new/",
            f"/panel/coupons/{coupon.pk}/edit/",
            f"/panel/coupons/{coupon.pk}/delete/",
            "/panel/orders/",
            "/panel/orders/new/",
            f"/panel/orders/{order.pk}/",
            f"/panel/orders/{order.pk}/edit/",
            f"/panel/orders/{order.pk}/delete/",
            "/panel/users/",
            "/panel/users/new/",
            f"/panel/users/{self.admin.pk}/edit/",
        ]
        for url in urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"GET {url} returned {resp.status_code}")

        self_del = self.client.post(
            reverse("panel:user-delete", args=[self.admin.pk]),
            follow=True,
        )
        self.assertRedirects(self_del, reverse("panel:user-list"))
        self.assertContains(self_del, "cannot delete the currently signed-in account")
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_django_native_admin_is_removed_and_redirects_to_custom_panel(self):
        from django.conf import settings

        self.assertNotIn("django.contrib.admin", settings.INSTALLED_APPS)

        # Unauthenticated /admin/ routes to custom panel -> custom login at /login/
        anon_resp = self.client.get("/admin/login/", follow=True)
        self.assertRedirects(anon_resp, f"{reverse('accounts:login')}?next=/panel/")
        self.assertNotContains(anon_resp, "Store Admin Portal")

        # Authenticated staff visiting /admin/ lands on custom admin panel
        self.client.force_login(self.admin)
        for path in ("/admin/", "/admin/login/", "/admin/store/product/"):
            resp = self.client.get(path, follow=True)
            self.assertRedirects(resp, reverse("panel:dashboard"))
            self.assertNotContains(resp, "Database Administration")

    def test_customers_list_excludes_admin_manager_and_staff_accounts(self):
        manager = User.objects.create_user(
            email="mgr@example.com",
            password="MgrPassword123",
            full_name="Ops Manager",
            role=User.Role.MANAGER,
            is_staff=True,
        )
        cust_user = User.objects.create_user(
            email="realbuyer@example.com",
            password="BuyerPassword123",
            full_name="Real Buyer",
            role=User.Role.CUSTOMER,
        )
        # Simulate non-customers having linked or matching-email Customer rows
        Customer.objects.create(
            user=self.admin,
            full_name=self.admin.full_name,
            email=self.admin.email,
        )
        Customer.objects.create(
            user=self.staff,
            full_name=self.staff.full_name,
            email=self.staff.email,
        )
        Customer.objects.create(
            full_name=manager.full_name,
            email=manager.email,
        )
        Customer.objects.create(
            user=cust_user,
            full_name="Real Buyer",
            email="realbuyer@example.com",
        )

        self.client.force_login(self.admin)
        resp = self.client.get(reverse("panel:customer-list"))
        self.assertEqual(resp.status_code, 200)
        listed_emails = {c.email for c in resp.context["customers"]}
        self.assertNotIn(self.admin.email, listed_emails)
        self.assertNotIn(self.staff.email, listed_emails)
        self.assertNotIn(manager.email, listed_emails)
        self.assertEqual(listed_emails, {"realbuyer@example.com", self.customer.email})
        self.assertNotContains(resp, self.staff.email)
        self.assertNotContains(resp, manager.email)
        self.assertContains(resp, "realbuyer@example.com")
        self.assertContains(resp, self.customer.email)

    def test_dashboard_kpis_order_statuses_roles_unsold_inventory_and_recent_sales(self):
        User.objects.create_user(
            email="mgr2@example.com",
            password="MgrPassword123",
            full_name="Manager Two",
            role=User.Role.MANAGER,
            is_staff=True,
        )
        User.objects.create_user(
            email="buyer2@example.com",
            password="BuyerPassword123",
            full_name="Buyer Two",
            role=User.Role.CUSTOMER,
        )
        for status_val in (
            Order.Status.PENDING,
            Order.Status.PROCESSING,
            Order.Status.SHIPPED,
            Order.Status.DELIVERED,
            Order.Status.CANCELLED,
        ):
            ord_obj = Order.objects.create(
                customer=self.customer,
                created_by=self.admin,
                status=status_val,
            )
            OrderItem.objects.create(
                order=ord_obj,
                product=self.product,
                quantity=1,
                unit_price=Decimal("75.00"),
            )
            ord_obj.recalculate_total()

        self.client.force_login(self.admin)
        resp = self.client.get(reverse("panel:dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Orders by Status")
        self.assertContains(resp, "Pending: <strong>1</strong>")
        self.assertContains(resp, "Processing: <strong>1</strong>")
        self.assertContains(resp, "Shipped: <strong>1</strong>")
        self.assertContains(resp, "Delivered: <strong>1</strong>")
        self.assertContains(resp, "Cancelled: <strong>1</strong>")
        self.assertContains(resp, "Users &amp; Roles")
        self.assertContains(resp, "Admin:")
        self.assertContains(resp, "Manager:")
        self.assertContains(resp, "Staff:")
        self.assertContains(resp, "Customer:")
        self.assertContains(resp, "Unsold Inventory")
        self.assertContains(resp, "unsold unit")
        self.assertContains(resp, "Recently Sold Products")
        self.assertContains(resp, self.product.name)
        self.assertContains(resp, "Visit Storefront")

    def test_customer_delete_removes_customer_orders_and_linked_customer_user(self):
        buyer_user = User.objects.create_user(
            email="deletebuyer@example.com",
            password="BuyerPassword123",
            full_name="Delete Buyer",
            role=User.Role.CUSTOMER,
        )
        linked_cust = Customer.objects.create(
            user=buyer_user,
            full_name="Delete Buyer",
            email="deletebuyer@example.com",
        )
        order = Order.objects.create(customer=linked_cust, created_by=self.admin)
        OrderItem.objects.create(
            order=order,
            product=self.product,
            quantity=1,
            unit_price=Decimal("75.00"),
        )
        order.recalculate_total()

        # Staff user with an accidental Customer row should NOT have their User account deleted
        staff_cust = Customer.objects.create(
            user=self.staff,
            full_name=self.staff.full_name,
            email=self.staff.email,
        )
        # Signed-in admin's own linked Customer profile is protected from self-deletion
        admin_cust = Customer.objects.create(
            user=self.admin,
            full_name=self.admin.full_name,
            email=self.admin.email,
        )

        self.client.force_login(self.admin)

        # Confirmation page warns about cascading orders and linked login account
        confirm_get = self.client.get(reverse("panel:customer-delete", args=[linked_cust.pk]))
        self.assertEqual(confirm_get.status_code, 200)
        self.assertContains(confirm_get, "1 associated order")
        self.assertContains(confirm_get, "deletebuyer@example.com")

        # Confirming delete removes customer, their orders, and linked customer User
        del_resp = self.client.post(
            reverse("panel:customer-delete", args=[linked_cust.pk]),
            follow=True,
        )
        self.assertRedirects(del_resp, reverse("panel:customer-list"))
        self.assertContains(del_resp, "Customer deleted successfully.")
        self.assertFalse(Customer.objects.filter(pk=linked_cust.pk).exists())
        self.assertFalse(Order.objects.filter(pk=order.pk).exists())
        self.assertFalse(User.objects.filter(pk=buyer_user.pk).exists())

        # Deleting staff customer record preserves staff User account
        staff_del = self.client.post(
            reverse("panel:customer-delete", args=[staff_cust.pk]),
            follow=True,
        )
        self.assertRedirects(staff_del, reverse("panel:customer-list"))
        self.assertFalse(Customer.objects.filter(pk=staff_cust.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.staff.pk).exists())

        # Self-linked customer profile cannot be deleted
        self_del = self.client.post(
            reverse("panel:customer-delete", args=[admin_cust.pk]),
            follow=True,
        )
        self.assertRedirects(self_del, reverse("panel:customer-list"))
        self.assertContains(self_del, "cannot delete the customer profile linked")
        self.assertTrue(Customer.objects.filter(pk=admin_cust.pk).exists())

    def test_product_list_stock_filters_match_dashboard_kpi_links(self):
        out_prod = Product.objects.create(
            category=self.category,
            name="Empty Stock Item",
            sku="OUT-001",
            price=Decimal("20.00"),
            stock=0,
            status=Product.Status.ACTIVE,
        )
        self.client.force_login(self.admin)

        low_resp = self.client.get(reverse("panel:product-list"), {"stock": "low"})
        self.assertEqual(low_resp.status_code, 200)
        self.assertEqual([p.pk for p in low_resp.context["products"]], [self.product.pk])

        out_resp = self.client.get(reverse("panel:product-list"), {"stock": "out"})
        self.assertEqual(out_resp.status_code, 200)
        self.assertEqual([p.pk for p in out_resp.context["products"]], [out_prod.pk])

        avail_resp = self.client.get(reverse("panel:product-list"), {"stock": "available"})
        self.assertEqual(avail_resp.status_code, 200)
        self.assertEqual(
            {p.pk for p in avail_resp.context["products"]},
            {self.product.pk, self.other_product.pk},
        )
