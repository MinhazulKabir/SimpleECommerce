from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    TemplateView,
    UpdateView,
)

from accounts.forms import ProfileUpdateForm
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
from store.services import save_order_with_items

from .forms import (
    CategoryForm,
    CouponForm,
    CourierSettingForm,
    CustomerForm,
    OrderForm,
    OrderItemFormSet,
    PanelUserCreateForm,
    PanelUserUpdateForm,
    ProductForm,
)
from .mixins import (
    AdminRoleRequiredMixin,
    ModelListMixin,
    PanelFormMessageMixin,
    PanelPageMixin,
    SafeDeleteMixin,
    StaffRequiredMixin,
)

User = get_user_model()


class DashboardView(StaffRequiredMixin, PanelPageMixin, TemplateView):
    """Executive overview with optimized aggregate KPIs and actionable queues."""

    template_name = "panel/dashboard.html"
    page_title = "Dashboard"
    page_subtitle = "Store performance, inventory health, and recent order activity"
    active_nav = "dashboard"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        order_stats = Order.objects.aggregate(
            total_orders=Count("id"),
            pending_orders=Count("id", filter=Q(status=Order.Status.PENDING)),
            processing_orders=Count("id", filter=Q(status=Order.Status.PROCESSING)),
            shipped_orders=Count("id", filter=Q(status=Order.Status.SHIPPED)),
            delivered_orders=Count("id", filter=Q(status=Order.Status.DELIVERED)),
            cancelled_orders=Count("id", filter=Q(status=Order.Status.CANCELLED)),
            paid_revenue=Coalesce(
                Sum("total_amount", filter=Q(payment_status=Order.PaymentStatus.PAID)),
                Decimal("0.00"),
            ),
            active_pipeline=Coalesce(
                Sum("total_amount", filter=~Q(status=Order.Status.CANCELLED)),
                Decimal("0.00"),
            ),
        )

        product_stats = Product.objects.aggregate(
            total_products=Count("id"),
            active_products=Count("id", filter=Q(status=Product.Status.ACTIVE)),
            low_stock_count=Count(
                "id",
                filter=Q(stock__gt=0, stock__lte=F("low_stock_threshold")),
            ),
            out_of_stock_count=Count("id", filter=Q(stock=0)),
            unsold_product_count=Count("id", filter=Q(stock__gt=0)),
            unsold_units=Coalesce(Sum("stock", filter=Q(stock__gt=0)), 0),
            unsold_value=Coalesce(
                Sum(
                    ExpressionWrapper(
                        F("price") * F("stock"),
                        output_field=DecimalField(max_digits=14, decimal_places=2),
                    ),
                    filter=Q(stock__gt=0),
                ),
                Decimal("0.00"),
            ),
        )

        user_role_stats = User.objects.aggregate(
            total_users=Count("id"),
            admin_count=Count("id", filter=Q(role=User.Role.ADMIN)),
            manager_count=Count("id", filter=Q(role=User.Role.MANAGER)),
            staff_count=Count("id", filter=Q(role=User.Role.STAFF)),
            customer_count=Count("id", filter=Q(role=User.Role.CUSTOMER)),
        )

        categories = list(
            Category.objects.filter(is_active=True)
            .annotate(product_total=Count("products"))
            .order_by("-product_total", "name")[:6]
        )
        max_cat_products = max((cat.product_total for cat in categories), default=1) or 1
        for cat in categories:
            cat.bar_percent = round((cat.product_total / max_cat_products) * 100)

        context.update(
            {
                "order_stats": order_stats,
                "product_stats": product_stats,
                "user_role_stats": user_role_stats,
                "nav_pending_orders": order_stats["pending_orders"],
                "nav_low_stock": (
                    product_stats["low_stock_count"] + product_stats["out_of_stock_count"]
                ),
                "recent_orders": (
                    Order.objects.select_related("customer")
                    .annotate(item_count=Count("items"))
                    .order_by("-created_at")[:6]
                ),
                "recently_sold_items": (
                    OrderItem.objects.select_related("order__customer", "product__category")
                    .exclude(order__status=Order.Status.CANCELLED)
                    .order_by("-order__created_at", "-id")[:6]
                ),
                "low_stock_products": (
                    Product.objects.select_related("category")
                    .filter(stock__lte=F("low_stock_threshold"))
                    .order_by("stock", "name")[:6]
                ),
                "category_breakdown": categories,
            }
        )
        return context


