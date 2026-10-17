
from django.db import models


class Supplier(models.Model):
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    opening_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    @property
    def total_purchases(self):
        from django.db.models import Sum
        val = self.purchases.aggregate(total=Sum("total_amount"))["total"]
        return val or 0

    @property
    def total_paid(self):
        from django.db.models import Sum
        val = self.payments.aggregate(total=Sum("amount"))["total"]
        return val or 0

    @property
    def current_balance(self):
        # Positive balance = amount shop owes to supplier
        return self.opening_balance + self.total_purchases - self.total_paid


class Purchase(models.Model):
    PAYMENT_MODES = [
        ("CASH", "Cash"),
        ("UPI", "UPI / Bank Transfer"),
        ("CREDIT", "Credit (Pay Later)"),
        ("PARTIAL", "Partial Payment"),
    ]

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchases")
    invoice_number = models.CharField(max_length=100, help_text="Supplier's bill or invoice number")
    purchase_date = models.DateField()
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_mode = models.CharField(max_length=20, choices=PAYMENT_MODES, default="CREDIT")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-purchase_date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["supplier", "invoice_number"], name="unique_supplier_invoice")
        ]

    def __str__(self):
        return f"Purchase #{self.invoice_number} - {self.supplier.name}"

    @property
    def balance_due(self):
        return max(self.total_amount - self.paid_amount, 0)


class PurchaseItem(models.Model):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT, related_name="purchase_items")
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, help_text="Actual purchase cost per unit")
    total_cost = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.product.name} x {self.quantity} ({self.total_cost})"


class SupplierPayment(models.Model):
    PAYMENT_MODES = [
        ("CASH", "Cash"),
        ("UPI", "UPI / Bank Transfer"),
        ("CHEQUE", "Cheque"),
        ("OTHER", "Other"),
    ]

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="payments")
    purchase = models.ForeignKey(Purchase, on_delete=models.SET_NULL, null=True, blank=True, related_name="linked_payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_date = models.DateField()
    payment_mode = models.CharField(max_length=20, choices=PAYMENT_MODES, default="CASH")
    reference_number = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-payment_date", "-id"]

    def __str__(self):
        return f"Payment of {self.amount} to {self.supplier.name} on {self.payment_date}"
