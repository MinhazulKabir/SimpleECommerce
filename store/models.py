import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import DecimalField, ExpressionWrapper, F, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.text import slugify


def _schedule_file_delete(storage, file_name):
    """Delete a stored file after the surrounding DB transaction commits."""
    if not file_name:
        return

    def _delete():
        if storage.exists(file_name):
            storage.delete(file_name)

    transaction.on_commit(_delete)


class TimeStampedModel(models.Model):
    """Abstract base model providing creation and update timestamps."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Category(TimeStampedModel):
    """Product category for organizing catalog inventory."""

    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True, blank=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name) or "category"
            candidate = base_slug
            counter = 1
            while Category.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                counter += 1
                candidate = f"{base_slug}-{counter}"
            self.slug = candidate
        super().save(*args, **kwargs)


class Product(TimeStampedModel):
    """Inventory item managed inside the store."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        DRAFT = "draft", "Draft"
        ARCHIVED = "archived", "Archived"

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )
    name = models.CharField(max_length=180, db_index=True)
    sku = models.CharField(max_length=64, unique=True)
    image = models.ImageField(upload_to="products/", blank=True, null=True)
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    discount_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("95.00")),
        ],
        help_text="Optional special discount % (e.g. 15 for 15% OFF). Leave blank for regular price.",
    )
    available_sizes = models.CharField(
        max_length=255,
        blank=True,
        help_text="Optional comma-separated sizes (e.g. M, L, XL or 1m, 2m, 3m or 100gm, 200gm).",
    )
    stock = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=10)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    description = models.TextField(blank=True)
    product_details = models.TextField(
        blank=True,
        verbose_name="Product details",
        help_text="Rich formatted product specifications and details.",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["category", "status"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.sku})"

    def save(self, *args, **kwargs):
        if self.sku:
            self.sku = self.sku.strip().upper()
        if self.available_sizes:
            cleaned = [s.strip() for s in self.available_sizes.split(",") if s.strip()]
            self.available_sizes = ", ".join(cleaned)

        old_image_name = None
        storage = self.image.storage
        if self.pk:
            old_image_name = (
                Product.objects.filter(pk=self.pk).values_list("image", flat=True).first()
            )

        super().save(*args, **kwargs)

        new_image_name = self.image.name if self.image else ""
        if old_image_name and old_image_name != new_image_name:
            _schedule_file_delete(storage, old_image_name)

    def delete(self, *args, **kwargs):
        image_name = self.image.name if self.image else ""
        storage = self.image.storage
        result = super().delete(*args, **kwargs)
        if image_name:
            _schedule_file_delete(storage, image_name)
        return result

    @property
    def size_list(self):
        if not self.available_sizes:
            return []
        return [s.strip() for s in self.available_sizes.split(",") if s.strip()]

    @property
    def has_special_discount(self):
        return bool(self.discount_percent is not None and self.discount_percent > 0)

    @staticmethod
    def price_sort_expression():
        # Omitting the common divisor keeps cents intact on SQLite.
        return F("price") * (Decimal("100") - Coalesce("discount_percent", Decimal("0")))

    @property
    def effective_price(self):
        if self.has_special_discount:
            discounted = (
                self.price
                * (Decimal("100.00") - self.discount_percent)
                / Decimal("100.00")
            )
            return discounted.quantize(Decimal("0.01"))
        return self.price

    @property
    def discount_label(self):
        if not self.has_special_discount:
            return ""
        val = self.discount_percent
        if val == val.to_integral_value():
            return f"{int(val)}% OFF"
        return f"{val}% OFF"

    @property
    def is_out_of_stock(self):
        return self.stock == 0

    @property
    def is_low_stock(self):
        return 0 < self.stock <= self.low_stock_threshold

    @property
    def stock_value(self):
        return self.price * self.stock

    @property
    def is_available(self):
        return self.status == self.Status.ACTIVE and self.stock > 0


