from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from core import views as core_views

reports_patterns = ([
    path("profit-loss/", core_views.profit_loss_report, name="profit_loss"),
    path("sales/", core_views.sales_report, name="sales_report"),
    path("stock/", core_views.stock_report, name="stock_report"),
], "reports")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("inventory/", include("inventory.urls", namespace="inventory")),
    path("purchases/", include("purchases.urls", namespace="purchases")),
    path("sales/", include("sales.urls", namespace="sales")),
    path("expenses/", include("expenses.urls", namespace="expenses")),
    path("reports/", include(reports_patterns, namespace="reports")),
    path("", include("core.urls")),
]
