import logging
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from config.logging_handlers import SevenDayPurgingFileHandler
from config.middleware import UserErrorLoggingMiddleware

User = get_user_model()


class SevenDayLoggingAndErrorHandlingTests(TestCase):
    def test_seven_day_handler_purges_old_file_and_creates_new_one_after_7_days(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "logs" / "error.log"
            current_ts = 1_700_000_000

            with patch("config.logging_handlers.time.time", side_effect=lambda: current_ts):
                handler = SevenDayPurgingFileHandler(str(log_path), when="D", interval=7)
                logger = logging.getLogger("test.seven_day_logger")
                logger.handlers = [handler]
                logger.setLevel(logging.WARNING)
                logger.propagate = False

                logger.error("First error inside initial 7-day window")
                handler.flush()
                self.assertTrue(log_path.exists())
                self.assertIn("First error inside initial 7-day window", log_path.read_text(encoding="utf-8"))

                # Simulate 6 days passing + process restart -> existing file must be preserved
                current_ts += 6 * 86400
                handler.close()
                handler = SevenDayPurgingFileHandler(str(log_path), when="D", interval=7)
                logger.handlers = [handler]
                logger.error("Second error on day 6")
                handler.flush()

                text_day_6 = log_path.read_text(encoding="utf-8")
                self.assertIn("First error inside initial 7-day window", text_day_6)
                self.assertIn("Second error on day 6", text_day_6)

                # Simulate crossing the 7-day threshold -> old log deleted, fresh log created
                current_ts += 1 * 86400 + 5
                logger.error("Fresh error after 7 days")
                handler.flush()

                text_day_7 = log_path.read_text(encoding="utf-8")
                self.assertNotIn("First error inside initial 7-day window", text_day_7)
                self.assertNotIn("Second error on day 6", text_day_7)
                self.assertIn("Fresh error after 7 days", text_day_7)

                # Ensure only a single log file exists in logs/ (no stale rotated backups)
                files = [p.name for p in log_path.parent.iterdir()]
                self.assertEqual(files, ["error.log"])
                handler.close()
                logger.handlers = []

    def test_middleware_logs_404_user_errors_and_unhandled_exceptions(self):
        with self.assertLogs("app.errors", level="WARNING") as cm:
            resp_404 = self.client.get("/non-existent-store-page/")
            self.assertEqual(resp_404.status_code, 404)

        self.assertTrue(
            any("HTTP 404" in line and "/non-existent-store-page/" in line for line in cm.output)
        )

        # Verify unhandled exceptions are logged with traceback via process_exception
        rf = RequestFactory()
        request = rf.get("/boom/")
        middleware = UserErrorLoggingMiddleware(lambda req: None)
        with self.assertLogs("app.errors", level="ERROR") as exc_logs:
            try:
                raise RuntimeError("Unexpected checkout crash")
            except RuntimeError as exc:
                result = middleware.process_exception(request, exc)
        self.assertIsNone(result)
        self.assertTrue(
            any("Unhandled RuntimeError" in line and "Unexpected checkout crash" in line for line in exc_logs.output)
        )

    def test_middleware_logs_user_flash_error_without_consuming_it(self):
        admin = User.objects.create_superuser(
            email="adminlog@admin.com",
            password="AdminPassword123",
            full_name="Log Admin",
        )
        self.client.force_login(admin)
        with self.assertLogs("app.errors", level="WARNING") as cm:
            # Self-delete triggers messages.error and redirects back to user-list
            resp = self.client.post(reverse("panel:user-delete", args=[admin.pk]), follow=True)
        self.assertContains(resp, "cannot delete the currently signed-in account")
        self.assertTrue(
            any(
                "User error message" in line
                and "cannot delete the currently signed-in account" in line
                for line in cm.output
            )
        )

    @override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver", "localhost", "127.0.0.1"])
    def test_custom_404_page_and_favicon_work_in_production_mode(self):
        fav_resp = self.client.get("/favicon.ico")
        self.assertEqual(fav_resp.status_code, 200)
        self.assertEqual(fav_resp["Content-Type"], "image/svg+xml")

        not_found = self.client.get("/totally-missing-route/")
        self.assertEqual(not_found.status_code, 404)
        self.assertContains(not_found, "Page Not Found", status_code=404)
        self.assertContains(not_found, "Back to AuroraStore", status_code=404)


class DeploymentSafetyTests(TestCase):
    @override_settings(TRUSTED_PROXY_IPS=["10.0.0.1"])
    def test_client_address_respects_only_configured_peer(self):
        from .middleware import client_ip

        request = RequestFactory().get("/", HTTP_X_REAL_IP="192.0.2.15")
        self.assertEqual(client_ip(request), "127.0.0.1")
        request.META["REMOTE_ADDR"] = "10.0.0.1"
        self.assertEqual(client_ip(request), "192.0.2.15")
        request.META["HTTP_X_REAL_IP"] = "invalid"
        self.assertEqual(client_ip(request), "10.0.0.1")

    def test_log_omits_customer_identity_and_query_string(self):
        user = User.objects.create_user(email="private@example.org", full_name="Private")
        self.client.force_login(user)
        with self.assertLogs("app.errors", level="WARNING") as logs:
            self.client.get("/missing/?q=personal-search")
        text = " ".join(logs.output)
        self.assertNotIn(user.email, text)
        self.assertNotIn("personal-search", text)
        self.assertIn("/missing/", text)

    @override_settings(DEBUG=False)
    def test_seed_disabled_in_production(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command("seed_db")
