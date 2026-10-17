from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction
from django.db.models import Q, F, Sum
from .models import Product, StockAdjustment


def product_list(request):
    search_query = request.GET.get("q", "").strip()
    category_filter = request.GET.get("category", "").strip()
    low_stock_only = request.GET.get("low_stock", "") == "1"

    products = Product.objects.all()

    if search_query:
        products = products.filter(name__icontains=search_query)

    if category_filter:
        products = products.filter(category=category_filter)

    if low_stock_only:
        products = products.filter(stock_quantity__lte=F("low_stock_limit"))

    # Compute inventory statistics
    total_products = Product.objects.count()
    low_stock_count = Product.objects.filter(stock_quantity__lte=F("low_stock_limit")).count()
    total_valuation = sum((p.stock_quantity * p.purchase_price for p in Product.objects.all()), Decimal("0.00"))

    categories = [c[0] for c in Product.CATEGORY_CHOICES]

    context = {
        "products": products.order_by("name"),
        "search_query": search_query,
        "category_filter": category_filter,
        "low_stock_only": low_stock_only,
        "categories": categories,
        "total_products": total_products,
        "low_stock_count": low_stock_count,
        "total_valuation": total_valuation,
    }
    return render(request, "inventory/product_list.html", context)


def product_create(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        category = request.POST.get("category", "Fertilizer")
        unit = request.POST.get("unit", "bag").strip()
        purchase_price = Decimal(request.POST.get("purchase_price", "0") or "0")
        selling_price = Decimal(request.POST.get("selling_price", "0") or "0")
        stock_quantity = Decimal(request.POST.get("stock_quantity", "0") or "0")
        low_stock_limit = Decimal(request.POST.get("low_stock_limit", "5") or "5")

        if not name:
            messages.error(request, "Product name is required.")
            return redirect("inventory:product_create")

        Product.objects.create(
            name=name,
            category=category,
            unit=unit,
            purchase_price=purchase_price,
            selling_price=selling_price,
            stock_quantity=stock_quantity,
            low_stock_limit=low_stock_limit,
        )
        messages.success(request, f"Product '{name}' added successfully.")
        return redirect("inventory:product_list")

    categories = Product.CATEGORY_CHOICES
    return render(request, "inventory/product_form.html", {"categories": categories, "title": "Add New Product"})


def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)

    if request.method == "POST":
        product.name = request.POST.get("name", "").strip()
        product.category = request.POST.get("category", product.category)
        product.unit = request.POST.get("unit", product.unit).strip()
        product.purchase_price = Decimal(request.POST.get("purchase_price", "0") or "0")
        product.selling_price = Decimal(request.POST.get("selling_price", "0") or "0")
        product.low_stock_limit = Decimal(request.POST.get("low_stock_limit", "5") or "5")

        if not product.name:
            messages.error(request, "Product name cannot be empty.")
            return redirect("inventory:product_edit", pk=pk)

        product.save()
        messages.success(request, f"Product '{product.name}' updated successfully.")
        return redirect("inventory:product_list")

    categories = Product.CATEGORY_CHOICES
    return render(request, "inventory/product_form.html", {
        "product": product,
        "categories": categories,
        "title": f"Edit Product: {product.name}",
    })


def stock_adjustment(request):
    if request.method == "POST":
        product_id = request.POST.get("product_id")
        adjustment_type = request.POST.get("adjustment_type")
        quantity = Decimal(request.POST.get("quantity", "0") or "0")
        reason = request.POST.get("reason", "").strip()

        if not product_id or quantity <= 0:
            messages.error(request, "Please select a product and valid positive quantity.")
            return redirect("inventory:stock_adjustment")

        with transaction.atomic():
            product = get_object_or_404(Product.objects.select_for_update(), pk=product_id)

            if adjustment_type == "SUB":
                if product.stock_quantity < quantity:
                    messages.error(request, f"Cannot reduce {quantity} {product.unit}. Current stock is only {product.stock_quantity}.")
                    return redirect("inventory:stock_adjustment")
                product.stock_quantity -= quantity
            else:
                product.stock_quantity += quantity

            product.save()

            StockAdjustment.objects.create(
                product=product,
                adjustment_type=adjustment_type,
                quantity=quantity,
                reason=reason,
            )

        messages.success(request, f"Stock updated for {product.name}. New stock: {product.stock_quantity} {product.unit}.")
        return redirect("inventory:stock_adjustment")

    products = Product.objects.all().order_by("name")
    recent_adjustments = StockAdjustment.objects.select_related("product").order_by("-created_at")[:20]

    return render(request, "inventory/stock_adjustment.html", {
        "products": products,
        "recent_adjustments": recent_adjustments,
    })
