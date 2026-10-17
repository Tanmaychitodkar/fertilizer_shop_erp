# 🌱 Fertilizer Shop ERP (Local-Only System for Windows)

A complete, local-first management system designed specifically for fertilizer, seed, and pesticide retail shops. Built on **Django 6.1** and **SQLite**, designed to run completely offline on Windows without requiring internet access, cloud hosting, or paid API subscriptions.

---

## 🚀 Quick Start on Windows

### Option 1: One-Click Launch (Recommended)
Simply double-click the **`run_shop_erp.bat`** file located in the project folder.  
It will automatically verify the system, apply any pending updates, open your web browser to **`http://127.0.0.1:8000/`**, and start the server.

### Option 2: Command Line (PowerShell / Command Prompt)
Open PowerShell or Command Prompt in the project folder and run:
```powershell
# 1. Start the server
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```
Open your browser and navigate to: **`http://127.0.0.1:8000/`**

---

## 🔐 User Access & Admin
- **Existing User**: `Tanmay` (Superuser)
- **Django Admin URL**: `http://127.0.0.1:8000/admin/`
- **Reset or Create Password** (if needed):
  ```powershell
  .venv\Scripts\python.exe manage.py changepassword Tanmay
  # Or create a new user:
  .venv\Scripts\python.exe manage.py createsuperuser
  ```

---

## 📦 Key Modules & Daily Workflows

### 1. ⚡ POS Fast Billing & Printable Invoices (`/sales/pos/`)
- Fast checkout designed for shop counters.
- Search products, select customer (or walk-in cash customer), adjust quantities and discounts.
- **Stock Guard**: Prevents billing quantities exceeding currently available inventory.
- **Payment Modes**:
  - `Cash`: Full payment recorded on the spot.
  - `UPI / Bank`: Digital payments (QR, PhonePe, GPay, Bank Transfer).
  - `Credit (Udhar)`: Transferred automatically to customer's ledger statement.
  - `Partial`: Split between immediate cash and balance due.
- **Printable Invoices**: One-click thermal (80mm) or standard A4/A5 tax invoice printing with shop details and terms.

### 2. 👥 Customers & Credit (Udhar) Ledgers (`/sales/customers/`)
- Track customer balances, credit limits, phone numbers, and addresses.
- **Running Ledger**: Full statement of debits (credit bills), credits (payments received), interest charges, and running balance.
- **Credit Interest Management**:
  - Configure monthly simple interest rate (default: `1.5%` per month / `18%` per annum) and grace period (default: `30 days`) per customer.
  - Disabled by default for existing and new customers until explicitly enabled.
  - Simple interest computed only on unpaid principal (never compounds or charges interest on previous interest).
  - One-click **"Calculate Interest"** review screen showing overdue days and proposed interest before posting.
  - Generates traceable interest debit entries (`INT-YYYYMMDD-...`) and updates customer balance safely.
- Record payments with receipt numbers, modes, and notes.

### 3. 📥 Inward Purchases & Stock (`/purchases/new/`)
- Inward stock from fertilizer manufacturers and distributors.
- Dynamic multi-product rows with actual purchase cost and quantities.
- **Historical Cost Preservation**: Records exact unit cost on each purchase item; sales preserve this cost at the time of sale for exact historical profit calculations.
- Automatic stock addition upon saving.
- Duplicate invoice number prevention per supplier.

### 4. 🏭 Suppliers & Payables Ledgers (`/purchases/suppliers/`)
- Track balances owed to suppliers.
- Detailed statement showing inward bills, payments made (cheques, RTGS, cash), and outstanding payable balances.

### 5. 🌾 Product Catalogue & Stock Adjustments (`/inventory/`)
- Categorized by `Fertilizer`, `Seeds`, `Pesticide`, and `Other`.
- Reorder threshold / Low stock visual alerts.
- **Stock Adjustments (`/inventory/stock-adjustment/`)**: Easily record physical audit discrepancies, torn bags, or expired chemicals with audit logs.

### 6. 💸 Shop Operating Expenses (`/expenses/`)
- Categorized expenses (Rent, Hamali / Labor, Transport / Freight, Electricity, Tea / Refreshments, Stationery).
- Keeps overhead separated from purchase costs.

### 7. 📈 Profit & Loss Report (`/reports/profit-loss/`)
- Real Trading & Profit Statement:
  - **Gross Profit** = Sales Revenue − Cost of Goods Sold (COGS based on actual purchase costs at sale time).
  - **Net Profit** = Gross Profit − Total Operating Expenses.
- Presets: *Today*, *This Week*, *This Month*, *This Year*, or *Custom Date Range*.

### 8. 📋 Inventory Valuation (`/reports/stock/`)
- Total capital tied up in stock calculated against purchase cost vs. expected retail realization.

---

## 💾 Database Backup, Restore & Safety Guide

All business records are stored locally in the **`db.sqlite3`** database file.

### One-Click Backup from the Web UI:
1. Go to **System → Backup & Restore** (`/system/backup/`).
2. Click **"+ Create Backup Now"**.
3. A timestamped copy (e.g., `manual_backup_YYYYMMDD_HHMMSS.sqlite3`) is created in the `backups/` folder.
4. Click **"⬇️ Download File"** to copy the snapshot to an external USB flash drive or another drive.

### Safe Web Restore:
1. In **Backup & Restore**, locate the backup file.
2. Click **"🔄 Restore"**.
3. Enter `RESTORE` to confirm.
4. **Safety Guarantee**: The system automatically takes a pre-restore safety snapshot (e.g., `pre_restore_safety_...sqlite3`) of your current database before replacing it.

### Manual / Disaster Recovery from Files:
If Windows crashes or you need to recover an earlier database manually:
1. Close the running ERP terminal window.
2. Go to the `backups/` folder.
3. Locate the desired backup file (for example, `pre_migration_backup_20261016_120541.sqlite3` or any recent `manual_backup_...sqlite3`).
4. Copy the file into the project root folder.
5. Rename it to `db.sqlite3` (overwriting the damaged one).
6. Double-click `run_shop_erp.bat`. All data is restored.

---

## 🧪 Automated Test Suite
To verify system integrity, run:
```powershell
.venv\Scripts\python.exe manage.py test
```
All 19 tests check:
- Stock increment on inward purchase.
- Stock decrement on customer sale.
- Negative stock prevention.
- Duplicate supplier bill prevention.
- Historical unit cost and profit preservation.
- Customer credit and payment ledger balances.
- Customer credit simple interest calculation (grace periods, monthly rates).
- Interest disabled protection & zero charging for paid invoices.
- Partial payment principal reduction for interest calculation.
- Duplicate interest prevention for repeated calculation attempts.
- Supplier payable ledger balances.
- Net profit calculations with expenses.
- Database backup and safe restore operations.
