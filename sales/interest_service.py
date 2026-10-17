from decimal import Decimal, ROUND_HALF_UP
from datetime import date, timedelta
from django.db import transaction
from django.db.models import Sum


def quantize_currency(amount: Decimal) -> Decimal:
    """Helper to round currency to 2 decimal places using standard ROUND_HALF_UP"""
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate_customer_interest(customer, as_of_date=None) -> dict:
    """
    Calculates simple interest on eligible unpaid principal invoices for a customer.
    Formula:
        Daily Rate = (Monthly Rate / 100) / 30
        Interest = Principal * (Monthly Rate / 100) * (Days Overdue / 30)

    Rules:
    - Only runs if customer.interest_enabled is True.
    - Applies grace period to each invoice (invoice_date + grace_period_days).
    - If interest has already been posted for an invoice, start date begins after the last calculation date.
    - Does NOT charge interest on previously charged interest (simple interest only on unpaid principal).
    - Does NOT charge interest on fully paid invoices (balance_due <= 0) or cash invoices.
    """
    if as_of_date is None:
        as_of_date = date.today()
    elif isinstance(as_of_date, str):
        as_of_date = date.fromisoformat(as_of_date)

    if not customer.interest_enabled:
        return {
            "eligible": False,
            "reason": "Interest is disabled for this customer.",
            "as_of_date": as_of_date,
            "items": [],
            "total_principal": Decimal("0.00"),
            "total_proposed_interest": Decimal("0.00"),
            "max_overdue_days": 0,
        }

    rate = customer.monthly_interest_rate or Decimal("1.50")
    grace_days = customer.grace_period_days if customer.grace_period_days is not None else 30

    items = []
    total_principal = Decimal("0.00")
    total_proposed_interest = Decimal("0.00")
    max_overdue_days = 0

    # Total direct payments made by customer (which reduce outstanding principal in FIFO order)
    direct_payments = customer.payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    unallocated_payment = direct_payments

    # 1. Evaluate historical Opening Balance if > 0
    if customer.opening_balance > Decimal("0.00"):
        # Direct payments first reduce opening balance (oldest debt)
        paid_towards_ob = min(customer.opening_balance, unallocated_payment)
        unpaid_ob_principal = customer.opening_balance - paid_towards_ob
        unallocated_payment -= paid_towards_ob

        total_principal += unpaid_ob_principal

        ob_date = customer.opening_balance_date or customer.created_at.date()
        due_date = ob_date + timedelta(days=grace_days)

        start_date = due_date
        if customer.opening_balance_interest_calculated_up_to:
            start_date = max(due_date, customer.opening_balance_interest_calculated_up_to)

        if customer.interest_start_date:
            start_date = max(start_date, customer.interest_start_date)

        if unpaid_ob_principal <= Decimal("0.00"):
            days_overdue = 0
            interest_amount = Decimal("0.00")
            status = "Cleared by payments"
            eligible_for_charge = False
        elif as_of_date <= start_date:
            days_overdue = 0
            interest_amount = Decimal("0.00")
            if as_of_date <= due_date:
                status = f"In Grace Period (Ends {due_date.strftime('%d/%m/%Y')})"
            else:
                status = f"Charged up to {customer.opening_balance_interest_calculated_up_to.strftime('%d/%m/%Y')}"
            eligible_for_charge = False
        else:
            days_overdue = (as_of_date - start_date).days
            max_overdue_days = max(max_overdue_days, days_overdue)
            raw_interest = unpaid_ob_principal * (rate / Decimal("100.00")) * (Decimal(days_overdue) / Decimal("30.00"))
            interest_amount = quantize_currency(raw_interest)
            status = f"Overdue by {days_overdue} days"
            eligible_for_charge = days_overdue > 0 and interest_amount > 0

        total_proposed_interest += interest_amount

        ref_text = "Opening Balance"
        if customer.opening_balance_reference:
            ref_text += f" ({customer.opening_balance_reference})"

        items.append({
            "type": "OPENING_BALANCE",
            "sale": None,
            "reference": ref_text,
            "invoice_date": ob_date,
            "due_date": due_date,
            "period_start_date": start_date,
            "period_end_date": as_of_date,
            "principal": unpaid_ob_principal,
            "rate": rate,
            "days_overdue": days_overdue,
            "interest_amount": interest_amount,
            "status": status,
            "eligible_for_charge": eligible_for_charge,
        })

    # 2. Evaluate unpaid credit/partial sales invoices
    unpaid_sales = customer.sales.filter(balance_due__gt=0).order_by("sale_date", "id")

    for sale in unpaid_sales:
        # Any remaining payments further reduce invoice principal in FIFO order
        paid_towards_sale = min(sale.balance_due, unallocated_payment)
        principal = sale.balance_due - paid_towards_sale
        unallocated_payment -= paid_towards_sale

        total_principal += principal

        due_date = sale.sale_date + timedelta(days=grace_days)

        # Determine start date for this interest cycle
        start_date = due_date
        if sale.interest_calculated_up_to:
            start_date = max(due_date, sale.interest_calculated_up_to)

        if customer.interest_start_date:
            start_date = max(start_date, customer.interest_start_date)

        if principal <= Decimal("0.00"):
            days_overdue = 0
            interest_amount = Decimal("0.00")
            status = "Cleared by payments"
            eligible_for_charge = False
        elif as_of_date <= start_date:
            # Still in grace period or already calculated up to or past as_of_date
            days_overdue = 0
            interest_amount = Decimal("0.00")
            if as_of_date <= due_date:
                status = f"In Grace Period (Ends {due_date.strftime('%d/%m/%Y')})"
            else:
                status = f"Charged up to {sale.interest_calculated_up_to.strftime('%d/%m/%Y')}"
            eligible_for_charge = False
        else:
            days_overdue = (as_of_date - start_date).days
            max_overdue_days = max(max_overdue_days, days_overdue)
            # Standard simple interest: Principal * (Rate / 100) * (days / 30)
            raw_interest = principal * (rate / Decimal("100.00")) * (Decimal(days_overdue) / Decimal("30.00"))
            interest_amount = quantize_currency(raw_interest)
            status = f"Overdue by {days_overdue} days"
            eligible_for_charge = days_overdue > 0 and interest_amount > 0

        total_proposed_interest += interest_amount

        items.append({
            "type": "INVOICE",
            "sale": sale,
            "reference": f"Invoice #{sale.invoice_number}",
            "invoice_date": sale.sale_date,
            "due_date": due_date,
            "period_start_date": start_date,
            "period_end_date": as_of_date,
            "principal": principal,
            "rate": rate,
            "days_overdue": days_overdue,
            "interest_amount": interest_amount,
            "status": status,
            "eligible_for_charge": eligible_for_charge,
        })

    return {
        "eligible": True,
        "as_of_date": as_of_date,
        "customer": customer,
        "rate": rate,
        "grace_days": grace_days,
        "items": items,
        "total_principal": total_principal,
        "total_proposed_interest": total_proposed_interest,
        "max_overdue_days": max_overdue_days,
    }


