from decimal import Decimal
import json
from datetime import date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction, IntegrityError
from django.db.models import Sum, Q
from .models import Supplier, Purchase, PurchaseItem, SupplierPayment
from inventory.models import Product


def supplier_list(request):
    search_query = request.GET.get("q", "").strip()
    suppliers = Supplier.objects.all()

    if search_query:
        suppliers = suppliers.filter(Q(name__icontains=search_query) | Q(phone__icontains=search_query))

    suppliers_data = []
    total_payable_sum = Decimal("0.00")

    for s in suppliers:
        cur_bal = s.current_balance
        if cur_bal > 0:
            total_payable_sum += cur_bal
        suppliers_data.append({
            "supplier": s,
            "current_balance": cur_bal,
            "total_purchases": s.total_purchases,
            "total_paid": s.total_paid,
        })

    return render(request, "purchases/supplier_list.html", {
        "suppliers_data": suppliers_data,
        "search_query": search_query,
        "total_payable_sum": total_payable_sum,
        "suppliers_count": len(suppliers_data),
    })


def supplier_create(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        phone = request.POST.get("phone", "").strip()
        address = request.POST.get("address", "").strip()
        opening_balance = Decimal(request.POST.get("opening_balance", "0") or "0")
        notes = request.POST.get("notes", "").strip()

        if not name:
            messages.error(request, "Supplier name is required.")
            return redirect("purchases:supplier_create")

        supplier = Supplier.objects.create(
            name=name,
            phone=phone,
            address=address,
            opening_balance=opening_balance,
            notes=notes,
        )
        messages.success(request, f"Supplier '{supplier.name}' registered successfully.")
        return redirect("purchases:supplier_detail", pk=supplier.pk)

    return render(request, "purchases/supplier_form.html", {
        "title": "Register New Supplier",
    })


def supplier_edit(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)

    if request.method == "POST":
        supplier.name = request.POST.get("name", "").strip()
        supplier.phone = request.POST.get("phone", "").strip()
        supplier.address = request.POST.get("address", "").strip()
        supplier.opening_balance = Decimal(request.POST.get("opening_balance", "0") or "0")
        supplier.notes = request.POST.get("notes", "").strip()

        if not supplier.name:
            messages.error(request, "Supplier name is required.")
            return redirect("purchases:supplier_edit", pk=pk)

        supplier.save()
        messages.success(request, f"Supplier '{supplier.name}' updated.")
        return redirect("purchases:supplier_detail", pk=supplier.pk)

    return render(request, "purchases/supplier_form.html", {
        "supplier": supplier,
        "title": f"Edit Supplier: {supplier.name}",
    })


def supplier_detail(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)

    # Compile unified ledger transactions chronologically
    purchases = supplier.purchases.all()
    payments = supplier.payments.all()

    ledger_entries = []

    # 1. Opening balance entry
    if supplier.opening_balance != 0:
        ledger_entries.append({
            "date": supplier.created_at.date(),
            "type": "Opening Balance",
            "reference": "Initial balance",
            "debit": supplier.opening_balance if supplier.opening_balance > 0 else Decimal("0.00"),
            "credit": abs(supplier.opening_balance) if supplier.opening_balance < 0 else Decimal("0.00"),
            "notes": "Starting ledger balance",
        })

    # 2. Purchases (Bills increase payable / debit to account)
    for p in purchases:
        ledger_entries.append({
            "date": p.purchase_date,
            "type": "Purchase Bill",
            "reference": f"Bill #{p.invoice_number}",
            "debit": p.total_amount,
            "credit": Decimal("0.00"),
            "notes": f"{p.items.count()} items | Mode: {p.payment_mode}",
            "link": f"/purchases/{p.id}/",
        })

    # 3. Payments made to supplier (decrease payable / credit to account)
    for pay in payments:
        ledger_entries.append({
            "date": pay.payment_date,
            "type": "Payment Made",
            "reference": pay.reference_number or f"Payment #{pay.id}",
            "debit": Decimal("0.00"),
            "credit": pay.amount,
            "notes": f"Mode: {pay.payment_mode} {(' - ' + pay.notes) if pay.notes else ''}",
            "link": None,
        })

    # Sort ledger chronologically
    ledger_entries.sort(key=lambda x: x["date"])

    # Calculate running balance
    running_balance = Decimal("0.00")
    for entry in ledger_entries:
        running_balance += entry["debit"] - entry["credit"]
        entry["running_balance"] = running_balance

    return render(request, "purchases/supplier_detail.html", {
        "supplier": supplier,
        "ledger_entries": reversed(ledger_entries), # Show newest first for table view
        "current_balance": supplier.current_balance,
        "total_purchases": supplier.total_purchases,
        "total_paid": supplier.total_paid,
        "today": date.today().isoformat(),
    })


def supplier_payment_create(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)

    if request.method == "POST":
        amount = Decimal(request.POST.get("amount", "0") or "0")
        payment_date = request.POST.get("payment_date") or date.today().isoformat()
        payment_mode = request.POST.get("payment_mode", "CASH")
        reference_number = request.POST.get("reference_number", "").strip()
        notes = request.POST.get("notes", "").strip()

        if amount <= 0:
            messages.error(request, "Payment amount must be greater than zero.")
            return redirect("purchases:supplier_detail", pk=pk)

        with transaction.atomic():
            SupplierPayment.objects.create(
                supplier=supplier,
                amount=amount,
                payment_date=payment_date,
                payment_mode=payment_mode,
                reference_number=reference_number,
                notes=notes,
            )

        messages.success(request, f"Recorded payment of ₹{amount} to {supplier.name}.")
    return redirect("purchases:supplier_detail", pk=pk)


def purchase_list(request):
    search_query = request.GET.get("q", "").strip()
    purchases = Purchase.objects.select_related("supplier").prefetch_related("items").all()

    if search_query:
        purchases = purchases.filter(
            Q(invoice_number__icontains=search_query) |
            Q(supplier__name__icontains=search_query)
        )

    total_purchases_amount = purchases.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    total_paid_amount = purchases.aggregate(total=Sum("paid_amount"))["total"] or Decimal("0.00")
    total_balance_due = total_purchases_amount - total_paid_amount

    return render(request, "purchases/purchase_list.html", {
        "purchases": purchases,
        "search_query": search_query,
        "total_purchases_amount": total_purchases_amount,
        "total_paid_amount": total_paid_amount,
        "total_balance_due": max(total_balance_due, Decimal("0.00")),
    })


def purchase_create(request):
    if request.method == "POST":
        supplier_id = request.POST.get("supplier_id")
        invoice_number = request.POST.get("invoice_number", "").strip()
        purchase_date = request.POST.get("purchase_date") or date.today().isoformat()
        payment_mode = request.POST.get("payment_mode", "CREDIT")
        paid_amount_input = Decimal(request.POST.get("paid_amount", "0") or "0")
        notes = request.POST.get("notes", "").strip()

        # Parse item rows from form (arrays of product_id, quantity, unit_cost)
        product_ids = request.POST.getlist("item_product_id[]")
        quantities = request.POST.getlist("item_quantity[]")
        unit_costs = request.POST.getlist("item_unit_cost[]")

        if not supplier_id or not invoice_number:
            messages.error(request, "Supplier and Invoice Number are required.")
            return redirect("purchases:purchase_create")

        supplier = get_object_or_404(Supplier, pk=supplier_id)

        # Check for duplicate bill from this supplier
        if Purchase.objects.filter(supplier=supplier, invoice_number=invoice_number).exists():
            messages.error(request, f"Invoice #{invoice_number} from supplier '{supplier.name}' has already been recorded!")
            return redirect("purchases:purchase_create")

        if not product_ids:
            messages.error(request, "Please add at least one item to the purchase bill.")
            return redirect("purchases:purchase_create")

        try:
            with transaction.atomic():
                # Calculate total
                items_to_create = []
                total_bill_amount = Decimal("0.00")

                for p_id, qty_str, cost_str in zip(product_ids, quantities, unit_costs):
                    if not p_id or not qty_str:
                        continue
                    qty = Decimal(qty_str)
                    cost = Decimal(cost_str or "0")
                    if qty <= 0:
                        continue
                    line_total = qty * cost
                    total_bill_amount += line_total
                    items_to_create.append({
                        "product_id": int(p_id),
                        "quantity": qty,
                        "unit_cost": cost,
                        "total_cost": line_total,
                    })

                if not items_to_create:
                    messages.error(request, "No valid items entered.")
                    return redirect("purchases:purchase_create")

                paid_amount = min(paid_amount_input, total_bill_amount)

                # Create Purchase record
                purchase = Purchase.objects.create(
                    supplier=supplier,
                    invoice_number=invoice_number,
                    purchase_date=purchase_date,
                    total_amount=total_bill_amount,
                    paid_amount=paid_amount,
                    payment_mode=payment_mode,
                    notes=notes,
                )

                # Create PurchaseItems and update stock + latest purchase_price atomically
                for item in items_to_create:
                    product = Product.objects.select_for_update().get(pk=item["product_id"])
                    
                    PurchaseItem.objects.create(
                        purchase=purchase,
                        product=product,
                        quantity=item["quantity"],
                        unit_cost=item["unit_cost"],
                        total_cost=item["total_cost"],
                    )

                    # Inward Stock Addition
                    product.stock_quantity += item["quantity"]
                    # Update standard purchase price to latest cost
                    if item["unit_cost"] > 0:
                        product.purchase_price = item["unit_cost"]
                    product.save()

                # If an immediate payment was made, record SupplierPayment linked to this bill
                if paid_amount > 0:
                    SupplierPayment.objects.create(
                        supplier=supplier,
                        purchase=purchase,
                        amount=paid_amount,
                        payment_date=purchase_date,
                        payment_mode=payment_mode if payment_mode in ["CASH", "UPI"] else "CASH",
                        reference_number=f"Paid on Inward Bill #{invoice_number}",
                        notes=f"Immediate payment against Bill #{invoice_number}",
                    )

            messages.success(request, f"Purchase Bill #{invoice_number} recorded successfully! Stock increased.")
            return redirect("purchases:purchase_detail", pk=purchase.pk)

        except IntegrityError:
            messages.error(request, f"A bill with invoice #{invoice_number} already exists for this supplier.")
            return redirect("purchases:purchase_create")
        except Exception as e:
            messages.error(request, f"Error saving purchase bill: {str(e)}")
            return redirect("purchases:purchase_create")

    suppliers = Supplier.objects.all().order_by("name")
    products = Product.objects.all().order_by("name")

    return render(request, "purchases/purchase_form.html", {
        "suppliers": suppliers,
        "products": products,
        "today": date.today().isoformat(),
    })


def purchase_detail(request, pk):
    purchase = get_object_or_404(Purchase.objects.select_related("supplier").prefetch_related("items__product"), pk=pk)
    return render(request, "purchases/purchase_detail.html", {
        "purchase": purchase,
    })