# ---------------------------------------------------------------------------
# Products CRUD
# ---------------------------------------------------------------------------


class ProductListView(StaffRequiredMixin, ModelListMixin, ListView):
    model = Product
    template_name = "panel/product_list.html"
    context_object_name = "products"
    page_title = "Products"
    page_subtitle = "Manage catalog items, pricing, and inventory levels"
    active_nav = "products"
    search_fields = ("name", "sku", "category__name")
    search_placeholder = "Search product name, SKU, or category..."
    sort_options = {
        "newest": ("Newest First", "-created_at"),
        "name": ("Name (A-Z)", "name"),
        "-name": ("Name (Z-A)", "-name"),
        "category": ("Category (A-Z)", "category__name"),
        "-category": ("Category (Z-A)", "-category__name"),
        "price_desc": ("Price: High to Low", "-sale_value"),
        "price_asc": ("Price: Low to High", "sale_value"),
        "stock_asc": ("Stock: Low to High", "stock"),
        "stock_desc": ("Stock: High to Low", "-stock"),
        "status": ("Status (A-Z)", "status"),
        "-status": ("Status (Z-A)", "-status"),
    }
    default_sort = "newest"
    create_url_name = "panel:product-create"
    create_label = "Add Product"

    def get_base_queryset(self):
        return super().get_base_queryset().select_related("category").alias(sale_value=Product.price_sort_expression())

    @staticmethod
    def _filter_by_stock(queryset, value):
        if value == "available":
            return queryset.filter(stock__gt=0)
        if value == "low":
            return queryset.filter(stock__gt=0, stock__lte=F("low_stock_threshold"))
        if value == "out":
            return queryset.filter(stock=0)
        return queryset

    def get_filter_specs(self):
        category_choices = [
            (str(cid), cname)
            for cid, cname in Category.objects.order_by("name").values_list("id", "name")
        ]
        stock_choices = (
            ("available", "In Stock"),
            ("low", "Low Stock"),
            ("out", "Out of Stock"),
        )
        return (
            ("category", "Category", category_choices, "category_id"),
            ("status", "Status", Product.Status.choices),
            ("stock", "Stock", stock_choices, self._filter_by_stock),
        )


class ProductDetailView(StaffRequiredMixin, PanelPageMixin, DetailView):
    model = Product
    template_name = "panel/product_detail.html"
    context_object_name = "product"
    active_nav = "products"

    def get_queryset(self):
        return Product.objects.select_related("category")

    def get_page_title(self):
        return self.object.name

    def get_page_subtitle(self):
        return f"SKU {self.object.sku} • {self.object.category.name}"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["sanitized_details"] = sanitize_rich_html(self.object.product_details)
        return context


class ProductCreateView(StaffRequiredMixin, PanelFormMessageMixin, CreateView):
    model = Product
    form_class = ProductForm
    template_name = "panel/model_form.html"
    page_title = "Add Product"
    page_subtitle = "Create a new catalog product"
    active_nav = "products"
    back_url_name = "panel:product-list"
    submit_label = "Create Product"
    success_message = "Product created successfully."
    success_url = reverse_lazy("panel:product-list")


class ProductUpdateView(StaffRequiredMixin, PanelFormMessageMixin, UpdateView):
    model = Product
    form_class = ProductForm
    template_name = "panel/model_form.html"
    page_title = "Edit Product"
    page_subtitle = "Update product details and stock levels"
    active_nav = "products"
    back_url_name = "panel:product-list"
    submit_label = "Update Product"
    success_message = "Product updated successfully."
    success_url = reverse_lazy("panel:product-list")


class ProductDeleteView(StaffRequiredMixin, SafeDeleteMixin, DeleteView):
    model = Product
    template_name = "panel/model_confirm_delete.html"
    page_title = "Delete Product"
    page_subtitle = "Confirm product removal"
    active_nav = "products"
    back_url_name = "panel:product-list"
    success_message = "Product deleted successfully."
    protected_message = "This product cannot be deleted because it is referenced by existing orders."
    success_url = reverse_lazy("panel:product-list")


# ---------------------------------------------------------------------------
# Categories CRUD
# ---------------------------------------------------------------------------


