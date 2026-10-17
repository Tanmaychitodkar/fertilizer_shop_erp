from decimal import Decimal
from datetime import date, datetime
import random
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction, IntegrityError
from django.db.models import Sum, Q
from .models import Customer, Sale, SaleItem, CustomerPayment
from inventory.models import Product


def generate_invoice_number():
    """Generates unique invoice number: INV-YYYYMMDD-XXXX"""
    today_str = date.today().strftime("%Y%m%d")
    for _ in range(10):
        suffix = f"{random.randint(1000, 9999)}"
        inv = f"INV-{today_str}-{suffix}"
        if not Sale.objects.filter(invoice_number=inv).exists():
            return inv
    # Fallback with timestamp seconds
    return f"INV-{today_str}-{datetime.now().strftime('%H%M%S')}"


def pos_view(request):
    """
    Fast POS Billing Interface
    """
    if request.method == "POST":
        customer_id = request.POST.get("customer_id", "").strip()
        customer_name_input = request.POST.get("customer_name", "").strip()
        customer_phone = request.POST.get("customer_phone", "").strip()
        sale_date = request.POST.get("sale_date") or date.today().isoformat()
        discount_input = Decimal(request.POST.get("discount", "0") or "0")
        payment_mode = request.POST.get("payment_mode", "CASH")
        paid_amount_input = Decimal(request.POST.get("paid_amount", "0") or "0")
        notes = request.POST.get("notes", "").strip()

        product_ids = request.POST.getlist("item_product_id[]")
        quantities = request.POST.getlist("item_quantity[]")
        unit_prices = request.POST.getlist("item_unit_price[]")

        if not product_ids:
            messages.error(request, "Please add at least one product to the sale.")
            return redirect("sales:pos")

        # Credit & Partial require a registered or named customer
        customer = None
        if customer_id:
            customer = get_object_or_404(Customer, pk=customer_id)
            customer_name = customer.name
            customer_phone = customer.phone or customer_phone
        else:
            customer_name = customer_name_input or "Walk-in Customer"

        if payment_mode in ["CREDIT", "PARTIAL"] and not customer and not customer_name_input:
            messages.error(request, "Customer name is required for Credit or Partial payment sales.")
            return redirect("sales:pos")

        try:
            with transaction.atomic():
                # 1. Parse and validate items against live database stock
                subtotal = Decimal("0.00")
                items_to_save = []

                for p_id, q_str, p_str in zip(product_ids, quantities, unit_prices):
                    if not p_id or not q_str:
                        continue
                    qty = Decimal(q_str)
                    price = Decimal(p_str or "0")
                    if qty <= 0:
                        continue

                    # Lock product record for atomic stock check and decrement
                    product = Product.objects.select_for_update().get(pk=p_id)

                    # Negative stock prevention check!
                    if product.stock_quantity < qty:
                        messages.error(
                            request,
                            f"Insufficient stock for '{product.name}'! Available: {product.stock_quantity} {product.unit}, Requested: {qty} {product.unit}."
                        )
                        return redirect("sales:pos")

                    line_total = qty * price
                    # Preserve exact purchase cost at the time of sale for historical profit calculations!
                    unit_cost = product.purchase_price
                    total_cost = qty * unit_cost

                    subtotal += line_total
                    items_to_save.append({
                        "product": product,
                        "quantity": qty,
                        "unit_price": price,
                        "unit_cost": unit_cost,
                        "total_price": line_total,
                        "total_cost": total_cost,
                    })

                if not items_to_save:
                    messages.error(request, "No valid items selected.")
                    return redirect("sales:pos")

                discount = min(discount_input, subtotal)
                total_amount = max(subtotal - discount, Decimal("0.00"))

                # Determine paid amount and payment status
                if payment_mode == "CASH" or payment_mode == "UPI":
                    paid_amount = total_amount
                    payment_status = "PAID"
                    balance_due = Decimal("0.00")
                elif payment_mode == "CREDIT":
                    paid_amount = Decimal("0.00")
                    payment_status = "UNPAID"
                    balance_due = total_amount
                elif payment_mode == "PARTIAL":
                    paid_amount = min(paid_amount_input, total_amount)
                    balance_due = total_amount - paid_amount
                    payment_status = "PAID" if balance_due == 0 else "PARTIAL"

                invoice_number = generate_invoice_number()

                # Create Sale record
                sale = Sale.objects.create(
                    invoice_number=invoice_number,
                    customer=customer,
                    customer_name=customer_name,
                    customer_phone=customer_phone,
                    sale_date=sale_date,
                    subtotal=subtotal,
                    discount=discount,
                    total_amount=total_amount,
                    paid_amount=paid_amount,
                    balance_due=balance_due,
                    payment_mode=payment_mode,
                    payment_status=payment_status,
                    notes=notes,
                )

                # Create line items and decrement stock atomically
                for item in items_to_save:
                    prod = item["product"]
                    SaleItem.objects.create(
                        sale=sale,
                        product=prod,
                        product_name=prod.name,
                        quantity=item["quantity"],
                        unit_price=item["unit_price"],
                        unit_cost=item["unit_cost"],
                        total_price=item["total_price"],
                        total_cost=item["total_cost"],
                    )
                    # Decrement product stock
                    prod.stock_quantity -= item["quantity"]
                    prod.save()

            messages.success(request, f"Sale completed! Invoice #{invoice_number} created.")
            return redirect("sales:sale_invoice", pk=sale.pk)

        except Exception as e:
            messages.error(request, f"Transaction failed: {str(e)}")
            return redirect("sales:pos")

    customers = Customer.objects.all().order_by("name")
    products = Product.objects.all().order_by("name")

    return render(request, "sales/pos.html", {
        "customers": customers,
        "products": products,
        "today": date.today().isoformat(),
    })


