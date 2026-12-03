from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from store.models import Category, Coupon, CourierSetting, Customer, Order, OrderItem, Product

User = get_user_model()


class Command(BaseCommand):
    help = "Seed initial admin account (admin@admin.com) and realistic sample database records."

    @transaction.atomic
    def handle(self, *args, **options):
        admin_user, created = User.objects.get_or_create(
            email="admin@admin.com",
            defaults={
                "full_name": "System Administrator",
                "role": User.Role.ADMIN,
                "phone": "+880 1700-000001",
                "is_staff": True,
                "is_superuser": True,
                "is_active": True,
            },
        )
        if created or not admin_user.check_password("admin@admin.com"):
            admin_user.set_password("admin@admin.com")
            admin_user.is_staff = True
            admin_user.is_superuser = True
            admin_user.is_active = True
            admin_user.role = User.Role.ADMIN
            admin_user.save()

        staff_specs = [
            {
                "email": "manager@store.local",
                "full_name": "Ayesha Rahman",
                "role": User.Role.MANAGER,
                "phone": "+880 1711-223344",
                "is_staff": True,
            },
            {
                "email": "staff@store.local",
                "full_name": "Tanvir Hasan",
                "role": User.Role.STAFF,
                "phone": "+880 1811-556677",
                "is_staff": True,
            },
        ]
        for spec in staff_specs:
            user, was_created = User.objects.get_or_create(
                email=spec["email"],
                defaults=spec,
            )
            if was_created:
                user.set_password("StaffPass123!")
                user.save()

        category_specs = [
            ("Electronics", "Laptops, monitors, and everyday computing hardware."),
            ("Audio & Sound", "Wireless headphones, studio speakers, and microphones."),
            ("Accessories", "USB-C hubs, mechanical keyboards, mice, and cables."),
            ("Office & Desk", "Ergonomic stands, lamps, and workspace essentials."),
            ("Smart Home", "Connected lighting, sensors, and smart plugs."),
        ]
        categories = {}
        for name, desc in category_specs:
            cat, _ = Category.objects.get_or_create(
                name=name,
                defaults={"description": desc, "is_active": True},
            )
            categories[name] = cat

        product_specs = [
            ("Electronics", "ProBook 14 Laptop", "ELC-LP-101", Decimal("980.00"), 18, Product.Status.ACTIVE, Decimal("12.00"), "14-inch, 16-inch"),
            ("Electronics", "UltraWide 27\" 4K Monitor", "ELC-MN-102", Decimal("420.00"), 7, Product.Status.ACTIVE, Decimal("15.00"), ""),
            ("Audio & Sound", "Studio ANC Wireless Headphones", "AUD-HP-201", Decimal("199.00"), 24, Product.Status.ACTIVE, Decimal("20.00"), ""),
            ("Audio & Sound", "Podcast USB Condenser Mic", "AUD-MC-202", Decimal("115.00"), 5, Product.Status.ACTIVE, None, ""),
            ("Accessories", "Tactile Mechanical Keyboard", "ACC-KB-301", Decimal("89.50"), 32, Product.Status.ACTIVE, Decimal("10.00"), "Compact 75%, Full Size"),
            ("Accessories", "Precision Wireless Mouse", "ACC-MS-302", Decimal("54.00"), 40, Product.Status.ACTIVE, None, ""),
            ("Accessories", "7-in-1 Aluminum USB-C Hub", "ACC-HB-303", Decimal("42.00"), 0, Product.Status.ACTIVE, None, ""),
            ("Office & Desk", "Adjustable Aluminum Laptop Stand", "OFC-ST-401", Decimal("39.00"), 28, Product.Status.ACTIVE, None, ""),
            ("Office & Desk", "LED Desk Task Light Bar", "OFC-LT-402", Decimal("49.00"), 9, Product.Status.ACTIVE, Decimal("18.00"), "40cm, 50cm"),
            ("Smart Home", "Wi-Fi Smart Desk Strip", "SMT-PL-501", Decimal("34.00"), 15, Product.Status.ACTIVE, None, "1m, 2m, 3m"),
            ("Smart Home", "Ambient RGB Smart Bulb Pack", "SMT-BL-502", Decimal("29.00"), 0, Product.Status.DRAFT, None, ""),
            ("Electronics", "Portable NVMe SSD 1TB", "ELC-SD-103", Decimal("109.00"), 21, Product.Status.ACTIVE, Decimal("10.00"), "500GB, 1TB, 2TB"),
        ]
        products = {}
        for cat_name, name, sku, price, stock, status, discount, sizes in product_specs:
            prod, was_created = Product.objects.get_or_create(
                sku=sku,
                defaults={
                    "category": categories[cat_name],
                    "name": name,
                    "price": price,
                    "discount_percent": discount,
                    "available_sizes": sizes,
                    "stock": stock,
                    "status": status,
                    "description": f"{name} in {cat_name} catalog.",
                },
            )
            if not was_created:
                changed = False
                if prod.discount_percent is None and discount is not None and not Product.objects.filter(discount_percent__gt=0).exists():
                    prod.discount_percent = discount
                    changed = True
                if not prod.available_sizes and sizes:
                    prod.available_sizes = sizes
                    changed = True
                if changed:
                    prod.save()
            products[sku] = prod

        customer_specs = [
            ("Nadia Karim", "nadia.karim@example.com", "+880 1712-101010", "Dhaka", "House 14, Road 7, Dhanmondi"),
            ("Rafiq Ahmed", "rafiq.ahmed@example.com", "+880 1812-202020", "Chattogram", "Agrabad Commercial Area"),
            ("Farhana Islam", "farhana.islam@example.com", "+880 1912-303030", "Sylhet", "Zindabazar Main Road"),
            ("Imran Hossain", "imran.hossain@example.com", "+880 1612-404040", "Dhaka", "Sector 11, Uttara"),
            ("Tasnim Chowdhury", "tasnim.c@example.com", "+880 1715-505050", "Rajshahi", "Shaheb Bazar"),
            ("Sajid Mahmud", "sajid.m@example.com", "+880 1718-606060", "Khulna", "Sonadanga R/A"),
            ("Meherin Akter", "meherin.a@example.com", "+880 1819-707070", "Dhaka", "Banani Block E"),
            ("Arifur Rahman", "arifur.r@example.com", "+880 1915-808080", "Cumilla", "Kandirpar Avenue"),
        ]
        customers = {}
        for full_name, email, phone, city, address in customer_specs:
            cust, _ = Customer.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": full_name,
                    "phone": phone,
                    "city": city,
                    "address": address,
                    "is_active": True,
                },
            )
            customers[email] = cust

        # Only create sample orders if none exist yet so re-running stays clean.
        if not Order.objects.exists():
            order_specs = [
                (
                    "nadia.karim@example.com",
                    Order.Status.DELIVERED,
                    Order.PaymentStatus.PAID,
                    [("ELC-LP-101", 1), ("ACC-MS-302", 1)],
                    "Priority courier delivery requested.",
                ),
                (
                    "rafiq.ahmed@example.com",
                    Order.Status.SHIPPED,
                    Order.PaymentStatus.PAID,
                    [("AUD-HP-201", 2), ("OFC-ST-401", 1)],
                    "",
                ),
                (
                    "farhana.islam@example.com",
                    Order.Status.PROCESSING,
                    Order.PaymentStatus.PAID,
                    [("ELC-MN-102", 1), ("ACC-KB-301", 1)],
                    "Include GST invoice copy.",
                ),
                (
                    "imran.hossain@example.com",
                    Order.Status.PENDING,
                    Order.PaymentStatus.UNPAID,
                    [("AUD-MC-202", 1), ("OFC-LT-402", 2)],
                    "Cash on delivery.",
                ),
                (
                    "tasnim.c@example.com",
                    Order.Status.DELIVERED,
                    Order.PaymentStatus.PAID,
                    [("ELC-SD-103", 2)],
                    "",
                ),
                (
                    "sajid.m@example.com",
                    Order.Status.PENDING,
                    Order.PaymentStatus.UNPAID,
                    [("SMT-PL-501", 3), ("ACC-MS-302", 1)],
                    "",
                ),
                (
                    "meherin.a@example.com",
                    Order.Status.DELIVERED,
                    Order.PaymentStatus.PAID,
                    [("ELC-LP-101", 1), ("AUD-HP-201", 1), ("OFC-ST-401", 1)],
                    "Gift wrap requested.",
                ),
                (
                    "arifur.r@example.com",
                    Order.Status.CANCELLED,
                    Order.PaymentStatus.REFUNDED,
                    [("ACC-KB-301", 1)],
                    "Customer cancelled before dispatch.",
                ),
            ]
            for cust_email, status, pay_status, items_data, notes in order_specs:
                order = Order.objects.create(
                    customer=customers[cust_email],
                    created_by=admin_user,
                    status=status,
                    payment_status=pay_status,
                    notes=notes,
                )
                for sku, qty in items_data:
                    product = products[sku]
                    OrderItem.objects.create(
                        order=order,
                        product=product,
                        quantity=qty,
                        unit_price=product.effective_price,
                    )
                order.recalculate_total()

        # Seed default courier setting and starter promotional coupons
        CourierSetting.get_solo()
        Coupon.objects.get_or_create(
            code="SAVE10",
            defaults={
                "discount_type": Coupon.DiscountType.PERCENT,
                "discount_value": Decimal("10.00"),
                "min_order_amount": Decimal("20.00"),
                "is_active": True,
            },
        )
        Coupon.objects.get_or_create(
            code="WELCOME50",
            defaults={
                "discount_type": Coupon.DiscountType.FIXED,
                "discount_value": Decimal("50.00"),
                "min_order_amount": Decimal("150.00"),
                "is_active": True,
            },
        )

        # Backfill subtotal_amount on legacy orders if needed
        for legacy_order in Order.objects.filter(subtotal_amount=Decimal("0.00"), total_amount__gt=Decimal("0.00")):
            legacy_order.recalculate_total()

        self.stdout.write(self.style.SUCCESS("Database seeded successfully."))
        self.stdout.write("Admin Login: admin@admin.com / admin@admin.com")