class CategoryListView(StaffRequiredMixin, ModelListMixin, ListView):
    model = Category
    template_name = "panel/category_list.html"
    context_object_name = "categories"
    page_title = "Categories"
    page_subtitle = "Organize products into structured collections"
    active_nav = "categories"
    search_fields = ("name", "slug", "description")
    search_placeholder = "Search categories..."
    filter_specs = (
        ("active", "Visibility", (("__true__", "Active"), ("__false__", "Inactive")), "is_active"),
    )
    sort_options = {
        "name": ("Name (A-Z)", "name"),
        "-name": ("Name (Z-A)", "-name"),
        "slug": ("Slug (A-Z)", "slug"),
        "-slug": ("Slug (Z-A)", "-slug"),
        "products_desc": ("Most Products", "-product_count"),
        "products_asc": ("Fewest Products", "product_count"),
        "active": ("Status (Inactive First)", "is_active"),
        "-active": ("Status (Active First)", "-is_active"),
        "newest": ("Newest First", "-created_at"),
    }
    default_sort = "name"
    create_url_name = "panel:category-create"
    create_label = "Add Category"

    def get_base_queryset(self):
        return super().get_base_queryset().annotate(product_count=Count("products"))


class CategoryCreateView(StaffRequiredMixin, PanelFormMessageMixin, CreateView):
    model = Category
    form_class = CategoryForm
    template_name = "panel/model_form.html"
    page_title = "Add Category"
    page_subtitle = "Create a new product category"
    active_nav = "categories"
    back_url_name = "panel:category-list"
    submit_label = "Create Category"
    success_message = "Category created successfully."
    success_url = reverse_lazy("panel:category-list")


class CategoryUpdateView(StaffRequiredMixin, PanelFormMessageMixin, UpdateView):
    model = Category
    form_class = CategoryForm
    template_name = "panel/model_form.html"
    page_title = "Edit Category"
    page_subtitle = "Update category metadata"
    active_nav = "categories"
    back_url_name = "panel:category-list"
    submit_label = "Update Category"
    success_message = "Category updated successfully."
    success_url = reverse_lazy("panel:category-list")


class CategoryDeleteView(StaffRequiredMixin, SafeDeleteMixin, DeleteView):
    model = Category
    template_name = "panel/model_confirm_delete.html"
    page_title = "Delete Category"
    page_subtitle = "Confirm category removal"
    active_nav = "categories"
    back_url_name = "panel:category-list"
    success_message = "Category deleted successfully."
    protected_message = "Cannot delete this category because products are still assigned to it."
    success_url = reverse_lazy("panel:category-list")


# ---------------------------------------------------------------------------
# Customers CRUD
# ---------------------------------------------------------------------------


class CustomerListView(StaffRequiredMixin, ModelListMixin, ListView):
    model = Customer
    template_name = "panel/customer_list.html"
    context_object_name = "customers"
    page_title = "Customers"
    page_subtitle = "Directory of store buyers and order history"
    active_nav = "customers"
    search_fields = ("full_name", "email", "phone", "city")
    search_placeholder = "Search name, email, phone, or city..."
    filter_specs = (
        ("active", "Status", (("__true__", "Active"), ("__false__", "Inactive")), "is_active"),
    )
    sort_options = {
        "newest": ("Joined: Newest First", "-created_at"),
        "oldest": ("Joined: Oldest First", "created_at"),
        "name": ("Name (A-Z)", "full_name"),
        "-name": ("Name (Z-A)", "-full_name"),
        "phone": ("Phone (A-Z)", "phone"),
        "-phone": ("Phone (Z-A)", "-phone"),
        "city": ("City (A-Z)", "city"),
        "-city": ("City (Z-A)", "-city"),
        "orders_desc": ("Most Orders", "-order_count"),
        "orders_asc": ("Fewest Orders", "order_count"),
        "spent_desc": ("Highest Spend", "-total_spent"),
        "spent_asc": ("Lowest Spend", "total_spent"),
        "-active": ("Status (Active First)", "-is_active"),
        "active": ("Status (Inactive First)", "is_active"),
    }
    default_sort = "newest"
    create_url_name = "panel:customer-create"
    create_label = "Add Customer"

    def get_base_queryset(self):
        non_customer_roles = (User.Role.ADMIN, User.Role.MANAGER, User.Role.STAFF)
        non_customer_emails = User.objects.filter(
            Q(role__in=non_customer_roles) | Q(is_staff=True)
        ).values("email")
        return (
            super()
            .get_base_queryset()
            .exclude(user__role__in=non_customer_roles)
            .exclude(user__is_staff=True)
            .exclude(email__in=non_customer_emails)
            .annotate(
                order_count=Count("orders"),
                total_spent=Coalesce(
                    Sum("orders__total_amount", filter=~Q(orders__status=Order.Status.CANCELLED)),
                    Decimal("0.00"),
                ),
            )
        )


