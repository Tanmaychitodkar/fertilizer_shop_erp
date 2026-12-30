# 🌱 Fertilizer Shop ERP (Local-First with Vercel Production)

A management system designed specifically for fertilizer, seed, and pesticide retail shops. Built with **Django 6.1**, it uses the existing **SQLite** database for local Windows development and **Neon PostgreSQL** for Vercel deployments.

---

## 🚀 Quick Start on Windows

### Option 1: One-Click Launch (Recommended)

Simply double-click the **`run_shop_erp.bat`** file located in the project folder.

It will automatically verify the system, apply any pending updates, open your web browser to **`http://127.0.0.1:8000/`**, and start the server.

### Option 2: Command Line (PowerShell / Command Prompt)

Open PowerShell or Command Prompt in the project folder and run:

```powershell
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Open your browser and navigate to:

**http://127.0.0.1:8000/**

---

## ☁️ Vercel Production Deployment

Vercel detects Django from `manage.py`, uses the configured WSGI application, and automatically collects static files when `STATIC_ROOT` is configured. Static files are served from the Vercel CDN; no extra Vercel config file or static-files dependency is required.

Enable Vercel system environment variables and configure these values in the Vercel Production environment:

- `SECRET_KEY`: generate a new secret value and keep it only in the environment.
- `DATABASE_URL`: the Neon PostgreSQL connection URL.
- `DEBUG`: set to `False`.
- `ALLOWED_HOSTS`: optionally list additional custom domains as comma-separated hostnames. Vercel deployment and production hostnames are added automatically.
- `CSRF_TRUSTED_ORIGINS`: optionally list additional custom origins as comma-separated `https://` origins. Vercel deployment and production origins are added automatically.

Local development continues to use `db.sqlite3`; its records are not copied to Neon. The current email backend writes to the console and does not deliver production email. Database migrations must be managed separately; Vercel's Django build does not run them automatically.

---

## 🔐 User Access & Admin

- **Admin Access:** Create a superuser account during initial setup.
- **Django Admin URL:** `http://127.0.0.1:8000/admin/`

### Create an Administrator Account

```powershell
.venv\Scripts\python.exe manage.py createsuperuser
```

### Reset an Existing Administrator Password

```powershell
.venv\Scripts\python.exe manage.py changepassword YOUR_USERNAME
```

---

## 📦 Key Modules & Daily Workflows

### 1. ⚡ POS Fast Billing & Printable Invoices (`/sales/pos/`)

- Fast checkout designed for shop counters.
- Search products, select customers (or walk-in cash customers), adjust quantities and discounts.
- **Stock Guard:** Prevents billing quantities exceeding currently available inventory.
- **Payment Modes:**
  - `Cash`: Full payment recorded on the spot.
  - `UPI / Bank`: Digital payments (QR, PhonePe, GPay, Bank Transfer).
  - `Credit (Udhar)`: Automatically transferred to the customer's ledger statement.
  - `Partial`: Split between immediate payment and outstanding balance.
- **Printable Invoices:** One-click thermal (80mm) or standard A4/A5 tax invoice printing with shop details and terms.

### 2. 👥 Customers & Credit (Udhar) Ledgers (`/sales/customers/`)

- Track customer balances, credit limits, phone numbers, and addresses.
- **Running Ledger:** Full statement of debits (credit bills), credits (payments received), interest charges, and running balance.
- **Credit Interest Management:**
  - Configure monthly simple interest rate (default: `1.5%` per month / `18%` per annum) and grace period (default: `30 days`) per customer.
  - Disabled by default for existing and new customers until explicitly enabled.
  - Simple interest computed only on unpaid principal (never compounds or charges interest on previous interest).
  - One-click **Calculate Interest** review screen showing overdue days and proposed interest before posting.
  - Generates traceable interest debit entries (`INT-YYYYMMDD-...`) and updates customer balances safely.
- Record payments with receipt numbers, payment modes, and notes.

### 3. 📥 Inward Purchases & Stock (`/purchases/new/`)

- Inward stock from fertilizer manufacturers and distributors.
- Dynamic multi-product rows with actual purchase costs and quantities.
- **Historical Cost Preservation:** Records exact unit cost on each purchase item; sales preserve this cost at the time of sale for accurate historical profit calculations.
- Automatic stock addition upon saving.
- Duplicate invoice number prevention per supplier.

### 4. 🏭 Suppliers & Payables Ledgers (`/purchases/suppliers/`)

- Track balances owed to suppliers.
- Detailed statements showing inward bills, payments made (cheques, RTGS, cash), and outstanding payable balances.

