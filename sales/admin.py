from django.contrib import admin
from .models import Customer, Sale, SaleItem, CustomerPayment, InterestCharge


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 1


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "phone",
        "interest_enabled",
        "monthly_interest_rate",
        "grace_period_days",
        "opening_balance",
        "principal_balance",
        "total_posted_interest",
        "current_balance",
    )
    list_filter = ("interest_enabled",)
    search_fields = ("name", "phone")


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "customer_name",
        "sale_date",
        "total_amount",
        "paid_amount",
        "balance_due",
        "interest_calculated_up_to",
        "payment_status",
        "payment_mode",
    )
    list_filter = ("payment_status", "payment_mode", "sale_date")
    search_fields = ("invoice_number", "customer_name", "customer_phone")
    inlines = [SaleItemInline]


@admin.register(CustomerPayment)
class CustomerPaymentAdmin(admin.ModelAdmin):
    list_display = ("customer", "amount", "payment_date", "payment_mode", "reference_number")
    list_filter = ("payment_mode", "payment_date")
    search_fields = ("customer__name", "reference_number")


@admin.register(InterestCharge)
class InterestChargeAdmin(admin.ModelAdmin):
    list_display = (
        "reference_number",
        "customer",
        "sale",
        "calculation_date",
        "period_start_date",
        "period_end_date",
        "principal_amount",
        "interest_rate",
        "days_overdue",
        "amount",
    )
    list_filter = ("calculation_date", "interest_rate")
    search_fields = ("customer__name", "reference_number")