class CustomerDetailView(StaffRequiredMixin, PanelPageMixin, DetailView):
    model = Customer
    template_name = "panel/customer_detail.html"
    context_object_name = "customer"
    active_nav = "customers"

    def get_page_title(self):
        return self.object.full_name

    def get_page_subtitle(self):
        return self.object.email

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        orders_qs = self.object.orders.annotate(item_count=Count("items")).order_by("-created_at")
        summary = self.object.orders.aggregate(
            total_orders=Count("id"),
            lifetime_spend=Coalesce(
                Sum("total_amount", filter=~Q(status=Order.Status.CANCELLED)),
                Decimal("0.00"),
            ),
        )
        context["customer_orders"] = orders_qs[:15]
        context["customer_summary"] = summary
        return context


class CustomerCreateView(StaffRequiredMixin, PanelFormMessageMixin, CreateView):
    model = Customer
    form_class = CustomerForm
    template_name = "panel/model_form.html"
    page_title = "Add Customer"
    page_subtitle = "Register a new customer record"
    active_nav = "customers"
    back_url_name = "panel:customer-list"
    submit_label = "Create Customer"
    success_message = "Customer created successfully."
    success_url = reverse_lazy("panel:customer-list")


class CustomerUpdateView(StaffRequiredMixin, PanelFormMessageMixin, UpdateView):
    model = Customer
    form_class = CustomerForm
    template_name = "panel/model_form.html"
    page_title = "Edit Customer"
    page_subtitle = "Update customer contact details"
    active_nav = "customers"
    back_url_name = "panel:customer-list"
    submit_label = "Update Customer"
    success_message = "Customer updated successfully."
    success_url = reverse_lazy("panel:customer-list")


class CustomerDeleteView(StaffRequiredMixin, SafeDeleteMixin, DeleteView):
    model = Customer
    template_name = "panel/model_confirm_delete.html"
    page_title = "Delete Customer"
    page_subtitle = "Confirm customer removal"
    active_nav = "customers"
    back_url_name = "panel:customer-list"
    success_message = "Customer deleted successfully."
    protected_message = "Cannot delete this customer because related records depend on them."
    success_url = reverse_lazy("panel:customer-list")

    def _get_deletable_customer_user(self, customer):
        """Return the linked non-staff customer User account, if safe to delete."""
        linked_user = customer.user
        if (
            linked_user is not None
            and linked_user.pk != self.request.user.pk
            and linked_user.role == User.Role.CUSTOMER
            and not linked_user.is_staff
            and not linked_user.is_superuser
        ):
            return linked_user
        return None

    def pre_delete_error(self, obj):
        if obj.user_id and obj.user_id == self.request.user.pk:
            return "You cannot delete the customer profile linked to your currently signed-in account."
        return None

    def perform_delete(self, obj):
        linked_user = self._get_deletable_customer_user(obj)
        obj.delete()
        if linked_user is not None:
            linked_user.delete()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        order_count = self.object.orders.count()
        linked_user = self._get_deletable_customer_user(self.object)
        warnings = []
        if order_count:
            plural = "s" if order_count != 1 else ""
            warnings.append(f"{order_count} associated order{plural}")
        if linked_user is not None:
            warnings.append(f"customer login account ({linked_user.email})")
        if warnings:
            context["delete_warning"] = (
                "Warning: Deleting this customer will also permanently delete "
                + " and ".join(warnings)
                + "."
            )
        return context


# ---------------------------------------------------------------------------
# Orders CRUD & Line-Item Management
# ---------------------------------------------------------------------------


