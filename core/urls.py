from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("cash-book/", views.daily_cash_book, name="daily_cash_book"),
    path("reports/profit-loss/", views.profit_loss_report, name="profit_loss"),
    path("reports/sales/", views.sales_report, name="sales_report"),
    path("reports/stock/", views.stock_report, name="stock_report"),
    path("system/backup/", views.backup_center, name="backup_center"),
    path("system/backup/download/<str:filename>/", views.download_backup, name="download_backup"),
]
