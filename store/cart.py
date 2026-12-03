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
        if not isinstance(raw_cart, dict):
            raw_cart = {}
            self.session[CART_SESSION_KEY] = raw_cart
        self._cart = raw_cart

    @staticmethod
    def _parse_key(key):
        raw = str(key)
        if ":" in raw:
            pid_part, size_part = raw.split(":", 1)
        else:
            pid_part, size_part = raw, ""
        if not pid_part.isdigit():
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

        self.session.modified = True
        return clamped_qty, was_capped, size

    def update_key(self, cart_key, product, quantity):
        """Update an exact cart key quantity (or remove if quantity <= 0)."""
        pid, _ = self._parse_key(cart_key)
        if pid != product.pk:
            return 0, False

        if quantity <= 0:
            self._cart.pop(cart_key, None)
            self.session.modified = True
            return 0, False

        remaining_stock = max(0, product.stock - self._other_sizes_qty(product.pk, cart_key))
        clamped_qty = min(int(quantity), remaining_stock)
        was_capped = clamped_qty < int(quantity)
        if clamped_qty <= 0:
            self._cart.pop(cart_key, None)
        else:
            self._cart[cart_key] = clamped_qty
        self.session.modified = True
        return clamped_qty, was_capped

    def remove(self, key_or_product_id):
        target = str(key_or_product_id)
        if target in self._cart:
            del self._cart[target]
            self.session.modified = True
            return

        if target.isdigit():
            pid_target = int(target)
            matching_keys = [
                k for k in list(self._cart.keys()) if self._parse_key(k)[0] == pid_target
            ]
            for k in matching_keys:
                del self._cart[k]
            if matching_keys:
                self.session.modified = True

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
        if CART_SESSION_KEY in self.session:
            del self.session[CART_SESSION_KEY]
            self.session.modified = True
        self.clear_coupon()
        self._cart = {}

    @property
    def total_quantity(self):
        return sum(max(0, int(qty)) for qty in self._cart.values())

    def items(self):
        """Return hydrated CartLine objects using a single Product query."""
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
            if product is None:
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
            self.session.modified = True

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
