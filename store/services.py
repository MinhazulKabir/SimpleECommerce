from collections import defaultdict
from decimal import Decimal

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
def get_or_create_customer_for_user(user, *, phone="", city="", address=""):
    """Return a linked Customer profile for the authenticated user."""
    email = user.email.strip().lower()
    customer = getattr(user, "customer_profile", None)

    if customer is None:
        customer = Customer.objects.filter(email=email).first()

    if customer is None:
        customer = Customer.objects.create(
            user=user,
            full_name=user.get_full_name(),
            email=email,
            phone=phone or getattr(user, "phone", ""),
            city=city,
            address=address,
            is_active=True,
        )
    else:
        updated_fields = []
        if customer.user_id is None:
            customer.user = user
            updated_fields.append("user")
        if customer.full_name != user.get_full_name():
            customer.full_name = user.get_full_name()
            updated_fields.append("full_name")
        if customer.email != email and not Customer.objects.filter(email=email).exclude(pk=customer.pk).exists():
            customer.email = email
            updated_fields.append("email")
        if phone and phone != customer.phone:
            customer.phone = phone
            updated_fields.append("phone")
        if city and city != customer.city:
            customer.city = city
            updated_fields.append("city")
        if address and address != customer.address:
            customer.address = address
            updated_fields.append("address")
        if updated_fields:
            customer.save(update_fields=[*updated_fields, "updated_at"])

    if city and address and not customer.addresses.exists():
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
    lines = cart.items()
    if not lines:
        raise ValueError("Your cart is empty. Add at least one product before placing an order.")

    customer = get_or_create_customer_for_user(
        user,
        phone=phone,
        city=city,
        address=address,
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
            raise ValueError(
                f"Only {product.stock} unit(s) of '{product.name}' remain in stock."
            )

    for line in lines:
        product = locked_products[line.product.pk]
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

    order = Order.objects.create(
        customer=customer,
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

    for line in lines:
        product = locked_products[line.product.pk]
        OrderItem.objects.create(
            order=order,
            product=product,
            selected_size=line.selected_size,
            quantity=line.quantity,
            unit_price=product.effective_price,
        )

    for pid, total_qty in total_qty_by_product.items():
        Product.objects.filter(pk=pid).update(stock=F("stock") - total_qty)

    if coupon is not None:
        Coupon.objects.filter(pk=coupon.pk).update(times_used=F("times_used") + 1)

    order.recalculate_total()
    cart.clear()
    return order


def user_has_purchased_product(user, product):
    """Return True if the user has a non-cancelled order containing this product."""
    if not user or not user.is_authenticated:
        return False
    return OrderItem.objects.filter(
        product=product,
        order__in=Order.objects.filter(
            Q(customer__user=user) | Q(created_by=user)
        ).exclude(status=Order.Status.CANCELLED),
    ).exists()
