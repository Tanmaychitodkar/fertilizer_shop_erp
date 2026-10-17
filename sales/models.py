from decimal import Decimal
from django.db import models
from django.db.models import Sum


class Customer(models.Model):
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True, db_index=True)
    address = models.TextField(blank=True)
    credit_limit = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Maximum allowed credit")
    opening_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Initial balance owed by customer")
    opening_balance_date = models.DateField(
        null=True,
        blank=True,
        help_text="Historical date when the opening debt was incurred",
    )
    opening_balance_reference = models.CharField(
        max_length=150,
        blank=True,
        help_text="Optional reference note for opening balance (e.g. Old Register page 12)",
    )
    opening_balance_interest_calculated_up_to = models.DateField(
        null=True,
        blank=True,
        help_text="Date up to which interest on opening balance has been calculated and posted",
    )
    notes = models.TextField(blank=True)

    # Configurable Credit Interest Settings
    interest_enabled = models.BooleanField(
        default=False,
        help_text="Enable monthly credit simple interest for this customer",
    )
    monthly_interest_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("1.50"),
        help_text="Agreed monthly simple interest rate in percent (e.g. 1.50 for 1.5%/month)",
    )
    grace_period_days = models.PositiveIntegerField(
        default=30,
        help_text="Grace period in days from invoice date before interest begins accruing",
    )
    interest_start_date = models.DateField(
        null=True,
        blank=True,
        help_text="Optional agreed date from which interest calculation starts",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.phone})" if self.phone else self.name

    @property
    def total_billed(self):
        val = self.sales.aggregate(total=Sum("total_amount"))["total"]
        return val or Decimal("0.00")

    @property
    def total_paid(self):
        # Sum of direct payments recorded plus paid amounts on sales
        payments_val = self.payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        sale_paid_val = self.sales.aggregate(total=Sum("paid_amount"))["total"] or Decimal("0.00")
        return payments_val + sale_paid_val

    @property
    def total_posted_interest(self):
        val = self.interest_charges.aggregate(total=Sum("amount"))["total"]
        return val or Decimal("0.00")

    @property
    def principal_balance(self):
        # Unpaid principal owed: Opening balance + Sum of unpaid balance_due on sales - direct customer payments
        sale_dues = self.sales.aggregate(dues=Sum("balance_due"))["dues"] or Decimal("0.00")
        direct_payments = self.payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        return self.opening_balance + sale_dues - direct_payments

    @property
    def current_balance(self):
        # Total due including posted interest charges
        return self.principal_balance + self.total_posted_interest

    @property
    def last_interest_date(self):
        last_charge = self.interest_charges.order_by("-calculation_date", "-id").first()
        return last_charge.calculation_date if last_charge else None


class Sale(models.Model):
    PAYMENT_MODES = [
        ("CASH", "Cash"),
        ("UPI", "UPI / Bank Transfer"),
        ("CREDIT", "Credit (Udhar)"),
        ("PARTIAL", "Partial Payment"),
    ]
    PAYMENT_STATUS_CHOICES = [
        ("PAID", "Paid"),
        ("PARTIAL", "Partially Paid"),
        ("UNPAID", "Unpaid / Credit"),
    ]

    invoice_number = models.CharField(max_length=50, unique=True, db_index=True)
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="sales")
    customer_name = models.CharField(max_length=150, blank=True, help_text="Stored customer name (for cash/walk-ins)")
    customer_phone = models.CharField(max_length=20, blank=True)
    sale_date = models.DateField(db_index=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text="Net amount after discount")
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    balance_due = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_mode = models.CharField(max_length=20, choices=PAYMENT_MODES, default="CASH")
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default="PAID")
    interest_calculated_up_to = models.DateField(
        null=True,
        blank=True,
        help_text="Date up to which credit interest has been calculated and posted to prevent duplicate charging",
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-sale_date", "-id"]

    def __str__(self):
        return f"Invoice #{self.invoice_number} ({self.customer_name or 'Walk-in'}) - {self.total_amount}"

    @property
    def total_cost(self):
        val = self.items.aggregate(total=Sum("total_cost"))["total"]
        return val or Decimal("0.00")

    @property
    def gross_profit(self):
        return self.total_amount - self.total_cost


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT, related_name="sale_items")
    product_name = models.CharField(max_length=150)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, help_text="Selling price per unit")
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, help_text="Recorded cost price per unit at sale time")
    total_price = models.DecimalField(max_digits=12, decimal_places=2)
    total_cost = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.product_name} x {self.quantity}"

    @property
    def profit(self):
        return self.total_price - self.total_cost


class CustomerPayment(models.Model):
    PAYMENT_MODES = [
        ("CASH", "Cash"),
        ("UPI", "UPI / Bank Transfer"),
        ("CHEQUE", "Cheque"),
        ("OTHER", "Other"),
    ]

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="payments")
    sale = models.ForeignKey(Sale, on_delete=models.SET_NULL, null=True, blank=True, related_name="linked_payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_date = models.DateField(db_index=True)
    payment_mode = models.CharField(max_length=20, choices=PAYMENT_MODES, default="CASH")
    reference_number = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-payment_date", "-id"]

    def __str__(self):
        return f"Payment of {self.amount} from {self.customer.name} on {self.payment_date}"


class InterestCharge(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="interest_charges")
    sale = models.ForeignKey(Sale, on_delete=models.SET_NULL, null=True, blank=True, related_name="interest_charges")
    calculation_date = models.DateField(db_index=True, help_text="Date interest was posted to customer ledger")
    period_start_date = models.DateField(help_text="Start date of the overdue interest period")
    period_end_date = models.DateField(help_text="End date of the overdue interest period")
    principal_amount = models.DecimalField(max_digits=12, decimal_places=2, help_text="Unpaid principal amount charged")
    interest_rate = models.DecimalField(max_digits=5, decimal_places=2, help_text="Monthly simple interest rate (%)")
    days_overdue = models.PositiveIntegerField(help_text="Number of overdue days calculated")
    amount = models.DecimalField(max_digits=10, decimal_places=2, help_text="Calculated interest amount")
    reference_number = models.CharField(max_length=100, blank=True, help_text="Unique audit reference")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-calculation_date", "-id"]

    def __str__(self):
        return f"Interest ₹{self.amount} for {self.customer.name} ({self.period_start_date} to {self.period_end_date})"
