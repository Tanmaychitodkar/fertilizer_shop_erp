from decimal import Decimal
from datetime import date, timedelta
from django.test import TestCase, Client
from inventory.models import Product
from .models import Customer, Sale, SaleItem, CustomerPayment, InterestCharge
from .interest_service import calculate_customer_interest, post_approved_interest


class SalesTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(
            name="Suresh Shinde",
            phone="9822001122",
            opening_balance=Decimal("500.00"),
        )
        self.product = Product.objects.create(
            name="Zinc Sulphate 33%",
            category="Fertilizer",
            unit="kg",
            purchase_price=Decimal("60.00"),
            selling_price=Decimal("80.00"),
            stock_quantity=Decimal("100.00"),
        )

    def test_sale_creation_and_balance(self):
        sale = Sale.objects.create(
            invoice_number="INV-99901",
            customer=self.customer,
            customer_name=self.customer.name,
            sale_date=date.today(),
            subtotal=Decimal("800.00"),
            discount=Decimal("50.00"),
            total_amount=Decimal("750.00"),
            paid_amount=Decimal("250.00"),
            balance_due=Decimal("500.00"),
            payment_mode="PARTIAL",
            payment_status="PARTIAL",
        )
        SaleItem.objects.create(
            sale=sale,
            product=self.product,
            product_name=self.product.name,
            quantity=Decimal("10.00"),
            unit_price=Decimal("80.00"),
            unit_cost=self.product.purchase_price,
            total_price=Decimal("800.00"),
            total_cost=Decimal("600.00"),
        )

        # Customer balance = opening 500 + balance_due 500 = 1000.00
        self.assertEqual(self.customer.current_balance, Decimal("1000.00"))

        # Customer pays 600
        CustomerPayment.objects.create(
            customer=self.customer,
            amount=Decimal("600.00"),
            payment_date=date.today(),
            payment_mode="UPI",
        )
        self.assertEqual(self.customer.current_balance, Decimal("400.00"))


class CustomerCreditInterestTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.today = date(2026, 8, 1)

        # Customer with interest explicitly enabled
        self.customer = Customer.objects.create(
            name="Ramesh Patil (Farmer)",
            phone="9876500001",
            credit_limit=Decimal("50000.00"),
            opening_balance=Decimal("0.00"),
            interest_enabled=True,
            monthly_interest_rate=Decimal("1.50"), # 1.5% / month
            grace_period_days=30, # 30 days grace period
        )

    def test_interest_disabled_customer(self):
        """Test that customers with interest disabled accumulate 0 interest and cannot be charged"""
        disabled_cust = Customer.objects.create(
            name="Cash Only Customer",
            phone="9876500002",
            interest_enabled=False,
        )
        Sale.objects.create(
            invoice_number="INV-DIS-1",
            customer=disabled_cust,
            customer_name=disabled_cust.name,
            sale_date=self.today - timedelta(days=90), # 90 days ago
            total_amount=Decimal("10000.00"),
            paid_amount=Decimal("0.00"),
            balance_due=Decimal("10000.00"),
            payment_mode="CREDIT",
        )

        result = calculate_customer_interest(disabled_cust, as_of_date=self.today)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["total_proposed_interest"], Decimal("0.00"))

    def test_invoice_within_grace_period(self):
        """Test that invoices within grace period (e.g., 15 days out of 30) accrue 0 interest"""
        Sale.objects.create(
            invoice_number="INV-GRACE-1",
            customer=self.customer,
            customer_name=self.customer.name,
            sale_date=self.today - timedelta(days=15), # 15 days old, grace period is 30 days
            total_amount=Decimal("10000.00"),
            paid_amount=Decimal("0.00"),
            balance_due=Decimal("10000.00"),
            payment_mode="CREDIT",
        )

        result = calculate_customer_interest(self.customer, as_of_date=self.today)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["total_proposed_interest"], Decimal("0.00"))
        self.assertEqual(result["max_overdue_days"], 0)

    def test_invoice_overdue_by_one_month(self):
        """
        Test invoice overdue by exactly 30 days after grace period:
        Invoice date: 60 days before as_of_date (30 days grace + 30 days overdue).
        Principal: Rs 10,000. Monthly rate: 1.5%.
        Expected Interest: 10,000 * 1.5% * (30 / 30) = Rs 150.00.
        """
        sale = Sale.objects.create(
            invoice_number="INV-OVERDUE-1",
            customer=self.customer,
            customer_name=self.customer.name,
            sale_date=self.today - timedelta(days=60), # 60 days old
            total_amount=Decimal("10000.00"),
            paid_amount=Decimal("0.00"),
            balance_due=Decimal("10000.00"),
            payment_mode="CREDIT",
        )

        result = calculate_customer_interest(self.customer, as_of_date=self.today)
        self.assertEqual(result["total_proposed_interest"], Decimal("150.00"))
        self.assertEqual(result["max_overdue_days"], 30)

        # Post interest and check ledger entry
        charges = post_approved_interest(self.customer, as_of_date=self.today)
        self.assertEqual(len(charges), 1)
        self.assertEqual(charges[0].amount, Decimal("150.00"))
        self.assertEqual(charges[0].days_overdue, 30)

        # Check customer balance updated: Principal 10,000 + Interest 150 = 10,150
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.principal_balance, Decimal("10000.00"))
        self.assertEqual(self.customer.total_posted_interest, Decimal("150.00"))
        self.assertEqual(self.customer.current_balance, Decimal("10150.00"))

    def test_partial_payment_during_interest_period(self):
        """
        Test that interest is calculated ONLY on the remaining unpaid principal.
        Invoice total: 10,000. Partial payment made: 4,000. Unpaid principal: 6,000.
        Overdue: 30 days @ 1.5%/mo.
        Expected Interest: 6,000 * 1.5% * (30 / 30) = Rs 90.00.
        """
        Sale.objects.create(
            invoice_number="INV-PARTIAL-1",
            customer=self.customer,
            customer_name=self.customer.name,
            sale_date=self.today - timedelta(days=60),
            total_amount=Decimal("10000.00"),
            paid_amount=Decimal("4000.00"), # 4,000 paid upfront or later
            balance_due=Decimal("6000.00"),
            payment_mode="PARTIAL",
        )

        result = calculate_customer_interest(self.customer, as_of_date=self.today)
        self.assertEqual(result["total_principal"], Decimal("6000.00"))
        self.assertEqual(result["total_proposed_interest"], Decimal("90.00"))

    def test_fully_paid_invoice_accrues_zero_interest(self):
        """Test that fully paid invoices (balance_due = 0) are never charged interest"""
        Sale.objects.create(
            invoice_number="INV-PAID-1",
            customer=self.customer,
            customer_name=self.customer.name,
            sale_date=self.today - timedelta(days=90),
            total_amount=Decimal("10000.00"),
            paid_amount=Decimal("10000.00"),
            balance_due=Decimal("0.00"),
            payment_mode="CASH",
            payment_status="PAID",
        )

        result = calculate_customer_interest(self.customer, as_of_date=self.today)
        self.assertEqual(result["total_proposed_interest"], Decimal("0.00"))

    def test_multiple_invoices_with_different_dates(self):
        """
        Test multiple invoices with different ages:
        Inv 1: 60 days old (30 days grace + 30 days overdue) -> 10,000 @ 1.5% * (30/30) = 150
        Inv 2: 45 days old (30 days grace + 15 days overdue) -> 10,000 @ 1.5% * (15/30) = 75
        Inv 3: 20 days old (within 30 days grace) -> 0
        Total Proposed: 150 + 75 + 0 = 225.00
        """
        Sale.objects.create(
            invoice_number="INV-MULT-1",
            customer=self.customer,
            sale_date=self.today - timedelta(days=60),
            total_amount=Decimal("10000.00"),
            balance_due=Decimal("10000.00"),
            payment_mode="CREDIT",
        )
        Sale.objects.create(
            invoice_number="INV-MULT-2",
            customer=self.customer,
            sale_date=self.today - timedelta(days=45),
            total_amount=Decimal("10000.00"),
            balance_due=Decimal("10000.00"),
            payment_mode="CREDIT",
        )
        Sale.objects.create(
            invoice_number="INV-MULT-3",
            customer=self.customer,
            sale_date=self.today - timedelta(days=20),
            total_amount=Decimal("10000.00"),
            balance_due=Decimal("10000.00"),
            payment_mode="CREDIT",
        )

        result = calculate_customer_interest(self.customer, as_of_date=self.today)
        self.assertEqual(result["total_proposed_interest"], Decimal("225.00"))

    def test_repeated_calculation_and_duplicate_prevention(self):
        """
        Test that posting interest sets interest_calculated_up_to on invoices,
        preventing duplicate charges if calculation is run again on the same date.
        """
        sale = Sale.objects.create(
            invoice_number="INV-DUP-PREV",
            customer=self.customer,
            sale_date=self.today - timedelta(days=60),
            total_amount=Decimal("10000.00"),
            balance_due=Decimal("10000.00"),
            payment_mode="CREDIT",
        )

        # 1st posting: 150.00 interest
        charges = post_approved_interest(self.customer, as_of_date=self.today)
        self.assertEqual(len(charges), 1)
        self.assertEqual(charges[0].amount, Decimal("150.00"))

        sale.refresh_from_db()
        self.assertEqual(sale.interest_calculated_up_to, self.today)

        # 2nd calculation on same date: Proposed interest MUST be 0
        repeat_result = calculate_customer_interest(self.customer, as_of_date=self.today)
        self.assertEqual(repeat_result["total_proposed_interest"], Decimal("0.00"))

        # Re-running post on same date creates 0 additional charges
        second_charges = post_approved_interest(self.customer, as_of_date=self.today)
        self.assertEqual(len(second_charges), 0)

        # 3rd calculation 30 days later: Charges only for the new 30 days period
        future_date = self.today + timedelta(days=30)
        future_result = calculate_customer_interest(self.customer, as_of_date=future_date)
        self.assertEqual(future_result["total_proposed_interest"], Decimal("150.00"))

    def test_opening_balance_and_ledger_integration_with_payment(self):
        """
        Test full ledger lifecycle:
        - Customer has opening balance of 2,000.
        - Credit invoice of 5,000.
        - Interest of 75 posted.
        - Balance = 2,000 + 5,000 + 75 = 7,075.
        - Customer makes payment of 3,000.
        - New balance = 4,075.
        """
        cust = Customer.objects.create(
            name="Vikas Jagtap",
            phone="9876500003",
            opening_balance=Decimal("2000.00"),
            interest_enabled=True,
            monthly_interest_rate=Decimal("1.50"),
            grace_period_days=30,
        )

        sale = Sale.objects.create(
            invoice_number="INV-LEDGER-1",
            customer=cust,
            sale_date=self.today - timedelta(days=45), # 15 days overdue
            total_amount=Decimal("5000.00"),
            balance_due=Decimal("5000.00"),
            payment_mode="CREDIT",
        )

        # Interest for 15 days on 5000 @ 1.5%: 5000 * 0.015 * (15/30) = 37.50
        charges = post_approved_interest(cust, as_of_date=self.today)
        self.assertEqual(len(charges), 1)
        self.assertEqual(charges[0].amount, Decimal("37.50"))

        # Check balance: 2000 + 5000 + 37.50 = 7037.50
        self.assertEqual(cust.current_balance, Decimal("7037.50"))

        # Farmer makes payment of 3000
        CustomerPayment.objects.create(
            customer=cust,
            amount=Decimal("3000.00"),
            payment_date=self.today,
            payment_mode="CASH",
        )

        # New balance: 7037.50 - 3000 = 4037.50
        cust.refresh_from_db()
        self.assertEqual(cust.current_balance, Decimal("4037.50"))

        # Verify customer detail view renders ledger with all entries
        response = self.client.get(f"/sales/customers/{cust.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["current_balance"], Decimal("4037.50"))
        self.assertEqual(response.context["total_posted_interest"], Decimal("37.50"))

    def test_historical_opening_balance_interest_and_duplicate_prevention(self):
        """
        Test that an old customer with debt from 90 days ago:
        - Accrues simple interest on historical opening balance past the grace period.
        - 90 days ago with 30d grace = 60 days overdue.
        - Principal 20,000 @ 1.5%/month for 60 days = 20,000 * 0.015 * (60/30) = ₹600.00.
        - Posting interest creates InterestCharge with sale=None and updates opening_balance_interest_calculated_up_to.
        - Re-running on same date yields 0 additional interest.
        """
        old_date = self.today - timedelta(days=90)
        old_customer = Customer.objects.create(
            name="Balasaheb Deshmukh (Old Udhar)",
            phone="9823000999",
            opening_balance=Decimal("20000.00"),
            opening_balance_date=old_date,
            opening_balance_reference="Old Bahi Khata 2025 Pg 14",
            interest_enabled=True,
            monthly_interest_rate=Decimal("1.50"),
            grace_period_days=30,
        )

        # 1. Preview calculation
        preview = calculate_customer_interest(old_customer, as_of_date=self.today)
        self.assertTrue(preview["eligible"])
        self.assertEqual(len(preview["items"]), 1)
        item = preview["items"][0]
        self.assertEqual(item["type"], "OPENING_BALANCE")
        self.assertEqual(item["days_overdue"], 60)
        self.assertEqual(item["interest_amount"], Decimal("600.00"))
        self.assertEqual(preview["total_proposed_interest"], Decimal("600.00"))

        # 2. Approve and post interest
        charges = post_approved_interest(old_customer, as_of_date=self.today, notes="Historical khata interest")
        self.assertEqual(len(charges), 1)
        charge = charges[0]
        self.assertIsNone(charge.sale)
        self.assertEqual(charge.amount, Decimal("600.00"))
        self.assertEqual(charge.days_overdue, 60)
        self.assertEqual(charge.principal_amount, Decimal("20000.00"))

        # Customer balance updated: 20000 + 600 = 20600
        old_customer.refresh_from_db()
        self.assertEqual(old_customer.current_balance, Decimal("20600.00"))
        self.assertEqual(old_customer.opening_balance_interest_calculated_up_to, self.today)

        # 3. Duplicate prevention: recalculating on the same date should yield 0
        repeat_preview = calculate_customer_interest(old_customer, as_of_date=self.today)
        self.assertEqual(repeat_preview["total_proposed_interest"], Decimal("0.00"))
        repeat_charges = post_approved_interest(old_customer, as_of_date=self.today)
        self.assertEqual(len(repeat_charges), 0)

        # 4. Next month (30 days later): only 30 additional days should be charged
        future_date = self.today + timedelta(days=30)
        future_preview = calculate_customer_interest(old_customer, as_of_date=future_date)
        # 20,000 * 0.015 * (30/30) = 300.00
        self.assertEqual(future_preview["total_proposed_interest"], Decimal("300.00"))

    def test_historical_opening_balance_fifo_payment_reduction(self):
        """
        Test that direct payments reduce the historical opening balance first (FIFO),
        lowering the principal on which interest is charged.
        - Opening balance = 10,000 from 60 days ago (30 overdue).
        - Customer made payment of 4,000.
        - Unpaid opening principal = 6,000.
        - Interest = 6,000 * 0.015 * (30/30) = ₹90.00.
        """
        old_date = self.today - timedelta(days=60)
        cust = Customer.objects.create(
            name="Pandurang Kadam",
            phone="9823111222",
            opening_balance=Decimal("10000.00"),
            opening_balance_date=old_date,
            interest_enabled=True,
            monthly_interest_rate=Decimal("1.50"),
            grace_period_days=30,
        )

        CustomerPayment.objects.create(
            customer=cust,
            amount=Decimal("4000.00"),
            payment_date=self.today - timedelta(days=10),
            payment_mode="CASH",
        )

        preview = calculate_customer_interest(cust, as_of_date=self.today)
        self.assertEqual(len(preview["items"]), 1)
        item = preview["items"][0]
        self.assertEqual(item["principal"], Decimal("6000.00"))
        self.assertEqual(item["interest_amount"], Decimal("90.00"))

    def test_customer_form_handles_opening_balance_date_and_reference(self):
        """Test customer create and edit views successfully save opening_balance_date and reference"""
        # Create customer via POST
        create_data = {
            "name": "Tanaji More",
            "phone": "9890123456",
            "credit_limit": "25000",
            "opening_balance": "15000",
            "opening_balance_date": "2025-04-10",
            "opening_balance_reference": "Book #3 Pg 19",
            "interest_enabled": "1",
            "monthly_interest_rate": "1.75",
            "grace_period_days": "15",
        }
        res = self.client.post("/sales/customers/add/", create_data, follow=True)
        self.assertEqual(res.status_code, 200)

        cust = Customer.objects.get(name="Tanaji More")
        self.assertEqual(cust.opening_balance, Decimal("15000.00"))
        self.assertEqual(str(cust.opening_balance_date), "2025-04-10")
        self.assertEqual(cust.opening_balance_reference, "Book #3 Pg 19")
        self.assertTrue(cust.interest_enabled)
        self.assertEqual(cust.monthly_interest_rate, Decimal("1.75"))
        self.assertEqual(cust.grace_period_days, 15)

        # Edit customer via POST
        edit_data = create_data.copy()
        edit_data["opening_balance_reference"] = "Updated Book #3 Pg 20"
        edit_data["opening_balance_date"] = "2025-03-15"
        edit_res = self.client.post(f"/sales/customers/{cust.pk}/edit/", edit_data, follow=True)
        self.assertEqual(edit_res.status_code, 200)

        cust.refresh_from_db()
        self.assertEqual(str(cust.opening_balance_date), "2025-03-15")
        self.assertEqual(cust.opening_balance_reference, "Updated Book #3 Pg 20")
