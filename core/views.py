from decimal import Decimal
from datetime import date, datetime, timedelta
import os
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Sum, F, Q, Count
from django.http import FileResponse, Http404
from django.conf import settings

from inventory.models import Product
from purchases.models import Supplier, Purchase, SupplierPayment
from sales.models import Customer, Sale, SaleItem, CustomerPayment
from expenses.models import Expense, ExpenseCategory
from .backup_service import create_backup, list_backups, restore_backup, get_backups_dir


def dashboard(request):
    today = date.today()
    first_day_month = today.replace(day=1)

    # 1. Today's figures
    today_sales = Sale.objects.filter(sale_date=today)
    today_sales_count = today_sales.count()
    today_revenue = today_sales.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    today_cash_collected = today_sales.aggregate(total=Sum("paid_amount"))["total"] or Decimal("0.00")

    # Additional customer payments collected today
    today_customer_payments = CustomerPayment.objects.filter(payment_date=today).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    today_total_cash_in = today_cash_collected + today_customer_payments

    # Today's Cash Out (Purchases paid to suppliers + Supplier payments + Shop expenses)
    today_purchases = Purchase.objects.filter(purchase_date=today)
    today_purchases_paid = today_purchases.aggregate(total=Sum("paid_amount"))["total"] or Decimal("0.00")
    today_supplier_payments = SupplierPayment.objects.filter(payment_date=today).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    today_expenses = Expense.objects.filter(expense_date=today).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    today_total_cash_out = today_purchases_paid + today_supplier_payments + today_expenses
    today_net_cash = today_total_cash_in - today_total_cash_out

    # 2. Month figures
    month_sales = Sale.objects.filter(sale_date__gte=first_day_month)
    month_revenue = month_sales.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")

    # Cost of goods sold (COGS) this month from sale items
    month_cogs = SaleItem.objects.filter(sale__sale_date__gte=first_day_month).aggregate(total=Sum("total_cost"))["total"] or Decimal("0.00")
    month_gross_profit = month_revenue - month_cogs

    # Expenses this month
    month_expenses = Expense.objects.filter(expense_date__gte=first_day_month).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    month_net_profit = month_gross_profit - month_expenses

    # 3. Balance sheet dues
    # Receivables from customers
    customer_dues = Decimal("0.00")
    for c in Customer.objects.all():
        bal = c.current_balance
        if bal > 0:
            customer_dues += bal

    # Payables to suppliers
    supplier_payables = Decimal("0.00")
    for s in Supplier.objects.all():
        bal = s.current_balance
        if bal > 0:
            supplier_payables += bal

    # 4. Inventory Alerts
    low_stock_products = Product.objects.filter(stock_quantity__lte=F("low_stock_limit")).order_by("stock_quantity")[:10]
    total_low_stock_count = Product.objects.filter(stock_quantity__lte=F("low_stock_limit")).count()
    total_inventory_valuation = sum((p.stock_quantity * p.purchase_price for p in Product.objects.all()), Decimal("0.00"))

    # 5. Recent Activity
    recent_sales = Sale.objects.select_related("customer").order_by("-id")[:5]
    recent_purchases = Purchase.objects.select_related("supplier").order_by("-id")[:5]

    context = {
        "today_revenue": today_revenue,
        "today_sales_count": today_sales_count,
        "today_total_cash_in": today_total_cash_in,
        "today_purchases_paid": today_purchases_paid,
        "today_supplier_payments": today_supplier_payments,
        "today_expenses": today_expenses,
        "today_total_cash_out": today_total_cash_out,
        "today_net_cash": today_net_cash,
        "month_revenue": month_revenue,
        "month_gross_profit": month_gross_profit,
        "month_expenses": month_expenses,
        "month_net_profit": month_net_profit,
        "customer_dues": customer_dues,
        "supplier_payables": supplier_payables,
        "low_stock_products": low_stock_products,
        "total_low_stock_count": total_low_stock_count,
        "total_inventory_valuation": total_inventory_valuation,
        "recent_sales": recent_sales,
        "recent_purchases": recent_purchases,
    }
    return render(request, "core/dashboard.html", context)


