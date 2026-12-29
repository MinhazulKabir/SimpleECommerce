from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from panel.forms import PanelUserUpdateForm
from store.models import Customer

from .forms import CustomerRegistrationForm, ProfileUpdateForm
from .models import AuthWindow, User
from .throttle import reserve_attempt


class AccountSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            email="sample@example.org",
            full_name="Sample",
            role=User.Role.CUSTOMER,
            password="Original Password 43",
        )

    def test_validators_run_for_customer_and_panel_passwords(self):
        weak = "123456789012"
        signup = CustomerRegistrationForm(
            {
                "email": "new@example.org",
                "full_name": "New User",
                "password": weak,
                "confirm_password": weak,
            }
        )
        self.assertIn("password", signup.errors)
        reset = PanelUserUpdateForm({"new_password": weak}, instance=self.user)
        self.assertIn("new_password", reset.errors)

    def test_current_password_required_only_for_sensitive_changes(self):
        data = {"full_name": "Sample", "email": "changed@example.org"}
        self.client.force_login(self.user)
        response = self.client.post(reverse("store:profile"), data)
        self.assertContains(response, "Enter your current password")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "sample@example.org")
        self.assertFalse(Customer.objects.filter(email=data["email"]).exists())
        form = ProfileUpdateForm(
            {**data, "current_password": "Original Password 43"}, instance=self.user
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_offline_customer_record_stays_separate(self):
        customer = Customer.objects.create(full_name="Offline buyer", email="owner@example.org")
        form = CustomerRegistrationForm({"email": customer.email})
        self.assertIn("email", form.errors)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("store:profile")).status_code, 200)
        customer.refresh_from_db()
        self.assertIsNone(customer.user_id)

    def test_limit_returns_retry_header_then_expires(self):
        self.assertTrue(reserve_attempt("register:127.0.0.1", 10))
        AuthWindow.objects.update(attempts=10)
        response = self.client.post(reverse("accounts:register"))
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "900")
        AuthWindow.objects.update(expires_at=timezone.now())
        self.assertTrue(reserve_attempt("register:127.0.0.1", 10))
        self.assertEqual(AuthWindow.objects.get().attempts, 1)

    def test_csrf_and_authenticated_cache_policy(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(reverse("accounts:login")).status_code, 403)
        client.force_login(self.user)
        response = client.get(reverse("store:home"))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("script-src 'self'", response["Content-Security-Policy"])

    def test_staff_user_editor_excludes_customers_and_protects_superusers(self):
        root = User.objects.create_superuser(email="root@example.org", full_name="Root")
        manager = User.objects.create_user(
            email="admin@example.org",
            full_name="Admin",
            role=User.Role.ADMIN,
            is_staff=True,
        )
        self.client.force_login(manager)
        for target in (root, self.user):
            for action in ("user-update", "user-delete"):
                url = reverse("panel:" + action, args=[target.pk])
                self.assertEqual(self.client.get(url).status_code, 404)
