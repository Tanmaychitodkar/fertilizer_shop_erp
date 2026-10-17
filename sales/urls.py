from django.urls import path
from . import views

app_name = "sales"

urlpatterns = [
    path("", views.sale_list, name="sale_list"),
    path("pos/", views.pos_view, name="pos"),
    path("<int:pk>/invoice/", views.sale_invoice, name="sale_invoice"),
    path("customers/", views.customer_list, name="customer_list"),
    path("customers/add/", views.customer_create, name="customer_create"),
    path("customers/<int:pk>/", views.customer_detail, name="customer_detail"),
    path("customers/<int:pk>/edit/", views.customer_edit, name="customer_edit"),
    path("customers/<int:pk>/payment/", views.customer_payment_create, name="customer_payment_create"),
    path("customers/<int:pk>/calculate-interest/", views.customer_calculate_interest, name="customer_calculate_interest"),
]