def sale_invoice(request, pk):
    """
    Printable invoice view (supports standard A4/A5 and 80mm thermal receipt)
    """
    sale = get_object_or_404(
        Sale.objects.select_related("customer").prefetch_related("items__product"),
        pk=pk
    )
    return render(request, "sales/invoice.html", {
        "sale": sale,
    })


def sale_list(request):
    search_query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    mode_filter = request.GET.get("mode", "").strip()

    sales = Sale.objects.select_related("customer").prefetch_related("items").all()

    if search_query:
        sales = sales.filter(
            Q(invoice_number__icontains=search_query) |
            Q(customer_name__icontains=search_query) |
            Q(customer_phone__icontains=search_query)
        )

    if status_filter:
        sales = sales.filter(payment_status=status_filter)

    if mode_filter:
        sales = sales.filter(payment_mode=mode_filter)

    total_revenue = sales.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    total_received = sales.aggregate(total=Sum("paid_amount"))["total"] or Decimal("0.00")
    total_credit_due = sales.aggregate(total=Sum("balance_due"))["total"] or Decimal("0.00")

    return render(request, "sales/sale_list.html", {
        "sales": sales,
        "search_query": search_query,
        "status_filter": status_filter,
        "mode_filter": mode_filter,
        "total_revenue": total_revenue,
        "total_received": total_received,
        "total_credit_due": total_credit_due,
    })


def customer_list(request):
    search_query = request.GET.get("q", "").strip()
    customers = Customer.objects.all()

    if search_query:
        customers = customers.filter(
            Q(name__icontains=search_query) | Q(phone__icontains=search_query)
        )

    customer_data = []
    total_receivable_sum = Decimal("0.00")

    for c in customers:
        balance = c.current_balance
        if balance > 0:
            total_receivable_sum += balance
        customer_data.append({
            "customer": c,
            "principal_balance": c.principal_balance,
            "total_posted_interest": c.total_posted_interest,
            "current_balance": balance,
            "total_billed": c.total_billed,
            "total_paid": c.total_paid,
        })

    return render(request, "sales/customer_list.html", {
        "customer_data": customer_data,
        "search_query": search_query,
        "total_receivable_sum": total_receivable_sum,
        "customer_count": len(customer_data),
    })


