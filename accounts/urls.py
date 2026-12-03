from django.urls import path

from .views import AdminLogoutView, CustomerRegisterView, MainLoginView

app_name = "accounts"

urlpatterns = [
    path("login/", MainLoginView.as_view(), name="login"),
    path("register/", CustomerRegisterView.as_view(), name="register"),
    path("logout/", AdminLogoutView.as_view(), name="logout"),
]
