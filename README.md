# BM Shop Manager

A secure, responsive shop-management web application for grocery and general stores. It includes a server-side Flask application, persistent SQLite database, authenticated admin/staff accounts, and atomic stock and transaction updates.

## Features

- First-run administrator setup; no default username, password, or committed secret.
- Hashed passwords, CSRF protection, secure session settings, admin/staff roles, account management, and an audit log.
- Product catalogue, opening stock, stock-in/out, alerts, expiry watch, and searchable inventory.
- Multi-item POS, discounts, Cash/JazzCash/Easypaisa/Credit, printable receipts, and daily history.
- Supplier purchases, multi-product invoices, supplier balances and payment history.
- Customer accounts, credit sales and customer payment tracking.
- Expenses, daily/weekly/monthly/yearly summaries, product sales, inventory and credit reports, CSV, Excel and PDF export.
- Admin-only financial corrections which reconcile stock and remain in the audit history.
- Admin database backup download and validated SQLite restore.
- Green responsive interface with English/Urdu toggle; Pakistani Rupees.

## Run locally

Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
flask --app run.py run --host 127.0.0.1 --port 5000
```

Open <http://127.0.0.1:5000>. On first launch, create the administrator in the setup screen using a unique username and a strong password of at least 12 characters. There are no built-in credentials. Sign in, then optionally load sample products:

```bash
flask --app run.py seed-demo
```

Demo products are only added when their demo product codes do not already exist. For a blank catalogue, skip this command.

By default, the database and generated application secret are stored in `instance/` (`bm_shop.sqlite3` and `.secret_key`). Keep this directory on persistent storage, restrict filesystem access, and include it in your backup plan. Do not commit it. An explicit `SECRET_KEY` and `DATABASE_URL` can be provided with environment variables; see `.env.example`.

## Tests

```bash
python -m unittest discover -s tests -v
```

The workflow tests cover product setup, purchases and supplier payments, sales and inventory deductions, expenses, reports, correction/audit behavior, and staff authorization.
The deployment backup command is `flask --app run.py backup-db`; it creates a verified SQLite snapshot and keeps the newest seven by default. Set `BACKUP_DIR` to a private persistent directory to keep the snapshots separate from the application files.

## Production deployment

Run behind a TLS-enabled reverse proxy (for example, Caddy or Nginx) and expose only HTTPS to users. Use a process manager and a production WSGI server rather than Flask's development server:

```bash
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export COOKIE_SECURE=1
export DATABASE_URL="sqlite:////srv/bm-shop-manager/data/bm_shop.sqlite3"
gunicorn --workers 2 --bind 127.0.0.1:8000 run:app
```

Create the database directory first and make it writable only by the application account. Configure the reverse proxy to terminate TLS and forward requests to the local Gunicorn port. In the proxy, enable secure HTTP headers and set request-size/time limits appropriate for database backup uploads. Use a long random secret stored in a secrets manager or protected environment configuration; do not generate a new secret on each restart. `COOKIE_SECURE=1` requires HTTPS.

For access from multiple devices, deploy the app on a server reachable over your private network or a protected domain, and use HTTPS. The default SQLite database is suited to a small single-shop deployment; ensure exactly one persistent database is shared by the app process, and do not place it on an unreliable network filesystem. For larger concurrent deployments, use PostgreSQL by setting `DATABASE_URL` to a PostgreSQL SQLAlchemy URL; SQLite-only backup/restore is enabled in the admin UI.

### PythonAnywhere free-tier deployment (existing repository)

The free tier's exact quotas and task availability can change; confirm them before relying on it for business-critical operation. This deployment keeps the app, SQLite database, and seven daily snapshots on the account's persistent home filesystem. It does **not** make an off-site backup.

1. Create a PythonAnywhere account and a manual Flask web app using Python 3.10 or later. This uses the existing `IsmaewlLyxen/bm-shop-manager` repository; do not make it public. Authorize the host to read the private repository with a read-only GitHub deploy key—never paste a personal access token into a shell command or this repository.
2. In a PythonAnywhere Bash console, clone that repository into `/home/<username>/bm-shop-manager`, create a virtual environment with an available supported Python (for example `mkvirtualenv --python=/usr/bin/python3.10 bm-shop-manager`), and install dependencies:

   ```sh
   cd /home/<username>/bm-shop-manager
   workon bm-shop-manager
   pip install -r requirements.txt
   ```

   Keep the account's default persistent home storage; do not place the database under `/tmp`.
3. Select that virtual environment in the web app settings. In the web app's WSGI file, set the project path and environment before importing the existing WSGI app:

   ```python
   import os
   import sys

   project_home = "/home/<username>/bm-shop-manager"
   if project_home not in sys.path:
       sys.path.insert(0, project_home)

   os.environ["COOKIE_SECURE"] = "1"
   os.environ["DATABASE_URL"] = (
       "sqlite:////home/<username>/bm-shop-manager/instance/bm_shop.sqlite3"
   )

   from run import app as application
   ```

   The app creates its instance directory and a mode-restricted persistent session secret on first startup.
4. Configure one daily scheduled task with the same database path and a private backup directory, for example:

   ```sh
   cd /home/<username>/bm-shop-manager && DATABASE_URL=sqlite:////home/<username>/bm-shop-manager/instance/bm_shop.sqlite3 BACKUP_DIR=/home/<username>/bm-shop-backups /home/<username>/.virtualenvs/bm-shop-manager/bin/flask --app run.py backup-db
   ```

   Replace `<username>` and the virtual-environment path with the actual account values. The command uses SQLite's online backup API, verifies the snapshot, protects backup file permissions, and retains the latest seven copies. Check the task's logs after its first run and test restoring a copy before using live shop records.
5. Visit the site's HTTPS URL, immediately create the administrator in first-run setup, then verify sign-in, product/stock/sale flows and the next scheduled backup. Use the same HTTPS URL from other devices.

The deployment publishes application code and an empty database only. Do not copy a local `instance/` folder, credentials, or shop records to the host unless separately approved. The free tier has usage/storage limits and no production SLA; if daily scheduled tasks or capacity are not available, automatic backups or reliable operation will require a paid plan or another host. To obtain off-site backup protection, first approve a separate storage provider and its access credentials.

## Backup, restore and financial corrections

Administrators can download a consistent SQLite backup or restore a valid BM Shop Manager database from the dashboard. Restore replaces the current database, so save a current backup first. Keep off-server copies as well. A restore file must contain the application tables and pass SQLite's integrity check.

Admins can correct saved sales/purchases and void sales from Reports. Corrections are transactional, append audit entries, and reconcile inventory; voided sales remain recorded. Product quantity edits are also logged as stock adjustments. Avoid editing the database directly.

## Database design

The SQLite schema is created by the Flask application on first start and lives in `instance/bm_shop.sqlite3`.

- `user`: unique login, password hash, role and active status.
- `product`: catalogue, prices, unit, supplier, expiry, stock quantity and minimum alert level.
- `purchase` → `purchase_line`: supplier invoice header and itemized stock receipts; `supplier_payment` tracks later payments against an invoice.
- `sale` → `sale_line`: receipt totals/payment/customer and item prices/costs at sale time.
- `stock_movement`: append-only movement journal for receipts, sales, write-offs and corrections.
- `customer` → `customer_payment`: customer accounts and received credit payments; outstanding credit is derived from unpaid sales less payments.
- `expense`: categorized dated operating expenses.
- `audit_log`: actor, time, entity, action and before/after details for important changes.

Financial operations and their stock updates run in the same database transaction. SQLite uses foreign keys, write-ahead logging, and database checks against invalid negative stock and payment totals.

## Project layout

```text
shopmanager/
  __init__.py          Flask factory, session/security and database setup
  models.py            Users, products, transactions, stock, customers and audit schema
  routes.py            Authenticated application workflows and reports
  static/              Responsive styling and POS/language interactions
  templates/           Server-rendered pages and forms
tests/                 Workflow and authorization tests
run.py                 WSGI entry point and demo-data command
```