### 5. 🌾 Product Catalogue & Stock Adjustments (`/inventory/`)

- Categorized by `Fertilizer`, `Seeds`, `Pesticide`, and `Other`.
- Reorder thresholds and low-stock visual alerts.
- **Stock Adjustments (`/inventory/stock-adjustment/`):** Easily record physical audit discrepancies, damaged bags, or expired products with audit logs.

### 6. 💸 Shop Operating Expenses (`/expenses/`)

- Categorized expenses (Rent, Hamali / Labor, Transport / Freight, Electricity, Tea / Refreshments, Stationery).
- Keeps operating overheads separate from purchase costs.

### 7. 📈 Profit & Loss Report (`/reports/profit-loss/`)

- Real Trading & Profit Statement:
  - **Gross Profit** = Sales Revenue − Cost of Goods Sold (COGS based on actual purchase costs at sale time).
  - **Net Profit** = Gross Profit − Total Operating Expenses.
- Date presets: *Today*, *This Week*, *This Month*, *This Year*, or *Custom Date Range*.

### 8. 📋 Inventory Valuation (`/reports/stock/`)

- Total capital tied up in stock, calculated against purchase cost and expected retail realization.

---

## 💾 Database Backup, Restore & Safety Guide

All business records are stored locally in the **`db.sqlite3`** database file.

### One-Click Backup from the Web UI

1. Go to **System → Backup & Restore** (`/system/backup/`).
2. Click **+ Create Backup Now**.
3. A timestamped copy (e.g., `manual_backup_YYYYMMDD_HHMMSS.sqlite3`) is created in the `backups/` folder.
4. Click **Download File** to copy the snapshot to an external USB flash drive or another secure location.

### Safe Web Restore

1. In Backup & Restore, locate the desired backup file.
2. Click **Restore**.
3. Enter `RESTORE` to confirm.
4. **Safety Guarantee:** The system automatically takes a pre-restore safety snapshot of the current database before replacing it.

### Manual / Disaster Recovery from Files

If Windows crashes or you need to recover an earlier database manually:

1. Close the running ERP terminal window.
2. Go to the `backups/` folder.
3. Locate the desired backup file.
4. Copy the file into the project root folder.
5. Rename it to `db.sqlite3`, replacing the damaged database if necessary.
6. Double-click `run_shop_erp.bat` to restart the application.

---

## 🧪 Automated Test Suite

To verify system integrity, run:

```powershell
.venv\Scripts\python.exe manage.py test
```

The automated test suite includes 19 tests covering:

- Stock increment on inward purchase.
- Stock decrement on customer sale.
- Negative stock prevention.
- Duplicate supplier bill prevention.
- Historical unit cost and profit preservation.
- Customer credit and payment ledger balances.
- Customer credit simple interest calculation (grace periods and monthly rates).
- Interest-disabled protection and zero charging for paid invoices.
- Partial payment principal reduction for interest calculation.
- Duplicate interest prevention for repeated calculation attempts.
- Supplier payable ledger balances.
- Net profit calculations with expenses.
- Database backup and safe restore operations.

---

## 🔒 Security & Privacy

- Local development uses SQLite on Windows; Vercel production uses Neon PostgreSQL.
- Never commit `.env` files, database files, backups, credentials, or private business information to a public repository.
- Create your own administrator account during initial setup.
- Keep database backups in a secure location.
- Do not expose the Django development server directly to the public internet.
- Review uploaded media and log files before sharing the repository.
- Use appropriate production security settings before any deployment.

---

## 🛠️ Technology Stack

- **Backend:** Python, Django
- **Database:** SQLite locally; Neon PostgreSQL on Vercel
- **Frontend:** HTML, CSS, JavaScript, Bootstrap
- **Platform:** Windows
- **Server:** Django Development Server (Localhost)
- **Testing:** Django Automated Test Framework

---

## 📌 Project Purpose

The Fertilizer Shop ERP aims to simplify daily retail shop operations by bringing billing, inventory, customer credit management, supplier accounts, expenses, and financial reporting into one centralized local application.

It is designed to reduce manual record-keeping, improve transaction tracking, and provide better visibility into shop operations. Local records remain in SQLite; production records use Neon PostgreSQL.

---

## 👨‍💻 Developed By

**Tanmay Chitodkar**

B.Tech Computer Engineering  
SVKM's Institute of Technology, Dhule

- **GitHub:** [@Tanmaychitodkar](https://github.com/Tanmaychitodkar)


*Built with Python and Django.*
