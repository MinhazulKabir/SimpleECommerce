from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from accounts.forms import available_email, validate_new_password
from store.models import (
    Category,
    Coupon,
    CourierSetting,
    Customer,
    Order,
    OrderItem,
    Product,
)
from store.sanitize import sanitize_rich_html

from .uploads import ProductImageField

User = get_user_model()


class StyledFormMixin:
    """Apply consistent responsive form classes to every field widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            existing_classes = widget.attrs.get("class", "")
            if isinstance(widget, forms.CheckboxInput):
                css_class = "form-checkbox"
            elif isinstance(widget, forms.FileInput):
                css_class = "form-file"
            elif isinstance(widget, forms.Select):
                css_class = "form-select"
            elif isinstance(widget, forms.Textarea):
                css_class = "form-textarea"
                if widget.attrs.get("rows") in (None, "10", 10):
                    widget.attrs["rows"] = 3
            else:
                css_class = "form-input"

            if css_class not in existing_classes.split():
                widget.attrs["class"] = f"{existing_classes} {css_class}".strip()


class CategoryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name", "slug", "description", "is_active")
        help_texts = {
            "slug": "Leave blank to auto-generate a URL-friendly slug.",
        }


class RichTextWidget(forms.Textarea):
    def format_value(self, value):
        # The browser editor hydrates its editable surface from this text, even
        # when another field failed validation and the form is being redisplayed.
        return sanitize_rich_html(value)


class ProductForm(StyledFormMixin, forms.ModelForm):
    image = ProductImageField(
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        help_text="JPEG, PNG or WebP up to 5 MB and 16 megapixels.",
    )

    class Meta:
        model = Product
        fields = (
            "image",
            "category",
            "name",
            "sku",
            "price",
            "discount_percent",
            "available_sizes",
            "stock",
            "low_stock_threshold",
            "status",
            "description",
            "product_details",
        )
        labels = {
            "product_details": "Product details",
        }
        widgets = {
            "available_sizes": forms.TextInput(
                attrs={"placeholder": "e.g. M, L, XL  or  1m, 2m, 3m  or  100gm, 200gm"}
            ),
            "discount_percent": forms.NumberInput(
                attrs={"min": "0", "max": "95", "step": "0.01", "placeholder": "Optional % e.g. 15"}
            ),
            "product_details": RichTextWidget(attrs={"data-rich-editor": "true", "rows": 8}),
        }

    def clean_sku(self):
        return self.cleaned_data["sku"].strip().upper()

    def clean_available_sizes(self):
        sizes = [s.strip() for s in self.cleaned_data["available_sizes"].split(",") if s.strip()]
        if any(len(size) > 64 for size in sizes):
            raise ValidationError("Each product option must fit within 64 characters.")
        return ", ".join(dict.fromkeys(sizes))

    def clean_product_details(self):
        return sanitize_rich_html(self.cleaned_data.get("product_details", ""))


class CustomerForm(StyledFormMixin, forms.ModelForm):
    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if self.instance.user_id and email != self.instance.email:
            raise ValidationError("Linked customers must change email from their own profile.")
        if not self.instance.user_id and User.objects.filter(email=email).exists():
            raise ValidationError("This email belongs to an existing login.")
        return email

    class Meta:
        model = Customer
        fields = ("full_name", "email", "phone", "city", "address", "is_active")


class CouponForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Coupon
        fields = (
            "code",
            "discount_type",
            "discount_value",
            "min_order_amount",
            "max_discount_amount",
            "valid_from",
            "valid_until",
            "usage_limit",
            "is_active",
        )
        widgets = {
            "code": forms.TextInput(attrs={"placeholder": "e.g. SAVE15"}),
            "valid_from": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "valid_until": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for dt_field in ("valid_from", "valid_until"):
            self.fields[dt_field].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S"]


class CourierSettingForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = CourierSetting
        fields = ("inside_dhaka_charge", "outside_dhaka_charge")
        labels = {
            "inside_dhaka_charge": "Inside Dhaka Courier Charge",
            "outside_dhaka_charge": "Outside Dhaka Courier Charge",
        }


class OrderForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Order
        fields = (
            "customer",
            "status",
            "payment_status",
            "delivery_zone",
            "courier_charge",
            "shipping_phone",
            "shipping_city",
            "shipping_address",
            "notes",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["courier_charge"].required = False
        self.fields["courier_charge"].help_text = "Auto-filled from Courier Settings if left blank."


class OrderItemForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = OrderItem
        fields = ("product", "selected_size", "quantity", "unit_price")
        widgets = {
            "selected_size": forms.TextInput(attrs={"placeholder": "Optional size"}),
            "quantity": forms.NumberInput(attrs={"min": 1, "step": 1}),
            "unit_price": forms.NumberInput(attrs={"min": "0.00", "step": "0.01"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.select_related("category").order_by("name")
        self.fields["unit_price"].required = False
        self.fields["unit_price"].help_text = "Auto-filled if left blank."


class BaseOrderItemFormSet(BaseInlineFormSet):
    """Enforce at least one active order line item alongside model unique validation."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return

        active_items = sum(
            1
            for form in self.forms
            if form.cleaned_data
            and not form.cleaned_data.get("DELETE")
            and form.cleaned_data.get("product")
        )
        if active_items == 0:
            raise ValidationError("An order must contain at least one product item.")


OrderItemFormSet = inlineformset_factory(
    Order,
    OrderItem,
    form=OrderItemForm,
    formset=BaseOrderItemFormSet,
    extra=1,
    can_delete=True,
)


class StaffAccountForm(StyledFormMixin, forms.ModelForm):
    def clean_email(self):
        return available_email(self.cleaned_data["email"], self.instance.pk)


class PanelUserCreateForm(StaffAccountForm):
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        max_length=256,
        strip=False,
        help_text="At least 12 characters.",
    )
    confirm_password = forms.CharField(
        label="Confirm Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = ("email", "full_name", "role", "phone", "is_staff", "is_active")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = [c for c in User.Role.choices if c[0] != User.Role.CUSTOMER]

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        confirm = cleaned.get("confirm_password")
        validate_new_password(self, "password")
        if password and confirm and password != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
        return user


class PanelUserUpdateForm(StaffAccountForm):
    new_password = forms.CharField(
        label="Reset Password (Optional)",
        required=False,
        max_length=256,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Leave blank to keep the existing password.",
    )

    class Meta:
        model = User
        fields = ("email", "full_name", "role", "phone", "is_staff", "is_active")

    def __init__(self, *args, current_user=None, **kwargs):
        self.current_user = current_user
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = [c for c in User.Role.choices if c[0] != User.Role.CUSTOMER]

    def clean(self):
        cleaned = super().clean()
        validate_new_password(self, "new_password")
        if self.current_user and self.instance.pk == self.current_user.pk:
            if (
                cleaned.get("new_password")
                or cleaned.get("email", self.instance.email) != self.instance.email
            ):
                raise ValidationError("Use My Profile to change your own password or email.")
            if cleaned.get("role") != self.instance.role:
                self.add_error("role", "You cannot change your own role.")
            if not cleaned.get("is_active"):
                self.add_error("is_active", "You cannot deactivate your own active account.")
            if not cleaned.get("is_staff"):
                self.add_error("is_staff", "You cannot remove your own staff access.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        new_password = self.cleaned_data.get("new_password")
        if new_password:
            user.set_password(new_password)
        if commit:
            user.save()
        return user