def post_approved_interest(customer, as_of_date, notes="") -> list:
    """
    Approves and posts interest entries into the ledger.
    Atomically creates InterestCharge records and updates interest_calculated_up_to
    on sales and opening_balance_interest_calculated_up_to on customer.
    Guarantees no duplicate charges for the same period.
    """
    from .models import InterestCharge

    if as_of_date is None:
        as_of_date = date.today()
    elif isinstance(as_of_date, str):
        as_of_date = date.fromisoformat(as_of_date)

    calc_result = calculate_customer_interest(customer, as_of_date=as_of_date)
    if not calc_result["eligible"]:
        raise ValueError(calc_result.get("reason", "Customer is not eligible for interest."))

    created_charges = []

    with transaction.atomic():
        # Lock customer and unpaid sales
        customer_obj = customer.__class__.objects.select_for_update().get(pk=customer.pk)

        for item in calc_result["items"]:
            if not item["eligible_for_charge"]:
                continue

            if item["type"] == "OPENING_BALANCE":
                # Re-verify that opening balance interest wasn't already posted up to as_of_date
                if (
                    customer_obj.opening_balance_interest_calculated_up_to
                    and customer_obj.opening_balance_interest_calculated_up_to >= as_of_date
                ):
                    continue

                charge_ref = f"INT-{as_of_date.strftime('%Y%m%d')}-OPBAL"
                charge_notes = (
                    f"Simple Interest on Opening Balance for {item['days_overdue']} days overdue "
                    f"({item['period_start_date'].strftime('%d/%m/%Y')} to {item['period_end_date'].strftime('%d/%m/%Y')}) "
                    f"@ {item['rate']}%/mo. {notes}".strip()
                )

                charge = InterestCharge.objects.create(
                    customer=customer_obj,
                    sale=None,
                    calculation_date=as_of_date,
                    period_start_date=item["period_start_date"],
                    period_end_date=item["period_end_date"],
                    principal_amount=item["principal"],
                    interest_rate=item["rate"],
                    days_overdue=item["days_overdue"],
                    amount=item["interest_amount"],
                    reference_number=charge_ref,
                    notes=charge_notes,
                )

                # Update customer opening_balance_interest_calculated_up_to to prevent duplicate charge
                customer_obj.opening_balance_interest_calculated_up_to = as_of_date
                customer_obj.save(update_fields=["opening_balance_interest_calculated_up_to"])
                created_charges.append(charge)

            elif item["type"] == "INVOICE":
                sale = item["sale"]
                # Lock sale row
                sale = sale.__class__.objects.select_for_update().get(pk=sale.pk)

                # Re-verify that interest wasn't already posted up to as_of_date
                if sale.interest_calculated_up_to and sale.interest_calculated_up_to >= as_of_date:
                    continue

                charge_ref = f"INT-{as_of_date.strftime('%Y%m%d')}-{sale.invoice_number}"
                charge_notes = (
                    f"Simple Interest for {item['days_overdue']} days overdue "
                    f"({item['period_start_date'].strftime('%d/%m/%Y')} to {item['period_end_date'].strftime('%d/%m/%Y')}) "
                    f"@ {item['rate']}%/mo. {notes}".strip()
                )

                charge = InterestCharge.objects.create(
                    customer=customer_obj,
                    sale=sale,
                    calculation_date=as_of_date,
                    period_start_date=item["period_start_date"],
                    period_end_date=item["period_end_date"],
                    principal_amount=item["principal"],
                    interest_rate=item["rate"],
                    days_overdue=item["days_overdue"],
                    amount=item["interest_amount"],
                    reference_number=charge_ref,
                    notes=charge_notes,
                )

                # Update sale interest_calculated_up_to to prevent duplicate charge
                sale.interest_calculated_up_to = as_of_date
                sale.save(update_fields=["interest_calculated_up_to"])
                created_charges.append(charge)

    return created_charges
