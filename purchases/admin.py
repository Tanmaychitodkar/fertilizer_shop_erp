from django.contrib import admin
from .models import Supplier, Purchase, PurchaseItem, SupplierPayment


class PurchaseItemInline(admin.TabularInline):
    model = PurchaseItem
    extra = 1


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "opening_balance", "current_balance")
    search_fields = ("name", "phone")


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = ("invoice_number", "supplier", "purchase_date", "total_amount", "paid_amount", "payment_mode")
    list_filter = ("payment_mode", "purchase_date")
    search_fields = ("invoice_number", "supplier__name")
    inlines = [PurchaseItemInline]


@admin.register(SupplierPayment)
class SupplierPaymentAdmin(admin.ModelAdmin):
    list_display = ("supplier", "amount", "payment_date", "payment_mode", "reference_number")
    list_filter = ("payment_mode", "payment_date")
    search_fields = ("supplier__name", "reference_number")
