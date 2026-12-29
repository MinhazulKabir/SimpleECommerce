from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from store.models import Customer

User = get_user_model()


def validate_new_password(form, field):
    """Apply the configured Django validators to public and staff password changes."""
    data = form.cleaned_data
    password = data.get(field)
    if password:
        user = User(email=data.get("email", ""), full_name=data.get("full_name", ""))
        try:
            validate_password(password, user=user)
        except ValidationError as exc:
            form.add_error(field, exc)


def available_email(email, user_id=None):
    email = email.strip().lower()
    users = User.objects.filter(email=email)
    profiles = Customer.objects.filter(email=email)
    if user_id:
        users = users.exclude(pk=user_id)
        profiles = profiles.exclude(user_id=user_id)
    if users.exists() or profiles.exists():
        raise ValidationError("That email is unavailable. Sign in or contact the store.")
    return email


class EmailLoginForm(AuthenticationForm):
    """Email-based login form for both customers and staff/admin users."""

    username = forms.EmailField(
        label="Email Address",
        widget=forms.EmailInput(
            attrs={
                "class": "form-input",
                "placeholder": "you@example.com",
                "autocomplete": "email",
                "autofocus": True,
                "inputmode": "email",
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "placeholder": "Enter your password",
                "autocomplete": "current-password",
            }
        ),
    )

    error_messages = {
        "invalid_login": "Invalid email or password. Please check your credentials and try again.",
        "inactive": "This account has been deactivated.",
    }

    def clean_username(self):
        email = self.cleaned_data.get("username", "")
        return email.strip().lower()


class CustomerRegistrationForm(forms.Form):
    """Public registration form that registers users as store Customers."""

    full_name = forms.CharField(
        label="Full Name",
        max_length=150,
        widget=forms.TextInput(
            attrs={
                "class": "form-input",
                "placeholder": "e.g. Nadia Karim",
                "autocomplete": "name",
            }
        ),
    )
    email = forms.EmailField(
        label="Email Address",
        max_length=255,
        widget=forms.EmailInput(
            attrs={
                "class": "form-input",
                "placeholder": "you@example.com",
                "autocomplete": "email",
                "inputmode": "email",
            }
        ),
    )
    phone = forms.CharField(
        label="Phone Number",
        max_length=30,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-input",
                "placeholder": "+880 1700-000000",
                "autocomplete": "tel",
            }
        ),
    )
    city = forms.CharField(
        label="City",
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-input",
                "placeholder": "e.g. Dhaka",
                "autocomplete": "address-level2",
            }
        ),
    )
    address = forms.CharField(
        label="Delivery Address",
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-textarea",
                "rows": 2,
                "placeholder": "House, road, area...",
                "autocomplete": "street-address",
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        max_length=256,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "placeholder": "At least 12 characters",
                "autocomplete": "new-password",
            }
        ),
    )
    confirm_password = forms.CharField(
        label="Confirm Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "placeholder": "Re-enter password",
                "autocomplete": "new-password",
            }
        ),
    )

    def clean_email(self):
        return available_email(self.cleaned_data["email"])

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        confirm = cleaned.get("confirm_password")
        validate_new_password(self, "password")
        if password and confirm and password != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        return cleaned


class ProfileUpdateForm(forms.ModelForm):
    """Self-service profile editor for both Admin and Customer accounts."""

    current_password = forms.CharField(
        label="Current password",
        help_text="Required when changing your email or password.",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"class": "form-input", "autocomplete": "current-password"}),
    )
    new_password = forms.CharField(
        label="New Password (Optional)",
        required=False,
        max_length=256,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "placeholder": "Leave blank to keep current password",
                "autocomplete": "new-password",
            }
        ),
    )
    confirm_password = forms.CharField(
        label="Confirm New Password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "placeholder": "Re-enter new password",
                "autocomplete": "new-password",
            }
        ),
    )

    class Meta:
        model = User
        fields = ("full_name", "email", "phone")
        widgets = {
            "full_name": forms.TextInput(attrs={"class": "form-input", "autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"class": "form-input", "autocomplete": "email"}),
            "phone": forms.TextInput(attrs={"class": "form-input", "autocomplete": "tel"}),
        }

    def clean_email(self):
        return available_email(self.cleaned_data["email"], self.instance.pk)

    def clean(self):
        cleaned = super().clean()
        new_pw = cleaned.get("new_password")
        confirm_pw = cleaned.get("confirm_password")
        changing_email = cleaned.get("email", self.instance.email) != self.instance.email
        if new_pw or changing_email:
            current = cleaned.get("current_password")
            if not current or not self.instance.check_password(current):
                self.add_error("current_password", "Enter your current password to confirm this change.")
        validate_new_password(self, "new_password")
        if new_pw and new_pw != confirm_pw:
            self.add_error("confirm_password", "New passwords do not match.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        new_pw = self.cleaned_data.get("new_password")
        if new_pw:
            user.set_password(new_pw)
        if commit:
            user.save()
        return user
