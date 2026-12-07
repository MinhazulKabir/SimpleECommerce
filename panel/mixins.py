import operator
from functools import reduce
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db import transaction
from django.db.models import ProtectedError, Q
from django.shortcuts import redirect


class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Ensure only active staff users can access the custom admin panel."""

    def test_func(self):
        user = self.request.user
        return bool(user.is_authenticated and user.is_active and user.is_staff)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            messages.error(
                self.request,
                "Your account does not have staff access to the admin panel.",
            )
            return redirect("store:home")
        return super().handle_no_permission()


class AdminRoleRequiredMixin(StaffRequiredMixin):
    """Restrict sensitive user management actions to administrators."""

    def test_func(self):
        if not super().test_func():
            return False
        user = self.request.user
        return user.is_superuser or user.role == "admin"

    def handle_no_permission(self):
        if self.request.user.is_authenticated and self.request.user.is_staff:
            messages.error(self.request, "Only administrators can manage user accounts.")
            return redirect("panel:dashboard")
        return super().handle_no_permission()


class PanelPageMixin:
    """Provide consistent page metadata and navigation state for all panel views."""

    page_title = ""
    page_subtitle = ""
    active_nav = ""

    def get_page_title(self):
        return self.page_title

    def get_page_subtitle(self):
        return self.page_subtitle

    def get_context_data(self, **kwargs):
        parent_get = getattr(super(), "get_context_data", None)
        context = parent_get(**kwargs) if parent_get else dict(kwargs)
        context["page_title"] = self.get_page_title()
        context["page_subtitle"] = self.get_page_subtitle()
        context["active_nav"] = self.active_nav
        return context


class ModelListMixin(PanelPageMixin):
    """Reusable search, filtering, whitelisted DataTable sorting, and pagination."""

    search_fields = ()
    search_placeholder = "Search..."
    filter_specs = ()
    sort_options = {}
    default_sort = ""
    paginate_by = 25
    per_page_choices = ("10", "25", "50", "100", "all")
    create_url_name = ""
    create_label = "Create New"

    def get_filter_specs(self):
        return self.filter_specs

    def get_paginate_by(self, queryset):
        raw_per_page = self.request.GET.get("per_page", str(self.paginate_by)).strip().lower()
        if raw_per_page == "all":
            return None
        if raw_per_page in {"10", "25", "50", "100"}:
            return int(raw_per_page)
        return self.paginate_by

    def get_base_queryset(self):
        return super().get_queryset()

    def get_queryset(self):
        queryset = self.get_base_queryset()

        query = self.request.GET.get("q", "").strip()
        if query and self.search_fields:
            clauses = [Q(**{f"{field}__icontains": query}) for field in self.search_fields]
            queryset = queryset.filter(reduce(operator.or_, clauses))

        for spec in self.get_filter_specs():
            param, _, choices = spec[:3]
            lookup = spec[3] if len(spec) > 3 else param
            value = self.request.GET.get(param, "").strip()
            allowed_values = {str(choice_val) for choice_val, _ in choices}
            if value and value in allowed_values:
                if callable(lookup):
                    queryset = lookup(queryset, value)
                elif value == "__true__":
                    queryset = queryset.filter(**{lookup: True})
                elif value == "__false__":
                    queryset = queryset.filter(**{lookup: False})
                else:
                    queryset = queryset.filter(**{lookup: value})

        sort_key = self.request.GET.get("sort", self.default_sort).strip()
        if sort_key in self.sort_options:
            queryset = queryset.order_by(self.sort_options[sort_key][1])
        elif self.default_sort in self.sort_options:
            queryset = queryset.order_by(self.sort_options[self.default_sort][1])

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        search_query = self.request.GET.get("q", "").strip()
        current_sort = self.request.GET.get("sort", self.default_sort).strip()
        if current_sort not in self.sort_options:
            current_sort = self.default_sort

        current_per_page = self.request.GET.get("per_page", str(self.paginate_by)).strip().lower()
        if current_per_page not in self.per_page_choices:
            current_per_page = str(self.paginate_by)

        filter_controls = []
        has_active_filters = bool(search_query)
        for spec in self.get_filter_specs():
            param, label, choices = spec[:3]
            current_val = self.request.GET.get(param, "").strip()
            if current_val:
                has_active_filters = True
            filter_controls.append(
                {
                    "param": param,
                    "label": label,
                    "choices": [(str(val), text) for val, text in choices],
                    "current": current_val,
                }
            )

        preserved_params = self.request.GET.copy()
        preserved_params.pop("page", None)
        query_without_page = urlencode(preserved_params, doseq=True)

        paginator = context.get("paginator")
        context.update(
            {
                "search_query": search_query,
                "search_placeholder": self.search_placeholder,
                "filter_controls": filter_controls,
                "has_active_filters": has_active_filters,
                "sort_choices": [(key, val[0]) for key, val in self.sort_options.items()],
                "current_sort": current_sort,
                "current_per_page": current_per_page,
                "per_page_choices": self.per_page_choices,
                "query_without_page": query_without_page,
                "total_results": paginator.count if paginator else len(context.get("object_list", ())),
                "create_url_name": self.create_url_name,
                "create_label": self.create_label,
            }
        )
        return context


class PanelFormMessageMixin(PanelPageMixin):
    """Consistent flash feedback and shared cancel URL on create/update views."""

    success_message = "Changes saved successfully."
    back_url_name = ""
    submit_label = "Save Record"

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, self.get_success_message())
        return response

    def get_success_message(self):
        return self.success_message

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["back_url_name"] = self.back_url_name
        context["submit_label"] = self.submit_label
        return context


class SafeDeleteMixin(PanelPageMixin):
    """Handle ProtectedError gracefully when deleting referenced objects."""

    success_message = "Record deleted successfully."
    protected_message = "Cannot delete this record because other records depend on it."
    back_url_name = ""

    def pre_delete_error(self, obj):
        return None

    def perform_delete(self, obj):
        obj.delete()

    def form_valid(self, form):
        obj = self.get_object()
        error_msg = self.pre_delete_error(obj)
        if error_msg:
            messages.error(self.request, error_msg)
            return redirect(self.get_success_url())
        try:
            with transaction.atomic():
                self.perform_delete(obj)
        except ProtectedError:
            messages.error(self.request, self.protected_message)
            return redirect(self.get_success_url())
        messages.success(self.request, self.success_message)
        return redirect(self.get_success_url())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["back_url_name"] = self.back_url_name
        if getattr(self, "model", None):
            context["model_label"] = self.model._meta.verbose_name.title()
        return context
