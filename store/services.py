from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F, Q

from store.models import (
    Coupon,
    CourierSetting,
    Customer,
    CustomerAddress,
    Order,
    OrderItem,
    Product,
)


@transaction.atomic
def save_order_with_items(order_form, item_formset, user=None):
    """Persist an Order and its OrderItem formset atomically and recalculate total."""
    order = order_form.save(commit=False)
    if not order.pk and user is not None and user.is_authenticated:
        order.created_by = user
    if order.courier_charge is None:
        order.courier_charge = CourierSetting.get_solo().charge_for_zone(order.delivery_zone)
    order.save()

    items = item_formset.save(commit=False)
    for deleted_obj in item_formset.deleted_objects:
        deleted_obj.delete()

    for item in items:
        item.order = order
        if item.unit_price is None and item.product_id:
            item.unit_price = item.product.effective_price
        item.save()

    order.recalculate_total()
    return order


@transaction.atomic
def get_or_create_customer_for_user(user, *, phone="", city="", address="", create_address=True):
    """Return a linked Customer profile for the authenticated user."""
    email = user.email.strip().lower()
    # A matching email is not proof of ownership of an offline order or address.
    customer = Customer.objects.filter(user=user).first()
    if customer is None:
        customer, created = Customer.objects.get_or_create(
            email=email,
            defaults={
                "user": user,
                "full_name": user.get_full_name(),
                "phone": phone or user.phone,
                "city": city,
                "address": address,
            },
        )
        if not created and customer.user_id != user.pk:
            raise PermissionDenied("Ask the store to verify your customer profile.")
    if customer.email != email and Customer.objects.filter(email=email).exclude(pk=customer.pk).exists():
        raise PermissionDenied("Ask the store to verify your customer profile.")
    if not customer.is_active:
        raise PermissionDenied("This customer profile is inactive.")
    updates = {"full_name": user.get_full_name(), "email": email}
    updates.update(
        {
            key: value
            for key, value in {
                "phone": phone,
                "city": city,
                "address": address,
            }.items()
            if value
        }
    )
    changed = [name for name, value in updates.items() if getattr(customer, name) != value]
    if changed:
        for name in changed:
            setattr(customer, name, updates[name])
        customer.save(update_fields=[*changed, "updated_at"])

    if create_address and city and address and not customer.addresses.exists():
        CustomerAddress.objects.create(
            customer=customer,
            label=CustomerAddress.PresetLabel.HOME,
            phone=phone or customer.phone,
            city=city,
            address_line=address,
            is_inside_dhaka=("dhaka" in city.strip().lower()),
            is_default=True,
        )

    return customer


@transaction.atomic
def place_customer_order(
    user,
    cart,
    *,
    phone="",
    city="",
    address="",
    delivery_zone=Order.DeliveryZone.INSIDE_DHAKA,
    coupon_code="",
    notes="",
    save_address_label="",
):
    """Create Order with coupon & courier charge, decrement stock, and clear cart."""
    requested_quantity = cart.total_quantity
    lines = cart.items()
    if cart.total_quantity != requested_quantity:
        raise ValueError("Stock or sizes changed. Review the updated cart before placing your order.")
    if not lines:
        raise ValueError("Your cart is empty. Add at least one product before placing an order.")

    customer = get_or_create_customer_for_user(
        user,
        phone=phone,
        city=city,
        address=address,
        create_address=False,
    )

    if save_address_label and city and address:
        CustomerAddress.objects.create(
            customer=customer,
            label=save_address_label.strip(),
            phone=phone,
            city=city,
            address_line=address,
            is_inside_dhaka=(delivery_zone == Order.DeliveryZone.INSIDE_DHAKA),
            is_default=not customer.addresses.exists(),
        )

    total_qty_by_product = defaultdict(int)
    for line in lines:
        total_qty_by_product[line.product.pk] += line.quantity

    locked_products = (
        Product.objects.select_for_update()
        .filter(id__in=sorted(total_qty_by_product.keys()))
        .order_by("id")
        .in_bulk()
    )

    subtotal = Decimal("0.00")
    for pid, total_qty in total_qty_by_product.items():
        product = locked_products.get(pid)
        if product is None or product.status != Product.Status.ACTIVE:
            raise ValueError("One of the selected products is no longer available.")
        if product.stock < total_qty:
            raise ValueError(f"Only {product.stock} unit(s) of '{product.name}' remain in stock.")

    for line in lines:
        product = locked_products[line.product.pk]
        if cart.resolve_size(product, line.selected_size) != line.selected_size:
            raise ValueError("Product options changed. Please review your cart.")
        subtotal += product.effective_price * line.quantity

    resolved_code = (coupon_code or cart.get_coupon_code() or "").strip().upper()
    coupon = None
    discount_amount = Decimal("0.00")
    if resolved_code:
        coupon = Coupon.objects.select_for_update().filter(code=resolved_code).first()
        if coupon is None:
            raise ValueError(f"Coupon '{resolved_code}' is not valid.")
        coupon.validate_for_subtotal(subtotal)
        discount_amount = coupon.calculate_discount(subtotal)

    courier_charge = CourierSetting.get_solo().charge_for_zone(delivery_zone)

    total = subtotal - discount_amount + courier_charge
    if max(subtotal, total) >= Decimal("10000000000"):
        raise ValueError("This order exceeds the maximum order amount.")
    order = Order.objects.create(
        customer=customer,
        total_amount=total,
        created_by=user,
        coupon=coupon,
        coupon_code=coupon.code if coupon else "",
        delivery_zone=delivery_zone,
        shipping_phone=phone,
        shipping_city=city,
        shipping_address=address,
        status=Order.Status.PENDING,
        payment_status=Order.PaymentStatus.UNPAID,
        subtotal_amount=subtotal,
        discount_amount=discount_amount,
        courier_charge=courier_charge,
        notes=notes,
    )

    OrderItem.objects.bulk_create(
        [
            OrderItem(
                order=order,
                product_id=line.product.pk,
                selected_size=line.selected_size,
                quantity=line.quantity,
                unit_price=locked_products[line.product.pk].effective_price,
            )
            for line in lines
        ]
    )

    for pid, total_qty in total_qty_by_product.items():
        updated = Product.objects.filter(pk=pid, stock__gte=total_qty).update(
            stock=F("stock") - total_qty
        )
        if not updated:
            raise ValueError("Stock changed. Please review your cart.")

    if coupon is not None:
        updated = (
            Coupon.objects.filter(pk=coupon.pk)
            .filter(Q(usage_limit__isnull=True) | Q(times_used__lt=F("usage_limit")))
            .update(times_used=F("times_used") + 1)
        )
        if not updated:
            raise ValueError("This coupon has reached its usage limit.")

    cart.clear()
    return order


def user_has_purchased_product(user, product):
    """Return True if the user has a non-cancelled order containing this product."""
    if not user or not user.is_authenticated:
        return False
    return OrderItem.objects.filter(
        product=product,
        order__in=Order.objects.filter(Q(customer__user=user) | Q(created_by=user)).exclude(
            status=Order.Status.CANCELLED
        ),
    ).exists()
