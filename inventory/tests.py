from decimal import Decimal
from django.test import TestCase
from .models import Product, StockAdjustment


class ProductInventoryTests(TestCase):
    def test_low_stock_property(self):
        p = Product.objects.create(
            name="DAP 50kg",
            category="Fertilizer",
            unit="bag",
            purchase_price=Decimal("1350.00"),
            selling_price=Decimal("1400.00"),
            stock_quantity=Decimal("5.00"),
            low_stock_limit=Decimal("10.00"),
        )
        self.assertTrue(p.is_low_stock)

        p.stock_quantity = Decimal("15.00")
        p.save()
        self.assertFalse(p.is_low_stock)

    def test_stock_adjustment(self):
        p = Product.objects.create(
            name="Chlorpyrifos 20% EC",
            category="Pesticide",
            unit="liter",
            purchase_price=Decimal("350.00"),
            selling_price=Decimal("450.00"),
            stock_quantity=Decimal("20.00"),
        )
        adj = StockAdjustment.objects.create(
            product=p,
            adjustment_type="SUB",
            quantity=Decimal("2.00"),
            reason="1 bottle damaged in transit",
        )
        p.stock_quantity -= adj.quantity
        p.save()
        self.assertEqual(p.stock_quantity, Decimal("18.00"))
