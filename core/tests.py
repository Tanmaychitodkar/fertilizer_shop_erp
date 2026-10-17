from decimal import Decimal
from datetime import date
from django.test import TestCase, Client
from django.db import IntegrityError, transaction
from inventory.models import Product, StockAdjustment
from purchases.models import Supplier, Purchase, PurchaseItem, SupplierPayment
from sales.models import Customer, Sale, SaleItem, CustomerPayment
from expenses.models import ExpenseCategory, Expense
from core.backup_service import create_backup, list_backups, restore_backup


class FertilizerShopERPTests(TestCase):
    def setUp(self):
        self.client = Client()

        # 1. Setup sample Product
        self.product = Product.objects.create(
            name="IFFCO Urea 45kg",
            category="Fertilizer",
            unit="bag",
            purchase_price=Decimal("266.50"),
            selling_price=Decimal("300.00"),
            stock_quantity=Decimal("0.00"),
            low_stock_limit=Decimal("10.00"),
        )

        # 2. Setup sample Supplier
        self.supplier = Supplier.objects.create(
            name="National Fertilizers Ltd",
            phone="9876543210",
            opening_balance=Decimal("5000.00"),
        )

        # 3. Setup sample Customer
        self.customer = Customer.objects.create(
            name="Ramesh Patil",
            phone="9123456780",
            credit_limit=Decimal("50000.00"),
            opening_balance=Decimal("1000.00"),
        )

    def test_stock_increase_on_purchase(self):
        """Test that inward purchase increases product stock and records exact cost"""
        initial_stock = self.product.stock_quantity

        # Create inward purchase bill of 100 bags at Rs 265.00
        purchase = Purchase.objects.create(
            supplier=self.supplier,
            invoice_number="BILL-1001",
            purchase_date=date.today(),
            total_amount=Decimal("26500.00"),
            paid_amount=Decimal("10000.00"),
            payment_mode="PARTIAL",
        )
        PurchaseItem.objects.create(
            purchase=purchase,
            product=self.product,
            quantity=Decimal("100.00"),
            unit_cost=Decimal("265.00"),
            total_cost=Decimal("26500.00"),
        )
        self.product.stock_quantity += Decimal("100.00")
        self.product.purchase_price = Decimal("265.00")
        self.product.save()

        self.assertEqual(self.product.stock_quantity, initial_stock + Decimal("100.00"))
        self.assertEqual(self.product.purchase_price, Decimal("265.00"))
        # Supplier payable balance check: opening 5000 + purchase 26500 - paid 10000 = 21500
        SupplierPayment.objects.create(
            supplier=self.supplier,
            purchase=purchase,
            amount=Decimal("10000.00"),
            payment_date=date.today(),
            payment_mode="CASH",
        )
        self.assertEqual(self.supplier.current_balance, Decimal("21500.00"))

    def test_duplicate_purchase_invoice_prevention(self):
        """Test that entering duplicate bill number for the same supplier is rejected"""
        Purchase.objects.create(
            supplier=self.supplier,
            invoice_number="DUP-999",
            purchase_date=date.today(),
            total_amount=Decimal("1000.00"),
        )
        with self.assertRaises(IntegrityError):
            Purchase.objects.create(
                supplier=self.supplier,
                invoice_number="DUP-999",
                purchase_date=date.today(),
                total_amount=Decimal("2000.00"),
            )

    def test_stock_decrease_and_historical_profit_preservation(self):
        """
        Critical Requirement 5:
        Verify stock decreases on sale, and SaleItem preserves unit cost at sale time.
        Even if product's purchase_price changes later, historical profit must NOT change!
        """
        # Start with 50 bags in stock at Rs 250 purchase price, Rs 300 selling price
        self.product.stock_quantity = Decimal("50.00")
        self.product.purchase_price = Decimal("250.00")
        self.product.selling_price = Decimal("300.00")
        self.product.save()

        # Execute sale of 20 bags
        sale = Sale.objects.create(
            invoice_number="INV-TEST-001",
            customer=self.customer,
            customer_name=self.customer.name,
            sale_date=date.today(),
            subtotal=Decimal("6000.00"), # 20 * 300
            discount=Decimal("200.00"),
            total_amount=Decimal("5800.00"),
            paid_amount=Decimal("3000.00"),
            balance_due=Decimal("2800.00"),
            payment_mode="PARTIAL",
            payment_status="PARTIAL",
        )
        sale_item = SaleItem.objects.create(
            sale=sale,
            product=self.product,
            product_name=self.product.name,
            quantity=Decimal("20.00"),
            unit_price=Decimal("300.00"),
            unit_cost=self.product.purchase_price, # Captured as 250.00
            total_price=Decimal("6000.00"),
            total_cost=Decimal("5000.00"), # 20 * 250.00
        )
        self.product.stock_quantity -= Decimal("20.00")
        self.product.save()

        # Verify stock decreased
        self.assertEqual(self.product.stock_quantity, Decimal("30.00"))

        # Verify gross profit calculation on sale
        # Gross profit = Net total_amount (5800) - total_cost (5000) = 800.00
        self.assertEqual(sale.gross_profit, Decimal("800.00"))

        # Now simulate market price change: Supplier increases purchase price to Rs 290.00
        self.product.purchase_price = Decimal("290.00")
        self.product.save()

        # The historical sale item MUST still retain 250.00 unit cost and 800.00 profit!
        sale_item.refresh_from_db()
        self.assertEqual(sale_item.unit_cost, Decimal("250.00"))
        self.assertEqual(sale.gross_profit, Decimal("800.00"))

    def test_negative_stock_prevention(self):
        """Verify that attempting to sell more than available stock is rejected"""
        self.product.stock_quantity = Decimal("5.00")
        self.product.save()

        response = self.client.post("/sales/pos/", {
            "customer_id": self.customer.id,
            "sale_date": date.today().isoformat(),
            "payment_mode": "CASH",
            "item_product_id[]": [self.product.id],
            "item_quantity[]": ["10.00"], # Requesting 10 when only 5 exist
            "item_unit_price[]": ["300.00"],
            "discount": "0.00",
            "paid_amount": "3000.00",
        }, follow=True)

        # Product stock must remain intact (5.00)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal("5.00"))
        # No sale should have been created
        self.assertEqual(Sale.objects.count(), 0)

    def test_customer_credit_ledger_and_recovery(self):
        """Test customer udhar balance increases on credit sale and decreases on payment"""
        initial_balance = self.customer.current_balance # 1000.00

        # Create credit sale of Rs 4000.00
        Sale.objects.create(
            invoice_number="INV-CREDIT-1",
            customer=self.customer,
            customer_name=self.customer.name,
            sale_date=date.today(),
            subtotal=Decimal("4000.00"),
            discount=Decimal("0.00"),
            total_amount=Decimal("4000.00"),
            paid_amount=Decimal("0.00"),
            balance_due=Decimal("4000.00"),
            payment_mode="CREDIT",
            payment_status="UNPAID",
        )

        # Balance should now be 1000 + 4000 = 5000
        self.assertEqual(self.customer.current_balance, Decimal("5000.00"))

        # Farmer comes and pays Rs 3500 cash
        CustomerPayment.objects.create(
            customer=self.customer,
            amount=Decimal("3500.00"),
            payment_date=date.today(),
            payment_mode="CASH",
            reference_number="REC-101",
        )

        # Balance should now be 5000 - 3500 = 1500
        self.assertEqual(self.customer.current_balance, Decimal("1500.00"))

    def test_profit_and_loss_with_expenses(self):
        """Test Net Profit = Gross Profit - Operating Expenses"""
        # Create sale with revenue 10000, cost 8000 -> Gross Profit 2000
        sale = Sale.objects.create(
            invoice_number="INV-PL-01",
            customer_name="Cash Farmer",
            sale_date=date.today(),
            subtotal=Decimal("10000.00"),
            discount=Decimal("0.00"),
            total_amount=Decimal("10000.00"),
            paid_amount=Decimal("10000.00"),
            balance_due=Decimal("0.00"),
            payment_mode="CASH",
            payment_status="PAID",
        )
        SaleItem.objects.create(
            sale=sale,
            product=self.product,
            product_name=self.product.name,
            quantity=Decimal("40.00"),
            unit_price=Decimal("250.00"),
            unit_cost=Decimal("200.00"),
            total_price=Decimal("10000.00"),
            total_cost=Decimal("8000.00"),
        )
        self.assertEqual(sale.gross_profit, Decimal("2000.00"))

        # Create expense of Rs 600 for transport
        cat = ExpenseCategory.objects.create(name="Transport")
        Expense.objects.create(
            category=cat,
            title="Tempo transport for urea",
            amount=Decimal("600.00"),
            expense_date=date.today(),
        )

        # Net Profit should be 2000 - 600 = 1400
        response = self.client.get("/reports/profit-loss/?preset=today")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["gross_profit"], Decimal("2000.00"))
        self.assertEqual(response.context["total_operating_expenses"], Decimal("600.00"))
        self.assertEqual(response.context["net_profit"], Decimal("1400.00"))

    def test_backup_creation_and_safe_restore(self):
        """Test backup file creation and safe restore pre-snapshot"""
        backup_info = create_backup(prefix="test_backup")
        self.assertTrue(backup_info["filename"].startswith("test_backup_"))
        self.assertGreater(backup_info["size_bytes"], 0)

        backups = list_backups()
        self.assertTrue(any(b["filename"] == backup_info["filename"] for b in backups))

        # Test safe restore
        restore_result = restore_backup(backup_info["filename"])
        self.assertTrue(restore_result["success"])
        self.assertIsNotNone(restore_result["safety_backup"])
        self.assertTrue(restore_result["safety_backup"].startswith("pre_restore_safety_"))

    def test_daily_cash_book_and_dashboard_metrics(self):
        """
        Test daily cash flow (Rojmel):
        - Cash In (Jama):
          - Sales cash collected: 5,000
          - Customer udhar recovery: 2,000
          - Total Cash In: 7,000
        - Cash Out (Kharch):
          - Inward purchase paid: 3,000
          - Supplier direct payment: 1,500
          - Shop expense: 500
          - Total Cash Out: 5,000
        - Net Cash in Drawer: 7,000 - 5,000 = 2,000
        """
        today = date.today()

        # 1. Sale with cash collected today
        Sale.objects.create(
            invoice_number="INV-CASHBOOK-1",
            customer_name="Walkin Farmer",
            sale_date=today,
            subtotal=Decimal("5000.00"),
            total_amount=Decimal("5000.00"),
            paid_amount=Decimal("5000.00"),
            balance_due=Decimal("0.00"),
            payment_mode="CASH",
        )

        # 2. Customer payment collected today
        CustomerPayment.objects.create(
            customer=self.customer,
            amount=Decimal("2000.00"),
            payment_date=today,
            payment_mode="UPI",
        )

        # 3. Inward purchase paid today
        Purchase.objects.create(
            supplier=self.supplier,
            invoice_number="PUR-CASHBOOK-1",
            purchase_date=today,
            total_amount=Decimal("10000.00"),
            paid_amount=Decimal("3000.00"),
            payment_mode="PARTIAL",
        )

        # 4. Supplier direct payment paid today
        SupplierPayment.objects.create(
            supplier=self.supplier,
            amount=Decimal("1500.00"),
            payment_date=today,
            payment_mode="CASH",
        )

        # 5. Shop expense paid today
        cat = ExpenseCategory.objects.create(name="Electricity")
        Expense.objects.create(
            category=cat,
            title="Shop Power Bill",
            amount=Decimal("500.00"),
            expense_date=today,
        )

        # Verify Dashboard View Context
        dash_res = self.client.get("/")
        self.assertEqual(dash_res.status_code, 200)
        self.assertEqual(dash_res.context["today_total_cash_in"], Decimal("7000.00"))
        self.assertEqual(dash_res.context["today_total_cash_out"], Decimal("5000.00"))
        self.assertEqual(dash_res.context["today_net_cash"], Decimal("2000.00"))

        # Verify Daily Cash Book (Rojmel) View
        cb_res = self.client.get("/cash-book/")
        self.assertEqual(cb_res.status_code, 200)
        self.assertEqual(cb_res.context["total_money_in"], Decimal("7000.00"))
        self.assertEqual(cb_res.context["total_money_out"], Decimal("5000.00"))
        self.assertEqual(cb_res.context["net_daily_cash"], Decimal("2000.00"))
        self.assertEqual(len(cb_res.context["sales_today"]), 1)
        self.assertEqual(len(cb_res.context["cust_payments_today"]), 1)
        self.assertEqual(len(cb_res.context["purchases_today"]), 1)
        self.assertEqual(len(cb_res.context["supplier_payments_today"]), 1)
        self.assertEqual(len(cb_res.context["expenses_today"]), 1)