def daily_cash_book(request):
    """
    Daily Cash Book (Rojmel / Daybook):
    Shows all cash & bank inflows (sales cash, udhar recoveries)
    vs outflows (supplier purchases paid, supplier payments, shop expenses).
    Provides exact cash drawer tally for any selected date.
    """
    date_str = request.GET.get("date")
    if date_str:
        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            target_date = date.today()
    else:
        target_date = date.today()

    prev_date = target_date - timedelta(days=1)
    next_date = target_date + timedelta(days=1)

    # --- INFLOWS (JAMA / MONEY IN) ---
    # 1. Sales payments collected on target date
    sales_today = Sale.objects.filter(sale_date=target_date, paid_amount__gt=0).order_by("id")
    sales_cash_in = sales_today.aggregate(total=Sum("paid_amount"))["total"] or Decimal("0.00")

    # 2. Customer credit repayments collected on target date
    cust_payments_today = CustomerPayment.objects.filter(payment_date=target_date).select_related("customer").order_by("id")
    cust_payments_total = cust_payments_today.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    total_money_in = sales_cash_in + cust_payments_total

    # --- OUTFLOWS (NAAME / MONEY OUT) ---
    # 1. Inward Purchases paid to suppliers on target date
    purchases_today = Purchase.objects.filter(purchase_date=target_date, paid_amount__gt=0).select_related("supplier").order_by("id")
    purchases_cash_out = purchases_today.aggregate(total=Sum("paid_amount"))["total"] or Decimal("0.00")

    # 2. Direct payments made to suppliers on target date
    supplier_payments_today = SupplierPayment.objects.filter(payment_date=target_date).select_related("supplier").order_by("id")
    supplier_payments_total = supplier_payments_today.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    # 3. Shop operating expenses paid on target date
    expenses_today = Expense.objects.filter(expense_date=target_date).select_related("category").order_by("id")
    expenses_total = expenses_today.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    total_money_out = purchases_cash_out + supplier_payments_total + expenses_total

    net_daily_cash = total_money_in - total_money_out

    context = {
        "target_date": target_date,
        "target_date_str": target_date.isoformat(),
        "prev_date": prev_date.isoformat(),
        "next_date": next_date.isoformat(),
        "today": date.today().isoformat(),
        # Inflows
        "sales_today": sales_today,
        "sales_cash_in": sales_cash_in,
        "cust_payments_today": cust_payments_today,
        "cust_payments_total": cust_payments_total,
        "total_money_in": total_money_in,
        # Outflows
        "purchases_today": purchases_today,
        "purchases_cash_out": purchases_cash_out,
        "supplier_payments_today": supplier_payments_today,
        "supplier_payments_total": supplier_payments_total,
        "expenses_today": expenses_today,
        "expenses_total": expenses_total,
        "total_money_out": total_money_out,
        # Net
        "net_daily_cash": net_daily_cash,
    }
    return render(request, "core/daily_cash_book.html", context)


def profit_loss_report(request):
    preset = request.GET.get("preset", "this_month")
    today = date.today()

    if preset == "today":
        start_date = today
        end_date = today
    elif preset == "this_week":
        start_date = today - timedelta(days=today.weekday())
        end_date = today
    elif preset == "this_year":
        start_date = today.replace(month=1, day=1)
        end_date = today
    elif preset == "custom":
        start_str = request.GET.get("start_date")
        end_str = request.GET.get("end_date")
        start_date = datetime.strptime(start_str, "%Y-%m-%d").date() if start_str else today.replace(day=1)
        end_date = datetime.strptime(end_str, "%Y-%m-%d").date() if end_str else today
    else:  # this_month default
        start_date = today.replace(day=1)
        end_date = today

    # Sales in period
    period_sales = Sale.objects.filter(sale_date__gte=start_date, sale_date__lte=end_date)
    total_sales_revenue = period_sales.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    total_discounts = period_sales.aggregate(total=Sum("discount"))["total"] or Decimal("0.00")
    total_cash_received = period_sales.aggregate(total=Sum("paid_amount"))["total"] or Decimal("0.00")
    total_credit_added = period_sales.aggregate(total=Sum("balance_due"))["total"] or Decimal("0.00")

    # COGS in period based on exact recorded cost on sale items
    period_items = SaleItem.objects.filter(sale__sale_date__gte=start_date, sale__sale_date__lte=end_date)
    total_cogs = period_items.aggregate(total=Sum("total_cost"))["total"] or Decimal("0.00")

    gross_profit = total_sales_revenue - total_cogs
    gross_margin_pct = (gross_profit / total_sales_revenue * 100) if total_sales_revenue > 0 else 0

    # Operating Expenses in period
    period_expenses = Expense.objects.filter(expense_date__gte=start_date, expense_date__lte=end_date)
    total_operating_expenses = period_expenses.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    # Expense breakdown by category
    expense_breakdown = []
    for cat in ExpenseCategory.objects.all():
        cat_amount = period_expenses.filter(category=cat).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        if cat_amount > 0:
            expense_breakdown.append({
                "category": cat.name,
                "amount": cat_amount,
                "pct": (cat_amount / total_operating_expenses * 100) if total_operating_expenses > 0 else 0,
            })

    net_profit = gross_profit - total_operating_expenses
    net_margin_pct = (net_profit / total_sales_revenue * 100) if total_sales_revenue > 0 else 0

    context = {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "preset": preset,
        "total_sales_revenue": total_sales_revenue,
        "total_discounts": total_discounts,
        "total_cash_received": total_cash_received,
        "total_credit_added": total_credit_added,
        "total_cogs": total_cogs,
        "gross_profit": gross_profit,
        "gross_margin_pct": round(gross_margin_pct, 1),
        "total_operating_expenses": total_operating_expenses,
        "expense_breakdown": expense_breakdown,
        "net_profit": net_profit,
        "net_margin_pct": round(net_margin_pct, 1),
    }
    return render(request, "core/profit_loss.html", context)


