from django.contrib import admin
from .models import Product, StockAdjustment


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "category",
        "unit",
        "purchase_price",
        "selling_price",
        "stock_quantity",
        "low_stock_limit",
        "is_low_stock",
    )
    search_fields = ("name",)
    list_filter = ("category",)


@admin.register(StockAdjustment)
class StockAdjustmentAdmin(admin.ModelAdmin):
    list_display = ("product", "adjustment_type", "quantity", "reason", "created_at")
    list_filter = ("adjustment_type", "created_at")
    search_fields = ("product__name", "reason")
