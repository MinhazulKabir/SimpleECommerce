from dataclasses import dataclass
from decimal import Decimal

from store.models import Coupon, CourierSetting, Order, Product

CART_SESSION_KEY = "store_cart"
COUPON_SESSION_KEY = "store_coupon"


@dataclass
class CartLine:
    key: str
    product: Product
    selected_size: str
    quantity: int
    unit_price: Decimal
    original_price: Decimal
    line_total: Decimal


class Cart:
    """Session-backed shopping cart supporting sizes, coupons, and courier totals."""

    def __init__(self, request):
        self.session = request.session
        raw_cart = self.session.get(CART_SESSION_KEY)
        self._cart = raw_cart if isinstance(raw_cart, dict) else {}
        self._lines = None

    def _save(self):
        self._lines = None
        if self._cart:
            self.session[CART_SESSION_KEY] = self._cart
        else:
            self.session.pop(CART_SESSION_KEY, None)

    def line_key(self, product_id, requested_key="", size=""):
        """Resolve only existing lines belonging to this product."""
        if requested_key:
            if requested_key in self._cart and self._parse_key(requested_key)[0] == product_id:
                return requested_key
            return None
        if size:
            key = self._make_key(product_id, size)
            return key if key in self._cart else None
        return next((key for key in self._cart if self._parse_key(key)[0] == product_id), None)

    def quantity(self, key):
        return self._cart.get(key, 0)

    @staticmethod
    def _parse_key(key):
        raw = str(key)
        if ":" in raw:
            pid_part, size_part = raw.split(":", 1)
        else:
            pid_part, size_part = raw, ""
        if len(pid_part) > 19 or not pid_part.isascii() or not pid_part.isdigit():
            return None, ""
        return int(pid_part), size_part

    @staticmethod
    def _make_key(product_id, selected_size=""):
        return f"{product_id}:{selected_size}" if selected_size else str(product_id)

    @staticmethod
    def resolve_size(product, requested_size=""):
        sizes = product.size_list
        if not sizes:
            return ""
        cleaned = (requested_size or "").strip()
        if cleaned in sizes:
            return cleaned
        return sizes[0]

    def _other_sizes_qty(self, product_id, exclude_key):
        total = 0
        for key, qty in self._cart.items():
            if key == exclude_key:
                continue
            pid, _ = self._parse_key(key)
            if pid == product_id:
                total += max(0, int(qty))
        return total

    def add(self, product, quantity=1, selected_size="", replace_quantity=False):
        """Add or update a product (+ optional size) in cart, clamped to stock."""
        if not product.is_available:
            return 0, False, ""

        size = self.resolve_size(product, selected_size)
        key = self._make_key(product.pk, size)
        qty = max(1, int(quantity))

        current_qty = int(self._cart.get(key, 0))
        target_qty = qty if replace_quantity else current_qty + qty
        remaining_stock = max(0, product.stock - self._other_sizes_qty(product.pk, key))
        clamped_qty = min(target_qty, remaining_stock)
        was_capped = clamped_qty < target_qty

        if clamped_qty <= 0:
            self._cart.pop(key, None)
        else:
            self._cart[key] = clamped_qty

        self._save()
        return clamped_qty, was_capped, size

    def update_key(self, cart_key, product, quantity):
        """Update an exact cart key quantity (or remove if quantity <= 0)."""
        if not cart_key or not self.line_key(product.pk, cart_key):
            return 0, False

        if quantity <= 0:
            self.remove(cart_key)
            return 0, False

        remaining_stock = max(0, product.stock - self._other_sizes_qty(product.pk, cart_key))
        clamped_qty = min(int(quantity), remaining_stock)
        was_capped = clamped_qty < int(quantity)
        if clamped_qty <= 0:
            self._cart.pop(cart_key, None)
        else:
            self._cart[cart_key] = clamped_qty
        self._save()
        return clamped_qty, was_capped

    def remove(self, key):
        if key in self._cart:
            del self._cart[key]
            self._save()

    def remove_product(self, product_id):
        keys = [key for key in self._cart if self._parse_key(key)[0] == product_id]
        for key in keys:
            del self._cart[key]
        if keys:
            self._save()

    def get_coupon_code(self):
        return (self.session.get(COUPON_SESSION_KEY) or "").strip().upper()

    def set_coupon_code(self, code):
        cleaned = (code or "").strip().upper()
        if cleaned:
            self.session[COUPON_SESSION_KEY] = cleaned
        else:
            self.session.pop(COUPON_SESSION_KEY, None)
        self.session.modified = True

    def clear_coupon(self):
        if COUPON_SESSION_KEY in self.session:
            del self.session[COUPON_SESSION_KEY]
            self.session.modified = True

    def clear(self):
        self.clear_coupon()
        self._cart = {}
        self._save()

    @property
    def total_quantity(self):
        return sum(max(0, int(qty)) for qty in self._cart.values())

    def items(self):
        """Reuse one product query per cart instance until a mutation."""
        if self._lines is None:
            self._lines = self._load_lines()
        return self._lines

    def _load_lines(self):
        if not self._cart:
            return []

        parsed_entries = []
        product_ids = set()
        stale_keys = []

        for key, raw_qty in self._cart.items():
            pid, size = self._parse_key(key)
            if pid is None:
                stale_keys.append(key)
                continue
            parsed_entries.append((key, pid, size, raw_qty))
            product_ids.add(pid)

        products = (
            Product.objects.select_related("category")
            .filter(id__in=product_ids, status=Product.Status.ACTIVE, stock__gt=0)
            .in_bulk()
        )

        lines = []
        allocated_by_product = {}
        for key, pid, size, raw_qty in parsed_entries:
            product = products.get(pid)
            if product is None or size != self.resolve_size(product, size):
                stale_keys.append(key)
                continue

            already_used = allocated_by_product.get(pid, 0)
            available_left = max(0, product.stock - already_used)
            qty = min(max(1, int(raw_qty)), available_left)
            if qty <= 0:
                stale_keys.append(key)
                continue

            allocated_by_product[pid] = already_used + qty
            if qty != raw_qty:
                self._cart[key] = qty
                self.session.modified = True

            unit_price = product.effective_price
            lines.append(
                CartLine(
                    key=key,
                    product=product,
                    selected_size=size,
                    quantity=qty,
                    unit_price=unit_price,
                    original_price=product.price,
                    line_total=unit_price * qty,
                )
            )

        if stale_keys:
            for key in stale_keys:
                self._cart.pop(key, None)
            self._save()

        return lines

    def product_summary_map(self):
        """Return {product_id: {'quantity': int, 'total': Decimal}} across sizes."""
        summary = {}
        for line in self.items():
            entry = summary.setdefault(
                line.product.pk,
                {"quantity": 0, "total": Decimal("0.00")},
            )
            entry["quantity"] += line.quantity
            entry["total"] += line.line_total
        return summary

    @property
    def subtotal(self):
        return sum((line.line_total for line in self.items()), Decimal("0.00"))

    def pricing_summary(self, delivery_zone=Order.DeliveryZone.INSIDE_DHAKA):
        """Compute subtotal, validated coupon discount, courier charge, and payable total."""
        subtotal = self.subtotal
        courier_setting = CourierSetting.get_solo()
        courier_charge = (
            courier_setting.charge_for_zone(delivery_zone)
            if subtotal > Decimal("0.00")
            else Decimal("0.00")
        )

        coupon = None
        discount = Decimal("0.00")
        coupon_error = ""
        code = self.get_coupon_code()

        if code and subtotal > Decimal("0.00"):
            coupon = Coupon.objects.filter(code=code).first()
            if coupon is None:
                coupon_error = f"Coupon '{code}' was not found."
                self.clear_coupon()
                code = ""
            else:
                try:
                    coupon.validate_for_subtotal(subtotal)
                    discount = coupon.calculate_discount(subtotal)
                except ValueError as exc:
                    coupon_error = str(exc)
                    self.clear_coupon()
                    coupon = None
                    code = ""

        grand_total = max(Decimal("0.00"), subtotal - discount) + courier_charge
        return {
            "subtotal": subtotal,
            "coupon": coupon,
            "coupon_code": code,
            "coupon_error": coupon_error,
            "discount": discount,
            "courier_setting": courier_setting,
            "courier_charge": courier_charge,
            "grand_total": grand_total,
        }
