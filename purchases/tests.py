from decimal import Decimal
from datetime import date
from django.test import TestCase
from inventory.models import Product
from .models import Supplier, Purchase, PurchaseItem, SupplierPayment


class PurchasesTests(TestCase):
    def setUp(self):
        self.supplier = Supplier.objects.create(
            name="IFFCO State Distributor",
            phone="9988776655",
            opening_balance=Decimal("2000.00"),
        )
        self.product = Product.objects.create(
            name="MOP (Muriate of Potash)",
            category="Fertilizer",
            unit="bag",
            purchase_price=Decimal("1700.00"),
            selling_price=Decimal("1800.00"),
            stock_quantity=Decimal("10.00"),
        )

    def test_supplier_running_balance(self):
        # 1. Opening balance is 2000
        self.assertEqual(self.supplier.current_balance, Decimal("2000.00"))

        # 2. Add purchase bill of 10 bags at 1700 = 17,000 (paid 5,000)
        p = Purchase.objects.create(
            supplier=self.supplier,
            invoice_number="BILL-201",
            purchase_date=date.today(),
            total_amount=Decimal("17000.00"),
            paid_amount=Decimal("5000.00"),
            payment_mode="PARTIAL",
        )
        PurchaseItem.objects.create(
            purchase=p,
            product=self.product,
            quantity=Decimal("10.00"),
            unit_cost=Decimal("1700.00"),
            total_cost=Decimal("17000.00"),
        )
        SupplierPayment.objects.create(
            supplier=self.supplier,
            purchase=p,
            amount=Decimal("5000.00"),
            payment_date=date.today(),
        )

        # Balance: 2000 + 17000 - 5000 = 14000
        self.assertEqual(self.supplier.current_balance, Decimal("14000.00"))
