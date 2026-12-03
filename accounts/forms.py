from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

User = get_user_model()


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
        min_length=6,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "placeholder": "Minimum 6 characters",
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
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise ValidationError("An account with this email already exists. Please sign in instead.")
        return email

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        confirm = cleaned.get("confirm_password")
        if password and confirm and password != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        return cleaned


class ProfileUpdateForm(forms.ModelForm):
    """Self-service profile editor for both Admin and Customer accounts."""

    new_password = forms.CharField(
        label="New Password (Optional)",
        required=False,
        min_length=6,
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
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Another account is already using this email address.")
        return email

    def clean(self):
        cleaned = super().clean()
        new_pw = cleaned.get("new_password")
        confirm_pw = cleaned.get("confirm_password")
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