class OrderListView(StaffRequiredMixin, ModelListMixin, ListView):
    model = Order
    template_name = "panel/order_list.html"
    context_object_name = "orders"
    page_title = "Orders"
    page_subtitle = "Track fulfillment, payment status, and totals"
    active_nav = "orders"
    search_fields = ("order_number", "customer__full_name", "customer__email")
    search_placeholder = "Search order # or customer..."
    filter_specs = (
        ("status", "Order Status", Order.Status.choices),
        ("payment_status", "Payment", Order.PaymentStatus.choices),
    )
    sort_options = {
        "newest": ("Newest First", "-created_at"),
        "oldest": ("Oldest First", "created_at"),
        "order_num": ("Order # (A-Z)", "order_number"),
        "-order_num": ("Order # (Z-A)", "-order_number"),
        "customer": ("Customer (A-Z)", "customer__full_name"),
        "-customer": ("Customer (Z-A)", "-customer__full_name"),
        "items_desc": ("Most Items", "-item_count"),
        "items_asc": ("Fewest Items", "item_count"),
        "status": ("Status (A-Z)", "status"),
        "-status": ("Status (Z-A)", "-status"),
        "payment": ("Payment (A-Z)", "payment_status"),
        "-payment": ("Payment (Z-A)", "-payment_status"),
        "total_desc": ("Amount: High to Low", "-total_amount"),
        "total_asc": ("Amount: Low to High", "total_amount"),
    }
    default_sort = "newest"
    create_url_name = "panel:order-create"
    create_label = "New Order"

    def get_base_queryset(self):
        return (
            super()
            .get_base_queryset()
            .select_related("customer", "created_by")
            .annotate(item_count=Count("items"))
        )


class OrderDetailView(StaffRequiredMixin, PanelPageMixin, DetailView):
    model = Order
    template_name = "panel/order_detail.html"
    context_object_name = "order"
    active_nav = "orders"

    def get_queryset(self):
        return Order.objects.select_related("customer", "created_by").prefetch_related(
            "items__product__category"
        )

    def get_page_title(self):
        return f"Order {self.object.order_number}"

    def get_page_subtitle(self):
        return f"Customer: {self.object.customer.full_name}"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_choices"] = Order.Status.choices
        context["payment_choices"] = Order.PaymentStatus.choices
        return context


class OrderQuickStatusView(StaffRequiredMixin, View):
    """Update order fulfillment or payment status cleanly via POST."""

    def post(self, request, pk):
        order = get_object_or_404(Order, pk=pk)
        new_status = request.POST.get("status", "")
        new_payment = request.POST.get("payment_status", "")
        valid_statuses = {choice[0] for choice in Order.Status.choices}
        valid_payments = {choice[0] for choice in Order.PaymentStatus.choices}

        updated_fields = []
        if new_status in valid_statuses and new_status != order.status:
            order.status = new_status
            updated_fields.append("status")
        if new_payment in valid_payments and new_payment != order.payment_status:
            order.payment_status = new_payment
            updated_fields.append("payment_status")

        if updated_fields:
            order.save(update_fields=[*updated_fields, "updated_at"])
            messages.success(request, f"Order {order.order_number} updated.")
        return redirect("panel:order-detail", pk=order.pk)


class BaseOrderFormView(StaffRequiredMixin, PanelPageMixin, View):
    """Shared handler for creating and updating orders with inline OrderItems."""

    template_name = "panel/order_form.html"
    active_nav = "orders"
    is_create = True

    def get_object(self, pk=None):
        if pk is None:
            return Order()
        return get_object_or_404(
            Order.objects.select_related("customer").prefetch_related("items__product"),
            pk=pk,
        )

    def build_context(self, order, order_form, item_formset):
        product_prices = {
            str(prod.pk): str(prod.effective_price)
            for prod in Product.objects.all()
        }
        return {
            "order": order,
            "form": order_form,
            "formset": item_formset,
            "product_prices": product_prices,
            "is_create": self.is_create,
            "page_title": "New Order" if self.is_create else f"Edit {order.order_number}",
            "page_subtitle": (
                "Select a customer and add line items"
                if self.is_create
                else "Modify order details or line items"
            ),
            "active_nav": self.active_nav,
        }

    def get(self, request, pk=None):
        order = self.get_object(pk)
        order_form = OrderForm(instance=order)
        item_formset = OrderItemFormSet(instance=order, prefix="items")
        return render(
            request,
            self.template_name,
            self.build_context(order, order_form, item_formset),
        )

    def post(self, request, pk=None):
        order = self.get_object(pk)
        order_form = OrderForm(request.POST, instance=order)
        item_formset = OrderItemFormSet(request.POST, instance=order, prefix="items")

        if order_form.is_valid() and item_formset.is_valid():
            saved_order = save_order_with_items(order_form, item_formset, user=request.user)
            action_word = "created" if self.is_create else "updated"
            messages.success(
                request,
                f"Order {saved_order.order_number} {action_word} successfully.",
            )
            return redirect("panel:order-detail", pk=saved_order.pk)

        return render(
            request,
            self.template_name,
            self.build_context(order, order_form, item_formset),
        )