class Customer(TimeStampedModel):
    """Store customer profile, optionally linked to a registered User account."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="customer_profile",
    )
    full_name = models.CharField(max_length=150, db_index=True)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=30, blank=True)
    city = models.CharField(max_length=100, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name} ({self.email})"

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
        super().save(*args, **kwargs)


class CustomerAddress(TimeStampedModel):
    """Saved delivery addresses for a customer (Home, Office, Permanent, etc.)."""

    class PresetLabel(models.TextChoices):
        HOME = "Home Address", "Home Address"
        OFFICE = "Office Address", "Office Address"
        PERMANENT = "Permanent Address", "Permanent Address"
        OTHER = "Other Address", "Other Address"

    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="addresses",
    )
    label = models.CharField(max_length=60, default=PresetLabel.HOME)
    phone = models.CharField(max_length=30, blank=True)
    city = models.CharField(max_length=100)
    address_line = models.TextField()
    is_inside_dhaka = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_default", "-updated_at"]

    def __str__(self):
        return f"{self.label}: {self.city}"

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if self.is_default:
                CustomerAddress.objects.filter(
                    customer=self.customer, is_default=True
                ).exclude(pk=self.pk).update(is_default=False)
            super().save(*args, **kwargs)


class CourierSetting(models.Model):
    """Singleton configuration for Inside Dhaka and Outside Dhaka courier charges."""

    inside_dhaka_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("80.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    outside_dhaka_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("150.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Courier Setting"
        verbose_name_plural = "Courier Settings"

    def __str__(self):
        return f"Dhaka: {self.inside_dhaka_charge} | Outside: {self.outside_dhaka_charge}"

    @classmethod
    def get_solo(cls):
        setting, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                "inside_dhaka_charge": Decimal("80.00"),
                "outside_dhaka_charge": Decimal("150.00"),
            },
        )
        return setting

    def charge_for_zone(self, delivery_zone):
        if delivery_zone == Order.DeliveryZone.OUTSIDE_DHAKA:
            return self.outside_dhaka_charge
        return self.inside_dhaka_charge


class Coupon(TimeStampedModel):
    """Promotional discount coupon usable during customer checkout."""

    class DiscountType(models.TextChoices):
        PERCENT = "percent", "Percentage (%)"
        FIXED = "fixed", "Fixed Amount"

    code = models.CharField(max_length=40, unique=True)
    discount_type = models.CharField(
        max_length=16,
        choices=DiscountType.choices,
        default=DiscountType.PERCENT,
    )
    discount_value = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    min_order_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    max_discount_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Optional cap for percentage coupons.",
    )
    valid_from = models.DateTimeField(null=True, blank=True)
    valid_until = models.DateTimeField(null=True, blank=True)
    usage_limit = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Leave blank for unlimited uses.",
    )
    times_used = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.code

    def save(self, *args, **kwargs):
        if self.code:
            self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def validate_for_subtotal(self, subtotal):
        """Raise ValueError with a descriptive reason if the coupon cannot be applied."""
        now = timezone.now()
        if not self.is_active:
            raise ValueError(f"Coupon '{self.code}' is inactive.")
        if self.valid_from and now < self.valid_from:
            raise ValueError(f"Coupon '{self.code}' is not active yet.")
        if self.valid_until and now > self.valid_until:
            raise ValueError(f"Coupon '{self.code}' has expired.")
        if self.usage_limit is not None and self.times_used >= self.usage_limit:
            raise ValueError(f"Coupon '{self.code}' has reached its maximum usage limit.")
        if subtotal < self.min_order_amount:
            raise ValueError(
                f"Coupon '{self.code}' requires a minimum order of ${self.min_order_amount:,.2f}."
            )

    def calculate_discount(self, subtotal):
        if subtotal <= Decimal("0.00"):
            return Decimal("0.00")
        if self.discount_type == self.DiscountType.PERCENT:
            pct = min(self.discount_value, Decimal("100.00"))
            discount = (subtotal * pct / Decimal("100.00")).quantize(Decimal("0.01"))
            if self.max_discount_amount is not None:
                discount = min(discount, self.max_discount_amount)
        else:
            discount = self.discount_value
        return min(discount, subtotal).quantize(Decimal("0.01"))


class Order(TimeStampedModel):
    """Customer order containing line items, coupon discount, and courier charge."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        SHIPPED = "shipped", "Shipped"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    class PaymentStatus(models.TextChoices):
        UNPAID = "unpaid", "Unpaid"
        PAID = "paid", "Paid"
        REFUNDED = "refunded", "Refunded"

    class DeliveryZone(models.TextChoices):
        INSIDE_DHAKA = "inside_dhaka", "Inside Dhaka"
        OUTSIDE_DHAKA = "outside_dhaka", "Outside Dhaka"

    order_number = models.CharField(max_length=32, unique=True, editable=False)
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="orders",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_orders",
    )
    coupon = models.ForeignKey(
        Coupon,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    coupon_code = models.CharField(max_length=40, blank=True)
    delivery_zone = models.CharField(
        max_length=20,
        choices=DeliveryZone.choices,
        default=DeliveryZone.INSIDE_DHAKA,
    )
    shipping_phone = models.CharField(max_length=30, blank=True)
    shipping_city = models.CharField(max_length=100, blank=True)
    shipping_address = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.UNPAID,
        db_index=True,
    )
    subtotal_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    discount_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    courier_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "payment_status"]),
        ]

    def __str__(self):
        return self.order_number

    @staticmethod
    def generate_order_number():
        stamp = timezone.now().strftime("%Y%m%d")
        token = uuid.uuid4().hex[:6].upper()
        return f"ORD-{stamp}-{token}"

    def save(self, *args, **kwargs):
        if not self.order_number:
            self.order_number = self.generate_order_number()
        super().save(*args, **kwargs)

    def recalculate_total(self, commit=True):
        """Recompute subtotal, discount, and grand total cleanly."""
        line_expr = ExpressionWrapper(
            F("quantity") * F("unit_price"),
            output_field=DecimalField(max_digits=12, decimal_places=2),
        )
        aggregated = self.items.aggregate(total=Sum(line_expr))
        subtotal = aggregated["total"] or Decimal("0.00")
        self.subtotal_amount = subtotal

        if self.coupon_id and self.coupon:
            self.discount_amount = self.coupon.calculate_discount(subtotal)
            if not self.coupon_code:
                self.coupon_code = self.coupon.code
        else:
            self.discount_amount = min(self.discount_amount or Decimal("0.00"), subtotal)

        courier = self.courier_charge or Decimal("0.00")
        self.total_amount = max(Decimal("0.00"), subtotal - self.discount_amount) + courier

        if commit and self.pk:
            Order.objects.filter(pk=self.pk).update(
                subtotal_amount=self.subtotal_amount,
                discount_amount=self.discount_amount,
                coupon_code=self.coupon_code,
                courier_charge=courier,
                total_amount=self.total_amount,
                updated_at=timezone.now(),
            )
        return self.total_amount


class OrderItem(models.Model):
    """Individual line item within a customer order."""

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    selected_size = models.CharField(max_length=64, blank=True, default="")
    quantity = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "product", "selected_size"],
                name="unique_order_product_size",
            ),
        ]

    def __str__(self):
        size_part = f" ({self.selected_size})" if self.selected_size else ""
        return f"{self.product.name}{size_part} × {self.quantity}"

    def save(self, *args, **kwargs):
        if self.unit_price is None and self.product_id:
            self.unit_price = self.product.effective_price
        super().save(*args, **kwargs)

    @property
    def line_total(self):
        if self.quantity is None or self.unit_price is None:
            return Decimal("0.00")
        return self.quantity * self.unit_price


class ProductReview(TimeStampedModel):
    """Verified buyer rating and review for a product."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="product_reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(max_length=1200)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "user"],
                name="unique_product_user_review",
            ),
        ]

    def __str__(self):
        return f"{self.product.name} - {self.rating}★ by {self.user.get_full_name()}"


class WishlistItem(TimeStampedModel):
    """Saved favorite product for a user."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="wishlist_items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="wishlisted_by",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "product"],
                name="unique_user_wishlist_product",
            ),
        ]

    def __str__(self):
        return f"{self.user.email} -> {self.product.name}"
