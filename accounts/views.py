from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.views import LoginView, LogoutView
from django.db import transaction
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic import FormView

from store.services import get_or_create_customer_for_user

from .forms import CustomerRegistrationForm, EmailLoginForm
from .throttle import AuthThrottleMixin

User = get_user_model()


class MainLoginView(AuthThrottleMixin, LoginView):
    """Unified login view routing staff to Admin Panel and customers to Storefront."""

    template_name = "accounts/login.html"
    auth_action = "login"
    authentication_form = EmailLoginForm
    redirect_authenticated_user = False

    def get_default_redirect_url(self):
        if self.request.user.is_staff:
            return reverse("panel:dashboard")
        return reverse("store:home")


class CustomerRegisterView(AuthThrottleMixin, FormView):
    """Public sign-up page registering visitors with a Customer account."""

    template_name = "accounts/register.html"
    auth_action = "register"
    form_class = CustomerRegistrationForm

    @transaction.atomic
    def form_valid(self, form):
        data = form.cleaned_data
        user = User.objects.create_user(
            email=data["email"],
            password=data["password"],
            full_name=data["full_name"].strip(),
            phone=data.get("phone", "").strip(),
            role=User.Role.CUSTOMER,
            is_staff=False,
            is_active=True,
        )
        get_or_create_customer_for_user(
            user,
            phone=data.get("phone", "").strip(),
            city=data.get("city", "").strip(),
            address=data.get("address", "").strip(),
        )
        login(self.request, user)
        messages.success(
            self.request,
            f"Welcome, {user.get_short_name()}! Your customer account is ready — add products to your cart to order.",
        )

        next_url = self.request.POST.get("next") or self.request.GET.get("next", "")
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={self.request.get_host()},
            require_https=self.request.is_secure(),
        ):
            return redirect(next_url)
        return redirect("store:home")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["next"] = self.request.POST.get("next") or self.request.GET.get("next", "")
        return context


class AdminLogoutView(LogoutView):
    """POST-only logout view returning users to the storefront home page."""

    next_page = "store:home"