def customer_create(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        phone = request.POST.get("phone", "").strip()
        address = request.POST.get("address", "").strip()
        credit_limit = Decimal(request.POST.get("credit_limit", "0") or "0")
        opening_balance = Decimal(request.POST.get("opening_balance", "0") or "0")
        opening_balance_date = request.POST.get("opening_balance_date") or None
        opening_balance_reference = request.POST.get("opening_balance_reference", "").strip()
        notes = request.POST.get("notes", "").strip()

        interest_enabled = request.POST.get("interest_enabled") in ["1", "on", "true"]
        monthly_interest_rate = Decimal(request.POST.get("monthly_interest_rate", "1.50") or "1.50")
        grace_period_days = int(request.POST.get("grace_period_days", "30") or 30)
        interest_start_date = request.POST.get("interest_start_date") or None

        if not name:
            messages.error(request, "Customer name is required.")
            return redirect("sales:customer_create")

        customer = Customer.objects.create(
            name=name,
            phone=phone,
            address=address,
            credit_limit=credit_limit,
            opening_balance=opening_balance,
            opening_balance_date=opening_balance_date,
            opening_balance_reference=opening_balance_reference,
            interest_enabled=interest_enabled,
            monthly_interest_rate=monthly_interest_rate,
            grace_period_days=grace_period_days,
            interest_start_date=interest_start_date,
            notes=notes,
        )
        messages.success(request, f"Customer '{customer.name}' registered.")
        return redirect("sales:customer_detail", pk=customer.pk)

    return render(request, "sales/customer_form.html", {
        "title": "Register New Customer",
    })


def customer_edit(request, pk):
    customer = get_object_or_404(Customer, pk=pk)

    if request.method == "POST":
        customer.name = request.POST.get("name", "").strip()
        customer.phone = request.POST.get("phone", "").strip()
        customer.address = request.POST.get("address", "").strip()
        customer.credit_limit = Decimal(request.POST.get("credit_limit", "0") or "0")
        customer.opening_balance = Decimal(request.POST.get("opening_balance", "0") or "0")
        ob_date_val = request.POST.get("opening_balance_date")
        customer.opening_balance_date = ob_date_val if ob_date_val else None
        customer.opening_balance_reference = request.POST.get("opening_balance_reference", "").strip()
        customer.notes = request.POST.get("notes", "").strip()

        customer.interest_enabled = request.POST.get("interest_enabled") in ["1", "on", "true"]
        customer.monthly_interest_rate = Decimal(request.POST.get("monthly_interest_rate", "1.50") or "1.50")
        customer.grace_period_days = int(request.POST.get("grace_period_days", "30") or 30)
        start_date_val = request.POST.get("interest_start_date")
        customer.interest_start_date = start_date_val if start_date_val else None

        if not customer.name:
            messages.error(request, "Customer name is required.")
            return redirect("sales:customer_edit", pk=pk)

        customer.save()
        messages.success(request, f"Customer '{customer.name}' updated.")
        return redirect("sales:customer_detail", pk=customer.pk)

    return render(request, "sales/customer_form.html", {
        "customer": customer,
        "title": f"Edit Customer: {customer.name}",
    })


def customer_detail(request, pk):
    """
    Customer detailed credit, interest, and payment ledger statement
    """
    from .interest_service import calculate_customer_interest

    customer = get_object_or_404(Customer, pk=pk)

    sales = customer.sales.all()
    payments = customer.payments.all()
    interest_charges = customer.interest_charges.all()

    ledger_entries = []

    # 1. Opening balance
    if customer.opening_balance != 0:
        ledger_entries.append({
            "date": customer.opening_balance_date or customer.created_at.date(),
            "type": "Opening Balance",
            "reference": customer.opening_balance_reference or "Initial Udhar balance",
            "debit": customer.opening_balance if customer.opening_balance > 0 else Decimal("0.00"),
            "credit": abs(customer.opening_balance) if customer.opening_balance < 0 else Decimal("0.00"),
            "notes": (
                f"Historical balance from {customer.opening_balance_date.strftime('%d/%m/%Y')}"
                if customer.opening_balance_date
                else "Starting credit balance"
            ),
            "link": None,
        })

    # 2. Sales (Invoices with unpaid credit balance increase debt)
    for s in sales:
        if s.balance_due > 0 or s.payment_mode in ["CREDIT", "PARTIAL"]:
            ledger_entries.append({
                "date": s.sale_date,
                "type": "Sales Bill (Credit)",
                "reference": f"Invoice #{s.invoice_number}",
                "debit": s.balance_due,
                "credit": Decimal("0.00"),
                "notes": f"Total: ₹{s.total_amount} | Paid at bill: ₹{s.paid_amount}",
                "link": f"/sales/{s.id}/invoice/",
            })

    # 3. Approved & Posted Interest Charges (increase debt)
    for charge in interest_charges:
        ledger_entries.append({
            "date": charge.calculation_date,
            "type": "Interest Charged",
            "reference": charge.reference_number or f"INT-{charge.id}",
            "debit": charge.amount,
            "credit": Decimal("0.00"),
            "notes": charge.notes or f"Overdue {charge.days_overdue} days @ {charge.interest_rate}%/mo",
            "link": None,
        })

    # 4. Direct customer payments (decrease customer debt)
    for pay in payments:
        ledger_entries.append({
            "date": pay.payment_date,
            "type": "Payment Received",
            "reference": pay.reference_number or f"Receipt #{pay.id}",
            "debit": Decimal("0.00"),
            "credit": pay.amount,
            "notes": f"Mode: {pay.payment_mode} {(' - ' + pay.notes) if pay.notes else ''}",
            "link": None,
        })

    # Sort ledger chronologically
    ledger_entries.sort(key=lambda x: x["date"])

    running_balance = Decimal("0.00")
    for entry in ledger_entries:
        running_balance += entry["debit"] - entry["credit"]
        entry["running_balance"] = running_balance

    # Calculate unposted interest preview if enabled
    unposted_proposed_interest = Decimal("0.00")
    max_overdue_days = 0
    calc_preview = None

    if customer.interest_enabled:
        calc_preview = calculate_customer_interest(customer)
        unposted_proposed_interest = calc_preview["total_proposed_interest"]
        max_overdue_days = calc_preview["max_overdue_days"]

    return render(request, "sales/customer_detail.html", {
        "customer": customer,
        "ledger_entries": reversed(ledger_entries),
        "principal_balance": customer.principal_balance,
        "total_posted_interest": customer.total_posted_interest,
        "current_balance": customer.current_balance,
        "total_billed": customer.total_billed,
        "total_paid": customer.total_paid,
        "unposted_proposed_interest": unposted_proposed_interest,
        "max_overdue_days": max_overdue_days,
        "calc_preview": calc_preview,
        "last_interest_date": customer.last_interest_date,
        "today": date.today().isoformat(),
    })


def customer_calculate_interest(request, pk):
    """
    Review and approve interest before posting to ledger.
    Never posts automatically on GET/page refresh.
    """
    from .interest_service import calculate_customer_interest, post_approved_interest

    customer = get_object_or_404(Customer, pk=pk)

    if not customer.interest_enabled:
        messages.warning(request, f"Credit interest is currently disabled for {customer.name}. You can enable it in customer settings.")
        return redirect("sales:customer_edit", pk=pk)

    as_of_date_str = request.GET.get("as_of_date") or request.POST.get("as_of_date") or date.today().isoformat()
    try:
        as_of_date = date.fromisoformat(as_of_date_str)
    except ValueError:
        as_of_date = date.today()

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "approve_and_post":
            notes = request.POST.get("notes", "").strip()
            try:
                charges = post_approved_interest(customer, as_of_date=as_of_date, notes=notes)
                if charges:
                    total_posted = sum((c.amount for c in charges), Decimal("0.00"))
                    messages.success(
                        request,
                        f"Approved and posted ₹{total_posted:.2f} interest across {len(charges)} invoice(s) to {customer.name}'s ledger."
                    )
                else:
                    messages.info(request, "No overdue invoices required interest posting for this period (either within grace period or already charged).")
                return redirect("sales:customer_detail", pk=pk)
            except Exception as e:
                messages.error(request, f"Failed to post interest: {str(e)}")
                return redirect("sales:customer_calculate_interest", pk=pk)

    calc_result = calculate_customer_interest(customer, as_of_date=as_of_date)

    return render(request, "sales/customer_interest_calculate.html", {
        "customer": customer,
        "calc_result": calc_result,
        "as_of_date": as_of_date.isoformat(),
        "today": date.today().isoformat(),
    })


def customer_payment_create(request, pk):
    customer = get_object_or_404(Customer, pk=pk)

    if request.method == "POST":
        amount = Decimal(request.POST.get("amount", "0") or "0")
        payment_date = request.POST.get("payment_date") or date.today().isoformat()
        payment_mode = request.POST.get("payment_mode", "CASH")
        reference_number = request.POST.get("reference_number", "").strip()
        notes = request.POST.get("notes", "").strip()

        if amount <= 0:
            messages.error(request, "Payment amount must be greater than zero.")
            return redirect("sales:customer_detail", pk=pk)

        with transaction.atomic():
            CustomerPayment.objects.create(
                customer=customer,
                amount=amount,
                payment_date=payment_date,
                payment_mode=payment_mode,
                reference_number=reference_number,
                notes=notes,
            )

        messages.success(request, f"Received payment of ₹{amount} from {customer.name}.")
    return redirect("sales:customer_detail", pk=pk)
