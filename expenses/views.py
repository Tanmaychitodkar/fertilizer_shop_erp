from decimal import Decimal
from datetime import date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Sum, Q
from .models import ExpenseCategory, Expense


DEFAULT_CATEGORIES = [
    "Shop Rent",
    "Freight & Transport",
    "Labor & Hamali (Loading/Unloading)",
    "Electricity & Utilities",
    "Shop Maintenance & Repairs",
    "Tea, Snacks & Office Refreshment",
    "Packaging & Stationery",
    "Miscellaneous / Other",
]


def ensure_default_categories():
    for cat_name in DEFAULT_CATEGORIES:
        ExpenseCategory.objects.get_or_create(name=cat_name)


def expense_list(request):
    ensure_default_categories()

    category_id = request.GET.get("category", "").strip()
    search_query = request.GET.get("q", "").strip()

    expenses = Expense.objects.select_related("category").all()

    if category_id:
        expenses = expenses.filter(category_id=category_id)

    if search_query:
        expenses = expenses.filter(
            Q(title__icontains=search_query) | Q(reference_number__icontains=search_query)
        )

    total_expense_sum = expenses.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    categories = ExpenseCategory.objects.all().order_by("name")

    return render(request, "expenses/expense_list.html", {
        "expenses": expenses,
        "categories": categories,
        "selected_category": category_id,
        "search_query": search_query,
        "total_expense_sum": total_expense_sum,
        "today": date.today().isoformat(),
    })


def expense_create(request):
    ensure_default_categories()

    if request.method == "POST":
        category_id = request.POST.get("category_id")
        title = request.POST.get("title", "").strip()
        amount = Decimal(request.POST.get("amount", "0") or "0")
        expense_date = request.POST.get("expense_date") or date.today().isoformat()
        payment_mode = request.POST.get("payment_mode", "CASH")
        reference_number = request.POST.get("reference_number", "").strip()
        notes = request.POST.get("notes", "").strip()

        if not category_id or not title or amount <= 0:
            messages.error(request, "Category, Title, and valid positive Amount are required.")
            return redirect("expenses:expense_create")

        category = get_object_or_404(ExpenseCategory, pk=category_id)

        Expense.objects.create(
            category=category,
            title=title,
            amount=amount,
            expense_date=expense_date,
            payment_mode=payment_mode,
            reference_number=reference_number,
            notes=notes,
        )
        messages.success(request, f"Expense '{title}' of ₹{amount} recorded successfully.")
        return redirect("expenses:expense_list")

    categories = ExpenseCategory.objects.all().order_by("name")
    return render(request, "expenses/expense_form.html", {
        "categories": categories,
        "today": date.today().isoformat(),
    })


def category_create(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()
        if name:
            ExpenseCategory.objects.get_or_create(name=name, defaults={"description": description})
            messages.success(request, f"Category '{name}' created.")
    return redirect("expenses:expense_list")
