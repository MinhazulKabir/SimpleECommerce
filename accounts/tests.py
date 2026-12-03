from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from store.models import Customer

User = get_user_model()


class AuthenticationAndRegistrationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="admin@admin.com",
            password="admin@admin.com",
            full_name="System Admin",
        )
        self.customer_user = User.objects.create_user(
            email="buyer@example.com",
            password="Password123!",
            full_name="Existing Buyer",
            role=User.Role.CUSTOMER,
            is_staff=False,
        )

    def test_login_page_renders_with_mobile_viewport_and_register_link(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password"')
        self.assertContains(response, 'name="viewport"')
        self.assertContains(response, reverse("accounts:register"))

    def test_admin_login_case_insensitive_redirects_to_panel(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "ADMIN@admin.com", "password": "admin@admin.com"},
        )
        self.assertRedirects(response, reverse("panel:dashboard"))

        login_resp = self.client.get(reverse("accounts:login"))
        self.assertRedirects(login_resp, reverse("panel:dashboard"))

    def test_customer_registration_creates_user_and_customer_profile(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "Rahim Uddin",
                "email": "RAHIM@Example.com",
                "phone": "+880 1711-000111",
                "city": "Dhaka",
                "address": "Mirpur 10",
                "password": "BuyerPass123",
                "confirm_password": "BuyerPass123",
            },
        )
        self.assertRedirects(response, reverse("store:home"))

        user = User.objects.get(email="rahim@example.com")
        self.assertEqual(user.role, User.Role.CUSTOMER)
        self.assertFalse(user.is_staff)
        self.assertTrue(user.is_active)

        customer = Customer.objects.get(user=user)
        self.assertEqual(customer.email, "rahim@example.com")
        self.assertEqual(customer.city, "Dhaka")
        self.assertTrue(response.wsgi_request.user.is_authenticated)

    def test_customer_login_redirects_to_storefront_and_blocks_admin_panel(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "buyer@example.com", "password": "Password123!"},
        )
        self.assertRedirects(response, reverse("store:home"))

        panel_resp = self.client.get(reverse("panel:dashboard"), follow=True)
        self.assertRedirects(panel_resp, reverse("store:home"))
        self.assertContains(panel_resp, "does not have staff access")

    def test_logout_requires_post_and_redirects_to_storefront(self):
        self.client.force_login(self.admin)
        get_resp = self.client.get(reverse("accounts:logout"))
        self.assertEqual(get_resp.status_code, 405)

        post_resp = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(post_resp, reverse("store:home"))