def sales_report(request):
    today = date.today()
    start_str = request.GET.get("start_date")
    end_str = request.GET.get("end_date")
    start_date = datetime.strptime(start_str, "%Y-%m-%d").date() if start_str else today.replace(day=1)
    end_date = datetime.strptime(end_str, "%Y-%m-%d").date() if end_str else today

    mode_filter = request.GET.get("mode", "")

    sales = Sale.objects.filter(sale_date__gte=start_date, sale_date__lte=end_date)
    if mode_filter:
        sales = sales.filter(payment_mode=mode_filter)

    total_revenue = sales.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    total_paid = sales.aggregate(total=Sum("paid_amount"))["total"] or Decimal("0.00")
    total_balance = sales.aggregate(total=Sum("balance_due"))["total"] or Decimal("0.00")

    # Product-wise summary in period
    product_summary = (
        SaleItem.objects.filter(sale__sale_date__gte=start_date, sale__sale_date__lte=end_date)
        .values("product__name", "product__category", "product__unit")
        .annotate(
            total_qty=Sum("quantity"),
            total_sales_val=Sum("total_price"),
            total_cost_val=Sum("total_cost"),
        )
        .order_by("-total_sales_val")
    )

    return render(request, "core/sales_report.html", {
        "sales": sales.order_by("-sale_date", "-id"),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "mode_filter": mode_filter,
        "total_revenue": total_revenue,
        "total_paid": total_paid,
        "total_balance": total_balance,
        "product_summary": product_summary,
    })


def stock_report(request):
    category_filter = request.GET.get("category", "")
    products = Product.objects.all().order_by("category", "name")

    if category_filter:
        products = products.filter(category=category_filter)

    categories = [c[0] for c in Product.CATEGORY_CHOICES]

    total_stock_value = Decimal("0.00")
    total_retail_value = Decimal("0.00")
    products_data = []

    for p in products:
        cost_val = p.stock_quantity * p.purchase_price
        retail_val = p.stock_quantity * p.selling_price
        total_stock_value += cost_val
        total_retail_value += retail_val

        products_data.append({
            "product": p,
            "cost_val": cost_val,
            "retail_val": retail_val,
            "potential_margin": retail_val - cost_val,
        })

    return render(request, "core/stock_report.html", {
        "products_data": products_data,
        "categories": categories,
        "category_filter": category_filter,
        "total_stock_value": total_stock_value,
        "total_retail_value": total_retail_value,
        "potential_profit": total_retail_value - total_stock_value,
    })


def backup_center(request):
    """
    Local Database Backup & Restore Center
    """
    if request.method == "POST":
        action = request.POST.get("action")

        if action == "create_backup":
            try:
                res = create_backup(prefix="manual_backup")
                messages.success(request, f"Backup created successfully! File: {res['filename']} ({res['size_kb']} KB).")
            except Exception as e:
                messages.error(request, f"Failed to create backup: {str(e)}")
            return redirect("backup_center")

        elif action == "restore_backup":
            filename = request.POST.get("filename", "").strip()
            confirm_text = request.POST.get("confirm_text", "").strip()

            if confirm_text != "RESTORE":
                messages.error(request, "Restoration cancelled. You must type 'RESTORE' exactly to confirm database restoration.")
                return redirect("backup_center")

            try:
                res = restore_backup(filename)
                messages.success(
                    request,
                    f"Database restored from '{res['restored_file']}'. A safety copy of your previous data was saved as '{res['safety_backup']}'."
                )
            except Exception as e:
                messages.error(request, f"Restore failed: {str(e)}")
            return redirect("backup_center")

    backups = list_backups()
    return render(request, "core/backup_center.html", {
        "backups": backups,
        "db_file": str(settings.DATABASES["default"]["NAME"]),
    })


def download_backup(request, filename):
    safe_filename = os.path.basename(filename)
    backups_dir = get_backups_dir()
    filepath = backups_dir / safe_filename

    if not filepath.exists() or not filepath.is_file():
        raise Http404("Backup file not found.")

    response = FileResponse(open(filepath, "rb"), as_attachment=True, filename=safe_filename)
    return response
