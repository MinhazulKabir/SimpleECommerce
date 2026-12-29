from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, F, Q
from django.db.models.functions import Coalesce
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import ListView

from accounts.forms import CustomerRegistrationForm, EmailLoginForm, ProfileUpdateForm

from .cart import Cart
from .forms import CheckoutForm, CustomerAddressForm, ProductReviewForm
from .models import (
    Coupon,
    CourierSetting,
    CustomerAddress,
    Order,
    Product,
    ProductReview,
    WishlistItem,
)
from .pdf import generate_order_pdf
from .sanitize import sanitize_rich_html
from .services import (
    get_or_create_customer_for_user,
    place_customer_order,
    user_has_purchased_product,
)


def _safe_redirect_target(request, fallback="store:home"):
    target = request.POST.get("next") or request.GET.get("next", "")
    if target and url_has_allowed_host_and_scheme(
        target,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return target
    return fallback


def _is_ajax(request):
    return request.headers.get("X-Requested-With") == "XMLHttpRequest"


def _serialize_cart_payload(cart, product_id=None, message="", ok=True):
    lines = cart.items()
    summary = {}
    serialized_items = []
    subtotal = Decimal("0.00")

    for line in lines:
        subtotal += line.line_total
        entry = summary.setdefault(
            line.product.pk,
            {"quantity": 0, "total": Decimal("0.00")},
        )
        entry["quantity"] += line.quantity
        entry["total"] += line.line_total
        serialized_items.append(
            {
                "key": line.key,
                "product_id": line.product.pk,
                "name": line.product.name,
                "selected_size": line.selected_size,
                "quantity": line.quantity,
                "stock": line.product.stock,
                "unit_price": f"${line.unit_price:,.2f}",
                "line_total": f"${line.line_total:,.2f}",
                "image_url": line.product.image.url if line.product.image else "",
                "detail_url": reverse("store:product-detail", args=[line.product.pk]),
                "update_url": reverse("store:cart-update", args=[line.product.pk]),
                "remove_url": reverse("store:cart-remove", args=[line.product.pk]),
            }
        )

    product_entry = summary.get(product_id, {"quantity": 0, "total": Decimal("0.00")})
    return {
        "ok": ok,
        "message": message,
        "cart_count": cart.total_quantity,
        "cart_subtotal": f"${subtotal:,.2f}",
        "product_id": product_id,
        "product_cart_qty": product_entry["quantity"],
        "product_cart_total": f"${product_entry['total']:,.2f}",
        "items": serialized_items,
    }


def _annotate_product_cards(products, request, cart):
    """Attach live per-size cart lines, totals, and wishlist state onto Products."""
    lines_by_product = {}
    summary_map = {}
    for line in cart.items():
        pid = line.product.pk
        lines_by_product.setdefault(pid, []).append(line)
        entry = summary_map.setdefault(pid, {"quantity": 0, "total": Decimal("0.00")})
        entry["quantity"] += line.quantity
        entry["total"] += line.line_total

    wishlisted_ids = (
        set(
            WishlistItem.objects.filter(user=request.user).values_list(
                "product_id", flat=True
            )
        )
        if request.user.is_authenticated
        else set()
    )
    for product in products:
        cart_info = summary_map.get(product.pk)
        product.cart_lines = lines_by_product.get(product.pk, [])
        product.cart_qty = cart_info["quantity"] if cart_info else 0
        product.cart_total = cart_info["total"] if cart_info else Decimal("0.00")
        product.is_wishlisted = product.pk in wishlisted_ids
    return products


class StoreHomeView(ListView):
    """Main e-commerce storefront with featured deals, stock filters, wishlist, and cart."""

    model = Product
    template_name = "store/home.html"
    context_object_name = "products"
    paginate_by = 12

    FILTER_TABS = (
        ("all", "All Products"),
        ("in_stock", "In Stock Only"),
        ("stock_out", "Stock Out"),
        ("stock_out_soon", "Stock Out Soon"),
        ("special_discount", "Special Discount"),
    )

    SORT_MAP = {
        "featured": ("Featured", "-review_count"),
        "newest": ("Newest", "-created_at"),
        "price_asc": ("Price: Low to High", "sale_value"),
        "price_desc": ("Price: High to Low", "-sale_value"),
        "name": ("Name (A-Z)", "name"),
    }

    def get_queryset(self):
        queryset = (
            Product.objects.select_related("category")
            .filter(status=Product.Status.ACTIVE)
            .annotate(
                avg_rating=Avg("reviews__rating"),
                review_count=Count("reviews", distinct=True),
            )
        )

        query = self.request.GET.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(name__icontains=query)
                | Q(sku__icontains=query)
                | Q(description__icontains=query)
                | Q(category__name__icontains=query)
            )

        category_slug = self.request.GET.get("category", "").strip()
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)

        active_filter = self.request.GET.get("filter", "all").strip()
        if active_filter == "in_stock":
            queryset = queryset.filter(stock__gt=0)
        elif active_filter == "stock_out":
            queryset = queryset.filter(stock=0)
        elif active_filter == "stock_out_soon":
            queryset = queryset.filter(stock__gt=0, stock__lte=F("low_stock_threshold"))
        elif active_filter == "special_discount":
            queryset = queryset.filter(discount_percent__gt=0)

        sort_key = self.request.GET.get("sort", "featured").strip()
        order_field = self.SORT_MAP.get(sort_key, self.SORT_MAP["featured"])[1]
        if order_field.lstrip("-") == "sale_value":
            # Sort by the discounted amount. The common divisor of 100 is
            # unnecessary for ordering and would truncate cents on SQLite.
            queryset = queryset.alias(
                sale_value=F("price") * (Decimal("100") - Coalesce("discount_percent", Decimal("0")))
            )
        return queryset.order_by(order_field, "pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        cart = Cart(self.request)
        _annotate_product_cards(context["products"], self.request, cart)

        active_filter = self.request.GET.get("filter", "all").strip()
        valid_filters = {code for code, _ in self.FILTER_TABS}
        if active_filter not in valid_filters:
            active_filter = "all"

        current_sort = self.request.GET.get("sort", "featured").strip()
        if current_sort not in self.SORT_MAP:
            current_sort = "featured"

        discount_products = list(
            Product.objects.select_related("category")
            .filter(status=Product.Status.ACTIVE, discount_percent__gt=0)
            .order_by("-discount_percent", "-created_at")[:12]
        )

        context.update(
            {
                "filter_tabs": self.FILTER_TABS,
                "active_filter": active_filter,
                "active_category": self.request.GET.get("category", "").strip(),
                "search_query": self.request.GET.get("q", "").strip(),
                "current_sort": current_sort,
                "sort_choices": [(k, v[0]) for k, v in self.SORT_MAP.items()],
                "special_discount_products": discount_products,
                "cart_lines": cart.items(),
                "cart_subtotal": cart.subtotal,
                "login_form": EmailLoginForm(),
                "register_form": CustomerRegistrationForm(),
            }
        )
        return context


class ProductDetailView(View):
    """Dedicated product page with gallery, rich details, size picker, and reviews."""

    template_name = "store/product_detail.html"

    def get(self, request, pk):
        product = get_object_or_404(
            Product.objects.select_related("category").annotate(
                avg_rating=Avg("reviews__rating"),
                review_count=Count("reviews", distinct=True),
            ),
            pk=pk,
            status=Product.Status.ACTIVE,
        )
        cart = Cart(request)
        _annotate_product_cards([product], request, cart)

        reviews = product.reviews.select_related("user").order_by("-created_at")
        has_purchased = user_has_purchased_product(request.user, product)

        existing_review = None
        if request.user.is_authenticated:
            existing_review = ProductReview.objects.filter(
                product=product, user=request.user
            ).first()

        review_form = ProductReviewForm(
            initial=(
                {"rating": existing_review.rating, "comment": existing_review.comment}
                if existing_review
                else None
            )
        )

        related_products = list(
            Product.objects.select_related("category")
            .filter(category=product.category, status=Product.Status.ACTIVE)
            .exclude(pk=product.pk)
            .annotate(
                avg_rating=Avg("reviews__rating"),
                review_count=Count("reviews", distinct=True),
            )[:4]
        )
        _annotate_product_cards(related_products, request, cart)

        return render(
            request,
            self.template_name,
            {
                "product": product,
                "sanitized_details": sanitize_rich_html(product.product_details),
                "reviews": reviews,
                "has_purchased": has_purchased,
                "existing_review": existing_review,
                "review_form": review_form,
                "related_products": related_products,
                "cart_lines": cart.items(),
                "cart_subtotal": cart.subtotal,
            },
        )


class ProductReviewSubmitView(LoginRequiredMixin, View):
    """Allow verified buyers of a product to submit or update their rating and comment."""

    def post(self, request, pk):
        product = get_object_or_404(Product, pk=pk, status=Product.Status.ACTIVE)
        if not user_has_purchased_product(request.user, product):
            messages.error(
                request,
                "Only customers who have purchased this product can submit a rating and comment.",
            )
            return redirect("store:product-detail", pk=product.pk)

        form = ProductReviewForm(request.POST)
        if form.is_valid():
            _, created = ProductReview.objects.update_or_create(
                product=product,
                user=request.user,
                defaults={
                    "rating": form.cleaned_data["rating"],
                    "comment": form.cleaned_data["comment"].strip(),
                },
            )
            messages.success(
                request,
                "Thank you! Your review has been published."
                if created
                else "Your product review has been updated.",
            )
        else:
            for field_errors in form.errors.values():
                for err in field_errors:
                    messages.error(request, err)

        return redirect("store:product-detail", pk=product.pk)


class CustomerProfileView(LoginRequiredMixin, View):
    """Allow customers (and admins) to edit their info and manage saved addresses."""

    template_name = "store/profile.html"

    def _build_context(self, request, profile_form=None, address_form=None):
        customer = get_or_create_customer_for_user(request.user)
        addresses = customer.addresses.all()
        return {
            "profile_form": profile_form or ProfileUpdateForm(instance=request.user),
            "address_form": address_form
            or CustomerAddressForm(
                initial={
                    "phone": customer.phone or request.user.phone,
                    "is_inside_dhaka": "True",
                    "is_default": not addresses.exists(),
                }
            ),
            "customer": customer,
            "addresses": addresses,
            "courier_setting": CourierSetting.get_solo(),
        }

    def get(self, request):
        return render(request, self.template_name, self._build_context(request))

    def post(self, request):
        form = ProfileUpdateForm(request.POST, instance=request.user)
        if form.is_valid():
            user = form.save()
            if form.cleaned_data.get("new_password"):
                update_session_auth_hash(request, user)
            get_or_create_customer_for_user(user, phone=user.phone)
            messages.success(request, "Your profile information has been updated.")
            return redirect("store:profile")

        return render(
            request,
            self.template_name,
            self._build_context(request, profile_form=form),
        )


class AddressAddView(LoginRequiredMixin, View):
    """Add a new named address (Home, Office, Permanent, etc.) to customer profile."""

    def post(self, request):
        customer = get_or_create_customer_for_user(request.user)
        form = CustomerAddressForm(request.POST)
        if form.is_valid():
            address = form.save(commit=False)
            address.customer = customer
            if not customer.addresses.exists():
                address.is_default = True
            address.save()
            messages.success(request, f"Saved '{address.label}' to your address book.")
            return redirect(_safe_redirect_target(request, fallback="store:profile"))

        for err_list in form.errors.values():
            for err in err_list:
                messages.error(request, err)
        return redirect("store:profile")


class AddressUpdateView(LoginRequiredMixin, View):
    """Edit an existing saved address belonging to the signed-in customer."""

    template_name = "store/address_edit.html"

    def get(self, request, pk):
        customer = get_or_create_customer_for_user(request.user)
        address = get_object_or_404(CustomerAddress, pk=pk, customer=customer)
        form = CustomerAddressForm(instance=address)
        return render(
            request,
            self.template_name,
            {"form": form, "address": address},
        )

    def post(self, request, pk):
        customer = get_or_create_customer_for_user(request.user)
        address = get_object_or_404(CustomerAddress, pk=pk, customer=customer)
        was_default = address.is_default
        form = CustomerAddressForm(request.POST, instance=address)
        if form.is_valid():
            updated = form.save(commit=False)
            if was_default:
                # Guarantee a default address cannot be unset without promoting another first.
                updated.is_default = True
            updated.save()
            messages.success(request, f"Updated '{updated.label}'.")
            return redirect("store:profile")

        return render(
            request,
            self.template_name,
            {"form": form, "address": address},
        )


class AddressDefaultView(LoginRequiredMixin, View):
    """Set one of the customer's saved addresses as default."""

    def post(self, request, pk):
        customer = get_or_create_customer_for_user(request.user)
        address = get_object_or_404(CustomerAddress, pk=pk, customer=customer)
        address.is_default = True
        address.save()
        messages.success(request, f"'{address.label}' is now your default delivery address.")
        return redirect("store:profile")


class AddressDeleteView(LoginRequiredMixin, View):
    """Delete a non-default saved address owned by the customer."""

    def post(self, request, pk):
        customer = get_or_create_customer_for_user(request.user)
        address = get_object_or_404(CustomerAddress, pk=pk, customer=customer)
        if address.is_default:
            messages.error(
                request,
                "Default delivery address cannot be deleted. Please set another address as default first.",
            )
            return redirect("store:profile")

        label = address.label
        address.delete()
        messages.info(request, f"Removed '{label}' from your saved addresses.")
        return redirect("store:profile")


class WishlistListView(LoginRequiredMixin, View):
    """Display the user's saved favorite products."""

    template_name = "store/wishlist.html"

    def get(self, request):
        cart = Cart(request)
        wishlist_items = WishlistItem.objects.select_related("product__category").filter(
            user=request.user,
            product__status=Product.Status.ACTIVE,
        )
        products = [item.product for item in wishlist_items]
        _annotate_product_cards(products, request, cart)
        return render(
            request,
            self.template_name,
            {
                "products": products,
                "cart_lines": cart.items(),
                "cart_subtotal": cart.subtotal,
            },
        )


class WishlistToggleView(LoginRequiredMixin, View):
    """Add or remove a product from the authenticated user's wishlist."""

    def post(self, request, product_id):
        product = get_object_or_404(Product, pk=product_id, status=Product.Status.ACTIVE)
        existing = WishlistItem.objects.filter(user=request.user, product=product)
        if existing.exists():
            existing.delete()
            wishlisted = False
            msg = f"Removed '{product.name}' from wishlist."
        else:
            WishlistItem.objects.create(user=request.user, product=product)
            wishlisted = True
            msg = f"Saved '{product.name}' to your wishlist."

        if _is_ajax(request):
            return JsonResponse(
                {
                    "ok": True,
                    "wishlisted": wishlisted,
                    "wishlist_count": WishlistItem.objects.filter(user=request.user).count(),
                    "message": msg,
                }
            )

        messages.success(request, msg)
        return redirect(_safe_redirect_target(request))


def _checkout_context(request, cart, checkout_form=None, delivery_zone=Order.DeliveryZone.INSIDE_DHAKA):
    customer = get_or_create_customer_for_user(request.user)
    saved_addresses = list(customer.addresses.all())
    default_addr = saved_addresses[0] if saved_addresses else None

    if checkout_form is None:
        if default_addr is not None:
            delivery_zone = (
                Order.DeliveryZone.INSIDE_DHAKA
                if default_addr.is_inside_dhaka
                else Order.DeliveryZone.OUTSIDE_DHAKA
            )
            initial = {
                "saved_address_id": default_addr.pk,
                "phone": default_addr.phone or customer.phone or request.user.phone,
                "city": default_addr.city,
                "address": default_addr.address_line,
                "delivery_zone": delivery_zone,
                "coupon_code": cart.get_coupon_code(),
            }
        else:
            city_val = customer.city or ""
            delivery_zone = (
                Order.DeliveryZone.OUTSIDE_DHAKA
                if city_val and "dhaka" not in city_val.lower()
                else Order.DeliveryZone.INSIDE_DHAKA
            )
            initial = {
                "phone": customer.phone or request.user.phone,
                "city": city_val,
                "address": customer.address,
                "delivery_zone": delivery_zone,
                "coupon_code": cart.get_coupon_code(),
            }
        checkout_form = CheckoutForm(initial=initial)
    else:
        if checkout_form.is_bound:
            delivery_zone = checkout_form.data.get("delivery_zone", delivery_zone)

    pricing = cart.pricing_summary(delivery_zone=delivery_zone)
    if pricing["coupon_error"]:
        messages.warning(request, pricing["coupon_error"])

    address_payload = {
        str(addr.pk): {
            "id": addr.pk,
            "label": addr.label,
            "phone": addr.phone or customer.phone or request.user.phone,
            "city": addr.city,
            "address": addr.address_line,
            "delivery_zone": (
                Order.DeliveryZone.INSIDE_DHAKA
                if addr.is_inside_dhaka
                else Order.DeliveryZone.OUTSIDE_DHAKA
            ),
        }
        for addr in saved_addresses
    }

    courier_setting = pricing["courier_setting"]
    courier_rates = {
        Order.DeliveryZone.INSIDE_DHAKA: float(courier_setting.inside_dhaka_charge),
        Order.DeliveryZone.OUTSIDE_DHAKA: float(courier_setting.outside_dhaka_charge),
    }

    return {
        "cart_lines": cart.items(),
        "cart_subtotal": pricing["subtotal"],
        "net_subtotal": float(max(Decimal("0.00"), pricing["subtotal"] - pricing["discount"])),
        "pricing": pricing,
        "saved_addresses": saved_addresses,
        "address_payload": address_payload,
        "courier_rates": courier_rates,
        "checkout_form": checkout_form,
    }


class CartView(LoginRequiredMixin, View):
    """Display shopping cart items, saved addresses, coupon, courier zone, and checkout."""

    template_name = "store/cart.html"

    def get(self, request):
        cart = Cart(request)
        return render(request, self.template_name, _checkout_context(request, cart))


class CartApplyCouponView(LoginRequiredMixin, View):
    """Validate and apply a promotional coupon code to the active cart."""

    def post(self, request):
        cart = Cart(request)
        code = (request.POST.get("coupon_code") or "").strip().upper()
        if not code:
            cart.clear_coupon()
            messages.info(request, "Coupon code cleared.")
            return redirect("store:cart")

        subtotal = cart.subtotal
        if subtotal <= Decimal("0.00"):
            messages.warning(request, "Add items to your cart before applying a coupon.")
            return redirect("store:cart")

        coupon = Coupon.objects.filter(code=code).first()
        if coupon is None:
            messages.error(request, f"Coupon '{code}' was not found.")
            return redirect("store:cart")

        try:
            coupon.validate_for_subtotal(subtotal)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("store:cart")

        cart.set_coupon_code(coupon.code)
        discount = coupon.calculate_discount(subtotal)
        messages.success(
            request,
            f"Coupon '{coupon.code}' applied! You save ${discount:,.2f}.",
        )
        return redirect("store:cart")


class CartRemoveCouponView(LoginRequiredMixin, View):
    """Clear any applied coupon code from the cart."""

    def post(self, request):
        Cart(request).clear_coupon()
        messages.info(request, "Coupon removed.")
        return redirect("store:cart")


class CartAddView(LoginRequiredMixin, View):
    """Add an active product (with optional size) into the session cart."""

    def post(self, request, product_id):
        product = get_object_or_404(Product, pk=product_id, status=Product.Status.ACTIVE)
        if not product.is_available:
            msg = f"'{product.name}' is currently out of stock."
            if _is_ajax(request):
                return JsonResponse(
                    _serialize_cart_payload(Cart(request), product.pk, msg, ok=False),
                    status=400,
                )
            messages.error(request, msg)
            return redirect(_safe_redirect_target(request))

        try:
            quantity = max(1, int(request.POST.get("quantity", 1)))
        except (TypeError, ValueError):
            quantity = 1

        selected_size = request.POST.get("selected_size", "")
        replace_quantity = request.POST.get("replace") == "1"

        cart = Cart(request)
        applied_qty, was_capped, resolved_size = cart.add(
            product,
            quantity=quantity,
            selected_size=selected_size,
            replace_quantity=replace_quantity,
        )

        size_note = f" ({resolved_size})" if resolved_size else ""
        if applied_qty == 0:
            msg = f"Maximum available stock ({product.stock}) for '{product.name}' is already in your cart."
        elif was_capped:
            msg = f"'{product.name}'{size_note} adjusted to {applied_qty} (stock limit reached)."
        else:
            msg = f"Added '{product.name}'{size_note} to your cart."

        if _is_ajax(request):
            return JsonResponse(
                _serialize_cart_payload(cart, product.pk, msg, ok=applied_qty > 0)
            )

        if applied_qty == 0 or was_capped:
            messages.warning(request, msg)
        else:
            messages.success(request, msg)
        return redirect(_safe_redirect_target(request))


class BuyNowView(LoginRequiredMixin, View):
    """Add product directly to cart and send customer straight to Checkout."""

    def post(self, request, product_id):
        product = get_object_or_404(Product, pk=product_id, status=Product.Status.ACTIVE)
        if not product.is_available:
            messages.error(request, f"'{product.name}' is currently out of stock.")
            return redirect(_safe_redirect_target(request))

        try:
            quantity = max(1, int(request.POST.get("quantity", 1)))
        except (TypeError, ValueError):
            quantity = 1

        selected_size = request.POST.get("selected_size", "")
        cart = Cart(request)
        applied_qty, was_capped, _ = cart.add(
            product,
            quantity=quantity,
            selected_size=selected_size,
        )
        if applied_qty == 0:
            messages.warning(request, f"All available stock for '{product.name}' is already in your cart.")
        elif was_capped:
            messages.warning(request, f"'{product.name}' quantity adjusted to available stock.")
        return redirect("store:cart")


class CartUpdateView(LoginRequiredMixin, View):
    """Update quantity or remove a product line from the session cart."""

    def post(self, request, product_id):
        product = get_object_or_404(Product, pk=product_id, status=Product.Status.ACTIVE)
        cart = Cart(request)

        delta_raw = request.POST.get("delta")
        cart_key = request.POST.get("cart_key", "").strip()
        selected_size = request.POST.get("selected_size", "").strip()

        if not cart_key:
            resolved_size = Cart.resolve_size(product, selected_size)
            cart_key = Cart._make_key(product.pk, resolved_size)
            if cart_key not in cart._cart:
                # Fallback to first matching cart key for this product (e.g. inline card stepper)
                for k in cart._cart.keys():
                    if Cart._parse_key(k)[0] == product.pk:
                        cart_key = k
                        break

        if delta_raw is not None:
            try:
                delta = int(delta_raw)
            except (TypeError, ValueError):
                delta = 0
            current_qty = int(cart._cart.get(cart_key, 0))
            quantity = current_qty + delta
        else:
            try:
                quantity = int(request.POST.get("quantity", 1))
            except (TypeError, ValueError):
                quantity = 1

        if quantity <= 0:
            cart.remove(cart_key)
            msg = f"Removed '{product.name}' from your cart."
            if _is_ajax(request):
                return JsonResponse(_serialize_cart_payload(cart, product.pk, msg))
            messages.info(request, msg)
        else:
            applied_qty, was_capped = cart.update_key(cart_key, product, quantity)
            if was_capped:
                msg = f"'{product.name}' quantity capped at {applied_qty} in stock."
            else:
                msg = f"Updated '{product.name}' quantity to {applied_qty}."
            if _is_ajax(request):
                return JsonResponse(_serialize_cart_payload(cart, product.pk, msg))
            if was_capped:
                messages.warning(request, msg)
            else:
                messages.success(request, msg)

        return redirect(_safe_redirect_target(request, fallback="store:cart"))


class CartRemoveView(LoginRequiredMixin, View):
    """Remove an item (by cart_key or product_id) from the session cart."""

    def post(self, request, product_id):
        cart = Cart(request)
        cart_key = request.POST.get("cart_key", "").strip() or str(product_id)
        cart.remove(cart_key)
        msg = "Item removed from your cart."
        if _is_ajax(request):
            return JsonResponse(_serialize_cart_payload(cart, product_id, msg))
        messages.info(request, msg)
        return redirect(_safe_redirect_target(request, fallback="store:cart"))


class CheckoutView(LoginRequiredMixin, View):
    """Validate delivery details, coupon & courier zone, then place order atomically."""

    def post(self, request):
        cart = Cart(request)
        form = CheckoutForm(request.POST)
        if not form.is_valid():
            return render(
                request,
                "store/cart.html",
                _checkout_context(request, cart, checkout_form=form),
            )

        try:
            order = place_customer_order(
                request.user,
                cart,
                phone=form.cleaned_data["phone"].strip(),
                city=form.cleaned_data["city"].strip(),
                address=form.cleaned_data["address"].strip(),
                delivery_zone=form.cleaned_data["delivery_zone"],
                coupon_code=form.cleaned_data.get("coupon_code", "").strip(),
                notes=form.cleaned_data.get("notes", "").strip(),
                save_address_label=form.cleaned_data.get("save_address_label", "").strip(),
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("store:cart")

        messages.success(
            request,
            f"Order {order.order_number} placed successfully! You can print or download the PDF invoice below.",
        )
        return redirect("store:order-receipt", pk=order.pk)


class MyOrdersView(LoginRequiredMixin, ListView):
    """Customer order history with quick receipt & PDF download links."""

    model = Order
    template_name = "store/my_orders.html"
    context_object_name = "orders"
    paginate_by = 10

    def get_queryset(self):
        return (
            Order.objects.select_related("customer")
            .filter(Q(customer__user=self.request.user) | Q(created_by=self.request.user))
            .annotate(item_count=Count("items"))
            .distinct()
            .order_by("-created_at")
        )


class OrderAccessMixin(LoginRequiredMixin):
    """Restrict order receipt/PDF views to the order owner or staff admins."""

    def get_authorized_order(self, request, pk):
        order = get_object_or_404(
            Order.objects.select_related("customer", "created_by", "coupon").prefetch_related(
                "items__product__category"
            ),
            pk=pk,
        )
        is_owner = (
            order.created_by_id == request.user.pk
            or order.customer.user_id == request.user.pk
        )
        if not (request.user.is_staff or is_owner):
            raise PermissionDenied("You do not have permission to access this order.")
        return order


class OrderReceiptView(OrderAccessMixin, View):
    """Print-ready order invoice page with Download PDF & Print actions."""

    template_name = "store/order_receipt.html"

    def get(self, request, pk):
        order = self.get_authorized_order(request, pk)
        return render(request, self.template_name, {"order": order})


class OrderPDFView(OrderAccessMixin, View):
    """Download an order invoice converted to an A4 PDF document."""

    def get(self, request, pk):
        order = self.get_authorized_order(request, pk)
        pdf_bytes = generate_order_pdf(order)
        response = HttpResponse(pdf_bytes, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="Invoice-{order.order_number}.pdf"'
        return response
