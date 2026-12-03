from django import forms

from .models import CourierSetting, CustomerAddress, Order


class CustomerAddressForm(forms.ModelForm):
    """Form allowing customers to save and edit named delivery addresses."""

    is_inside_dhaka = forms.TypedChoiceField(
        label="Delivery Area (Courier Charge)",
        choices=(),
        coerce=lambda value: value in (True, "True", "true", "1", "on", "inside"),
        widget=forms.RadioSelect(),
        initial="True",
    )

    class Meta:
        model = CustomerAddress
        fields = ("label", "phone", "city", "address_line", "is_inside_dhaka", "is_default")
        labels = {
            "label": "Address Label",
            "phone": "Contact Phone",
            "city": "City / District",
            "address_line": "Street Address",
            "is_inside_dhaka": "Delivery Area (Courier Charge)",
            "is_default": "Set as Default Address",
        }
        widgets = {
            "label": forms.TextInput(
                attrs={
                    "class": "form-input",
                    "list": "address-label-presets",
                    "placeholder": "Home Address, Office Address, Permanent Address...",
                }
            ),
            "phone": forms.TextInput(
                attrs={"class": "form-input", "placeholder": "+880 1700-000000"}
            ),
            "city": forms.TextInput(
                attrs={"class": "form-input", "placeholder": "e.g. Dhaka, Chattogram, Sylhet"}
            ),
            "address_line": forms.Textarea(
                attrs={
                    "class": "form-textarea",
                    "rows": 2,
                    "placeholder": "House, road, block, floor...",
                }
            ),
            "is_default": forms.CheckboxInput(attrs={"class": "form-checkbox"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        courier = CourierSetting.get_solo()
        self.fields["is_inside_dhaka"].choices = (
            ("True", f"Inside Dhaka (+${courier.inside_dhaka_charge:,.2f})"),
            ("False", f"Outside Dhaka (+${courier.outside_dhaka_charge:,.2f})"),
        )
        if not self.is_bound:
            if self.instance and self.instance.pk:
                self.initial["is_inside_dhaka"] = (
                    "True" if self.instance.is_inside_dhaka else "False"
                )
            elif "is_inside_dhaka" in self.initial:
                val = self.initial["is_inside_dhaka"]
                self.initial["is_inside_dhaka"] = (
                    "True" if val in (True, "True", "true", "1", "inside") else "False"
                )
            else:
                self.initial["is_inside_dhaka"] = "True"


class CheckoutForm(forms.Form):
    """Customer delivery, courier zone, and coupon confirmation form."""

    saved_address_id = forms.IntegerField(required=False, widget=forms.HiddenInput())
    phone = forms.CharField(
        label="Contact Phone",
        max_length=30,
        widget=forms.TextInput(
            attrs={
                "class": "form-input",
                "placeholder": "+880 1700-000000",
                "autocomplete": "tel",
            }
        ),
    )
    city = forms.CharField(
        label="City / District",
        max_length=100,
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
        widget=forms.Textarea(
            attrs={
                "class": "form-textarea",
                "rows": 2,
                "placeholder": "Full street address, apartment, area...",
                "autocomplete": "street-address",
            }
        ),
    )
    delivery_zone = forms.ChoiceField(
        label="Delivery Area (Courier Charge)",
        choices=Order.DeliveryZone.choices,
        initial=Order.DeliveryZone.INSIDE_DHAKA,
        widget=forms.RadioSelect(),
    )
    coupon_code = forms.CharField(
        label="Coupon Code (Optional)",
        max_length=40,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-input",
                "placeholder": "e.g. SAVE10",
            }
        ),
    )
    save_address_label = forms.CharField(
        label="Save This Address As (Optional)",
        max_length=60,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-input",
                "list": "address-label-presets",
                "placeholder": "Leave blank or type e.g. Office Address",
            }
        ),
    )
    notes = forms.CharField(
        label="Order Notes (Optional)",
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-textarea",
                "rows": 2,
                "placeholder": "Delivery instructions or gift note...",
            }
        ),
    )


class ProductReviewForm(forms.Form):
    """Verified-buyer rating and review comment form."""

    RATING_CHOICES = (
        (5, "5 Stars — Excellent"),
        (4, "4 Stars — Very Good"),
        (3, "3 Stars — Good"),
        (2, "2 Stars — Fair"),
        (1, "1 Star — Poor"),
    )

    rating = forms.TypedChoiceField(
        label="Your Rating",
        choices=RATING_CHOICES,
        coerce=int,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    comment = forms.CharField(
        label="Your Review",
        max_length=1200,
        widget=forms.Textarea(
            attrs={
                "class": "form-textarea",
                "rows": 3,
                "placeholder": "Share your experience with this product...",
            }
        ),
    )