class OrderCreateView(BaseOrderFormView):
    is_create = True


class OrderUpdateView(BaseOrderFormView):
    is_create = False


class OrderDeleteView(StaffRequiredMixin, SafeDeleteMixin, DeleteView):
    model = Order
    template_name = "panel/model_confirm_delete.html"
    page_title = "Delete Order"
    page_subtitle = "Confirm order deletion"
    active_nav = "orders"
    back_url_name = "panel:order-list"
    success_message = "Order deleted successfully."
    success_url = reverse_lazy("panel:order-list")


# ---------------------------------------------------------------------------
# Users CRUD (Administrator only)
# ---------------------------------------------------------------------------


class UserListView(AdminRoleRequiredMixin, ModelListMixin, ListView):
    model = User
    template_name = "panel/user_list.html"
    context_object_name = "users"
    page_title = "Users & Roles"
    page_subtitle = "Manage staff and administrator accounts"
    active_nav = "users"
    search_fields = ("email", "full_name", "phone")
    search_placeholder = "Search email, name, or phone..."
    filter_specs = (
        (
            "role",
            "Role",
            (
                (User.Role.ADMIN, "Administrator"),
                (User.Role.MANAGER, "Manager"),
                (User.Role.STAFF, "Staff"),
            ),
        ),
        ("active", "Status", (("__true__", "Active"), ("__false__", "Inactive")), "is_active"),
    )
    sort_options = {
        "newest": ("Newest First", "-date_joined"),
        "name": ("Name (A-Z)", "full_name"),
        "-name": ("Name (Z-A)", "-full_name"),
        "email": ("Email (A-Z)", "email"),
        "role": ("Role (A-Z)", "role"),
        "-role": ("Role (Z-A)", "-role"),
        "-active": ("Status (Active First)", "-is_active"),
        "active": ("Status (Inactive First)", "is_active"),
        "oldest": ("Joined: Oldest First", "date_joined"),
    }
    default_sort = "newest"
    create_url_name = "panel:user-create"
    create_label = "Add User"

    def get_base_queryset(self):
        return super().get_base_queryset().exclude(role=User.Role.CUSTOMER)


class UserCreateView(AdminRoleRequiredMixin, PanelFormMessageMixin, CreateView):
    model = User
    form_class = PanelUserCreateForm
    template_name = "panel/model_form.html"
    page_title = "Add User"
    page_subtitle = "Create a new staff or admin account"
    active_nav = "users"
    back_url_name = "panel:user-list"
    submit_label = "Create User"
    success_message = "User account created successfully."
    success_url = reverse_lazy("panel:user-list")


class StaffTargetMixin:
    def get_queryset(self):
        users = super().get_queryset().exclude(role=User.Role.CUSTOMER)
        if not self.request.user.is_superuser:
            users = users.filter(is_superuser=False)
        return users


class UserUpdateView(AdminRoleRequiredMixin, StaffTargetMixin, PanelFormMessageMixin, UpdateView):
    model = User
    form_class = PanelUserUpdateForm
    template_name = "panel/model_form.html"
    page_title = "Edit User"
    page_subtitle = "Update profile, role, or reset password"
    active_nav = "users"
    back_url_name = "panel:user-list"
    submit_label = "Update User"
    success_message = "User account updated successfully."
    success_url = reverse_lazy("panel:user-list")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["current_user"] = self.request.user
        return kwargs


class UserDeleteView(AdminRoleRequiredMixin, StaffTargetMixin, SafeDeleteMixin, DeleteView):
    model = User
    template_name = "panel/model_confirm_delete.html"
    page_title = "Delete User"
    page_subtitle = "Confirm user account removal"
    active_nav = "users"
    back_url_name = "panel:user-list"
    success_message = "User account deleted successfully."
    success_url = reverse_lazy("panel:user-list")

    def pre_delete_error(self, obj):
        if obj.pk == self.request.user.pk:
            return "You cannot delete the currently signed-in account."
        return None


# ---------------------------------------------------------------------------
# Coupons CRUD, Courier Settings & Admin Self-Profile
# ---------------------------------------------------------------------------


