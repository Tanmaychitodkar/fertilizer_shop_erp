
from django.db import models


class Product(models.Model):
    CATEGORY_CHOICES = [
        ("Fertilizer", "Fertilizer"),
        ("Seeds", "Seeds"),
        ("Pesticide", "Pesticide"),
        ("Other", "Other"),
    ]

    name = models.CharField(max_length=150)
    category = models.CharField(
        max_length=30,
        choices=CATEGORY_CHOICES,
        default="Fertilizer",
    )
    unit = models.CharField(max_length=20, default="bag")
    purchase_price = models.DecimalField(max_digits=10, decimal_places=2)
    selling_price = models.DecimalField(max_digits=10, decimal_places=2)
    stock_quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )
    low_stock_limit = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=5,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    @property
    def is_low_stock(self):
        return self.stock_quantity <= self.low_stock_limit


class StockAdjustment(models.Model):
    ADJUSTMENT_TYPES = [
        ("ADD", "Add Stock (Found / Audit Surplus)"),
        ("SUB", "Reduce Stock (Damaged / Expired / Lost)"),
    ]

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="adjustments")
    adjustment_type = models.CharField(max_length=10, choices=ADJUSTMENT_TYPES)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.product.name} ({self.adjustment_type} {self.quantity})"