class CouponListView(StaffRequiredMixin, ModelListMixin, ListView):
    model = Coupon
    template_name = "panel/coupon_list.html"
    context_object_name = "coupons"
    page_title = "Coupons"
    page_subtitle = "Manage checkout promotional coupon codes"
    active_nav = "coupons"
    search_fields = ("code",)
    search_placeholder = "Search coupon code..."
    filter_specs = (
        ("discount_type", "Type", Coupon.DiscountType.choices),
        ("active", "Status", (("__true__", "Active"), ("__false__", "Inactive")), "is_active"),
    )
    sort_options = {
        "newest": ("Newest First", "-created_at"),
        "code": ("Code (A-Z)", "code"),
        "-code": ("Code (Z-A)", "-code"),
        "value_desc": ("Highest Discount", "-discount_value"),
        "value_asc": ("Lowest Discount", "discount_value"),
        "min_asc": ("Min Order: Low to High", "min_order_amount"),
        "min_desc": ("Min Order: High to Low", "-min_order_amount"),
        "used": ("Most Used", "-times_used"),
        "-used": ("Least Used", "times_used"),
        "-active": ("Active First", "-is_active"),
        "active": ("Inactive First", "is_active"),
    }
    default_sort = "newest"
    create_url_name = "panel:coupon-create"
    create_label = "Add Coupon"


class CouponCreateView(StaffRequiredMixin, PanelFormMessageMixin, CreateView):
    model = Coupon
    form_class = CouponForm
    template_name = "panel/model_form.html"
    page_title = "Add Coupon"
    page_subtitle = "Create a promotional discount code"
    active_nav = "coupons"
    back_url_name = "panel:coupon-list"
    submit_label = "Create Coupon"
    success_message = "Coupon created successfully."
    success_url = reverse_lazy("panel:coupon-list")


class CouponUpdateView(StaffRequiredMixin, PanelFormMessageMixin, UpdateView):
    model = Coupon
    form_class = CouponForm
    template_name = "panel/model_form.html"
    page_title = "Edit Coupon"
    page_subtitle = "Update coupon rules and limits"
    active_nav = "coupons"
    back_url_name = "panel:coupon-list"
    submit_label = "Update Coupon"
    success_message = "Coupon updated successfully."
    success_url = reverse_lazy("panel:coupon-list")


class CouponDeleteView(StaffRequiredMixin, SafeDeleteMixin, DeleteView):
    model = Coupon
    template_name = "panel/model_confirm_delete.html"
    page_title = "Delete Coupon"
    page_subtitle = "Confirm coupon removal"
    active_nav = "coupons"
    back_url_name = "panel:coupon-list"
    success_message = "Coupon deleted successfully."
    success_url = reverse_lazy("panel:coupon-list")


class CourierSettingUpdateView(StaffRequiredMixin, PanelPageMixin, View):
    """Allow admins to configure Inside Dhaka and Outside Dhaka courier charges."""

    template_name = "panel/courier_settings.html"
    page_title = "Courier Charges"
    page_subtitle = "Configure delivery fees for Inside Dhaka and Outside Dhaka"
    active_nav = "courier"

    def get(self, request):
        setting = CourierSetting.get_solo()
        form = CourierSettingForm(instance=setting)
        context = self.get_context_data(form=form, setting=setting)
        return render(request, self.template_name, context)

    def post(self, request):
        setting = CourierSetting.get_solo()
        form = CourierSettingForm(request.POST, instance=setting)
        if form.is_valid():
            form.save()
            messages.success(request, "Courier charges updated successfully.")
            return redirect("panel:courier-settings")
        context = self.get_context_data(form=form, setting=setting)
        return render(request, self.template_name, context)


class AdminProfileView(StaffRequiredMixin, PanelPageMixin, View):
    """Allow signed-in admin/staff users to update their own profile and password."""

    template_name = "panel/profile.html"
    page_title = "My Profile"
    page_subtitle = "Update your personal details and password"
    active_nav = "profile"

    def get(self, request):
        form = ProfileUpdateForm(instance=request.user)
        return render(request, self.template_name, self.get_context_data(form=form))

    def post(self, request):
        form = ProfileUpdateForm(request.POST, instance=request.user)
        if form.is_valid():
            user = form.save()
            if form.cleaned_data.get("new_password"):
                update_session_auth_hash(request, user)
            messages.success(request, "Your admin profile has been updated.")
            return redirect("panel:profile")
        return render(request, self.template_name, self.get_context_data(form=form))
