# Deployment — Sridevi Enterprises on HostyCare

This document covers deploying and redeploying Sridevi Enterprises on HostyCare shared
hosting (cPanel + Passenger). For local development setup, see [README.md](README.md).

---

## 1. First-Time Setup

### 1.1 Create the Python App (cPanel)

1. In cPanel, open **Setup Python App**.
2. Click **Create Application**.
3. Set:
   - **Python version** — match the version used in your local `venv`.
   - **Application root** — the directory this repo will live in (e.g. `srideviEnterprises`).
   - **Application URL** — the domain/subdomain for the site.
   - **Application startup file** — `passenger_wsgi.py` (cPanel usually fills this in).
   - **Application Entry point** — `application` (matches `passenger_wsgi.py`'s
     `from app import app as application`).
4. Create the app. cPanel generates a dedicated virtualenv and shows you its activation
   command (e.g. `source /home/USER/virtualenv/srideviEnterprises/3.x/bin/activate`) —
   note it down, you'll need it below.

### 1.2 Get the Code onto the Server

Using cPanel's **Git Version Control** feature, or over SSH:

```bash
ssh USER@your-hostycare-server
cd ~/srideviEnterprises   # the application root from step 1.1
git clone <repository-url> .
```

For redeploys later, this becomes a `git pull` (see §3).

### 1.3 Install Dependencies

Activate the virtualenv cPanel created (the exact command is shown on the app's page in
cPanel — it's specific to your app and Python version), then install:

```bash
source /home/USER/virtualenv/srideviEnterprises/3.x/bin/activate
cd ~/SE/srideviEnterprises
pip install -r requirements.txt
playwright install chromium
```

`playwright install chromium` downloads and installs the actual headless
Chromium binary Playwright launches (services/pdf_service.py) - `pip install`
alone only installs the Python package, not the browser. Re-run it after any
`pip install -r requirements.txt` that changes the pinned `playwright` version.

**Fonts:** no system font installation is needed. The invoice embeds its own
font from `static/fonts/` (Liberation Sans, SIL OFL - licence file alongside).
Make sure `static/fonts/LiberationSans-Regular.ttf` and
`LiberationSans-Bold.ttf` are uploaded; if they are missing, invoice text falls
back to whatever the server has, which on HostyCare prints as empty boxes.

### 1.4 Create the Database

1. In cPanel, use **MySQL® Databases** to create a new database and a database user, and
   grant that user all privileges on the database.
2. Open **phpMyAdmin**, select the new database, and import **every** file in
   `database/schema/` **in numeric order**, from `001_create_catalog.sql` through
   `028_gem_stock_reservations.sql`, using phpMyAdmin's Import tab, or run them
   via the phpMyAdmin SQL tab one at a time in order.

   Import the whole directory — do not stop at any particular file. Order is not
   optional: `003` adds a foreign key to `Users`, `009` adds one to `Employees` and
   alters the table `008` creates, `011` alters the table `001` creates, and `012`
   indexes columns that `001`, `006`, and `007` create; `018` alters the table `013`
   creates and `019` reads it; `024` adds foreign keys to `Users` and `Catalog`; `025` adds them to `Vendors`, `Users` and `Catalog`; `026` alters the tables `024` creates; `027` alters `GemOrders` and adds foreign keys to `Users`; `028` adds foreign keys to `GemOrders`, `Catalog` and `Users`. The directory currently contains these 28 files
   (`database/rollback/` is **not** part of an install — never import it):

   | File | Creates / changes |
   |---|---|
   | `001_create_catalog.sql` | `Catalog` — products (historically shared with the standalone Receipt Generator project; that project has since been merged into this application - see AI_CONTEXT.md "Invoice Generator Module (Merge)") |
   | `002_create_users.sql` | `Users` — authentication |
   | `003_create_employees.sql` | `Employees` (FK → `Users`) |
   | `004_create_customers.sql` | `Customers` — reserved; no write path yet |
   | `005_create_enquiries.sql` | `Enquiries` — customer enquiries |
   | `006_create_productdetails.sql` | `ProductDetails` — specifications |
   | `007_create_productimages.sql` | `ProductImages` — product gallery |
   | `008_create_stockhistory.sql` | `StockHistory` — inventory audit trail |
   | `009_alter_stockhistory_add_transaction_columns.sql` | Adds transaction columns, 3 indexes, FK → `Employees` |
   | `010_create_departmentimages.sql` | `DepartmentImages` — Department Image Management |
   | `011_alter_catalog_add_soft_delete.sql` | Adds `Catalog.IsActive` / `DeletedAt` / `DeletedBy` |
   | `012_add_performance_indexes.sql` | Adds indexes on `Catalog.Department` / `category` / `brand` and `ProductImages` / `ProductDetails.ProductID` |
   | `013_create_invoices.sql` | `Invoices` — Invoice Generator module (FK → `Employees`) |
   | `014_create_invoiceitems.sql` | `InvoiceItems` — invoice line items (FK → `Invoices`, `Catalog`) |
   | `015_alter_users_add_session_epoch.sql` | Adds `Users.SessionEpoch` (Password Management — session invalidation) |
   | `016_create_passwordresettokens.sql` | `PasswordResetTokens` — hashed, single-use reset tokens (FK → `Users`) |
   | `017_create_auththrottle.sql` | `AuthThrottle` — login/recovery rate limiting |
   | `018_alter_invoices_add_invoicenumber.sql` | Adds `Invoices.InvoiceNumber` (UNIQUE, customer-visible number; backfilled = `InvoiceID`) |
   | `019_create_invoicenumbersequence.sql` | `InvoiceNumberSequence` — one-row invoice number sequence, seeded from `MAX(InvoiceNumber) + 1` |
   | `020_create_invoicenumberaudit.sql` | `InvoiceNumberAudit` — Admin changes to the next invoice number (FK → `Users`) |
   | `021_create_vendors.sql` | `Vendors` — vendor list, with Admin-only bank details (FK → `Users`) |
   | `022_alter_vendors_add_bankname.sql` | Adds `Vendors.BankName` |
   | `023_create_gemaccess.sql` | `GemAccess` — which employees may use the GeM module, and its areas (FK → `Users`) |
   | `024_create_gemorders.sql` | `GemOrders`, `GemOrderConsignees`, `GemOrderItems`, `GemOrderActivity`, `GemOrderNotes` — GeM orders (FK → `Users`, `Catalog`) |
   | `025_create_vendorbills.sql` | `VendorBills`, `VendorBillItems` — purchase bills from vendors (FK → `Vendors`, `Users`, `Catalog`) |
   | `026_gem_contract_import.sql` | GeM contract import: buyer organisation / paying authority columns on `GemOrders`, unit / MRP / delivery dates on `GemOrderItems`, `GemProductLinks`, `GemOrderDocuments` |
   | `027_gem_buyers.sql` | GeM buyers register: `GemBuyers`, `GemBuyerEmails`, `GemOrders.BuyerID`; groups existing orders into buyers |
   | `028_gem_stock_reservations.sql` | `GemStockReservations` — stock held for open GeM orders (FK → `GemOrders`, `Catalog`, `Users`) |

   **Upgrading an existing site to the vendor list:** back up the database, import
   `021_create_vendors.sql` then `022_alter_vendors_add_bankname.sql` (skip `021` if
   already imported), run `pip install -r requirements.txt` (new dependency
   `openpyxl` — the application does not start without it), deploy the code, then
   restart. To undo: `database/rollback/021_vendors_rollback.sql` (deletes all vendors),
   or `022_vendors_bankname_rollback.sql` for the bank name alone.

   **Upgrading an existing site to GeM orders:** back up the database, import
   `023_create_gemaccess.sql` then `024_create_gemorders.sql`, deploy the code, then
   restart. No new dependency or `.env` key. Nobody but Admins sees the GeM module
   until an Admin ticks employees on **GeM access** (`/admin/gem-access`). To undo:
   `database/rollback/023_024_gem_rollback.sql` (deletes every GeM order and all GeM
   access).

   **Upgrading an existing site to vendor bills:** back up the database, import
   `025_create_vendorbills.sql` (needs `021`), deploy the code, then restart. No new
   dependency or `.env` key. Only Admins see **Vendor bills**, and an Admin needs an
   `Employees` row to save or cancel one (the stock history records it), the same as
   for Inventory transactions. `025` uses a stored generated column with a UNIQUE
   index (MariaDB 10.2+). To undo: `database/rollback/025_vendorbills_rollback.sql`
   (deletes every bill; the stock they added and its history stay).

   **Upgrading an existing site to GeM contract import:** back up the database, import
   `026_gem_contract_import.sql` (needs `024`), run `pip install -r requirements.txt`
   (new dependency `pdfplumber`, which also installs `pdfminer.six` and `pypdfium2`;
   the application does not start without it), deploy the code, then restart.
   Uploaded contracts are stored in `instance/gem_documents/` inside the application
   folder: it is created on first upload, must be writable by the app, is **not**
   web-served, and is **not** in git — include it in backups, because it holds the
   contract PDFs kept with orders. To undo: `database/rollback/026_gem_contract_import_rollback.sql`.

   **Upgrading an existing site to the GeM buyers register:** back up the database,
   import `027_gem_buyers.sql` (needs `026`), deploy the code, then restart. The
   migration groups every existing GeM order into buyers (by buyer email, else
   GSTIN, else buyer name and organisation); check **GeM buyers** afterwards and
   ask an Admin to merge any office that appears twice. To undo:
   `database/rollback/027_gem_buyers_rollback.sql` (deletes the register; the buyer
   details stored on each order stay).

   **Upgrading an existing site to stock for GeM orders:** back up the database,
   import `028_gem_stock_reservations.sql` (needs `027`), deploy the code, then
   restart. No new dependency or `.env` key. Nothing is reserved until staff with
   Purchase access press Reserve on an order; stock quantities are not changed by
   the migration or by reserving. To undo:
   `database/rollback/028_gem_stock_reservations_rollback.sql` (deletes every
   reservation; stock is untouched).

   `018`–`020` use MariaDB syntax (`ADD COLUMN IF NOT EXISTS`, enforced `CHECK`):
   confirm `SELECT VERSION();` reports MariaDB 10.2 or later. Without them, invoices
   cannot be created or listed.

   **Skipping `010`, `011`, `013`, or `014` produces a database the application
   cannot run against** — without `010` the homepage and Departments module fail,
   without `011` every product query fails on the missing `IsActive` column, and
   without `013`/`014` the Invoice Generator module (`/employee/invoices`) fails
   outright since `Invoices`/`InvoiceItems` won't exist. `012` is purely additive
   (indexes only, no new column) — skipping it does not break anything, but it
   means every product listing/filter query runs unindexed, so it should still
   always be applied. Verify with step 3 below before moving on.

   **Invoice numbering:** the standalone Receipt Generator was used for
   testing only — it never issued or stored real Sridevi Enterprises customer
   invoices, so there is no old production invoice sequence to migrate. On a
   fresh import `Invoices` is empty and `InvoiceNumberSequence.NextNumber` is 1.
   The printed number is `Invoices.InvoiceNumber`; `InvoiceID` is internal only.
   To start real invoices at a different number, use the Admin-only **Invoice
   Numbers** page (`/admin/invoice-numbering`) — **never** edit
   `AUTO_INCREMENT` or the sequence row by hand. **Do not** start at `5090` or
   any other number seen on a development/reference invoice — that was a test
   value, not a production sequence to continue from.

3. **Verify the import** before continuing. In phpMyAdmin's SQL tab:

   ```sql
   SHOW TABLES;                  -- expect 29: AuthThrottle, Catalog, Customers,
                                 -- DepartmentImages, Employees, Enquiries, GemAccess,
                                 -- GemBuyerEmails, GemBuyers, GemOrderActivity,
                                 -- GemOrderConsignees, GemOrderDocuments,
                                 -- GemOrderItems, GemOrderNotes, GemOrders, GemProductLinks,
                                 -- GemStockReservations,
                                 -- InvoiceItems, InvoiceNumberAudit, InvoiceNumberSequence,
                                 -- Invoices, PasswordResetTokens, ProductDetails,
                                 -- ProductImages, StockHistory, Users, VendorBillItems,
                                 -- VendorBills, Vendors
   SHOW COLUMNS FROM Users;      -- must include SessionEpoch (015)
   SHOW COLUMNS FROM Invoices;   -- must include InvoiceNumber (018)
   SELECT * FROM InvoiceNumberSequence; -- exactly one row; NextNumber 1 on a fresh import (019)
   SHOW COLUMNS FROM Catalog;    -- must include IsActive, DeletedAt, DeletedBy (011)
   SHOW INDEX FROM Catalog;      -- must include idx_catalog_department/category/brand (012)
   SELECT COUNT(*) FROM Invoices; -- expect 0 on a fresh production import (013/014)
   ```

   If any check comes up short, re-run the missing file(s) rather than continuing —
   the application will not start correctly against a partial schema (missing tables
   or columns), or will run unindexed (missing `012`'s indexes).

### 1.5 Configure Environment Variables

Copy `.env.example` to `.env` inside the application root (via SSH or cPanel's File
Manager) and fill in real values:

```bash
cp .env.example .env
```

```env
DB_HOST=localhost
DB_PORT=3306
DB_NAME=<your cPanel database name>
DB_USER=<your cPanel database user>
DB_PASSWORD=<your cPanel database password>
SECRET_KEY=<a long random value — see the comment in .env.example>
FLASK_DEBUG=False
SESSION_COOKIE_SECURE=True
LOG_LEVEL=INFO
```

`.env` is gitignored — it must be created directly on the server and is never committed.

> **`SESSION_COOKIE_SECURE` must be `True` in production.** `.env.example` ships it as
> `False` because local development runs over plain HTTP, where a secure cookie is
> refused by the browser and login would not work. It is the one value in that template
> that is deliberately *less* safe than the application's own default — if you copied
> `.env.example` to the server, change it. Leaving it out entirely is also correct, since
> `True` is the default. The app logs a `WARNING` on every startup while it is `False`,
> so check the error log (§4.1) after your first deploy.

#### Public business details

**This is where the showroom's real contact information is configured.** These five
values are the single source of truth for every public surface that displays contact
details — the sitewide footer, the Contact page, and the standalone Maintenance Mode
(503) screen. They are not hardcoded in any template.

```env
BUSINESS_ADDRESS=<full showroom address, one line>
BUSINESS_PHONE=<phone, written for display — e.g. +91 98765 43210>
BUSINESS_EMAIL=<public enquiry email>
BUSINESS_WEBSITE=<public website, e.g. www.example.com>
BUSINESS_HOURS=<opening hours, free text>
```

- `.env.example` ships **development placeholders** for these (`123 Business Road`,
  `info@sridevienterprises.example`, …) so a fresh local checkout renders a complete
  page. **Every one of them must be replaced with real values on the server** — the
  same rule as `SECRET_KEY` and the maintenance key.
- The dialable `tel:` link and the absolute website URL are derived automatically from
  the display values (`config.py`), so each detail is configured exactly once.
- **A blank value is safe, not an error.** Any detail left unset is omitted from every
  page — no placeholder text, no empty row. If none are set, the footer's Contact
  column and the 503 page's contact block do not render at all, and the Contact page
  shows a short "use the enquiry form" note instead of an empty card. This is
  deliberate: an unconfigured deployment shows nothing rather than plausible-looking
  fake contact details.
- Changing any of these requires a Passenger restart (§2), since `.env` is read at
  process start — unlike `config/maintenance.json`, which is read fresh per request.

#### WhatsApp number

The floating WhatsApp button and the "Enquire on WhatsApp" button on product pages
both use one number, set only here:

```env
WHATSAPP_BUSINESS_NUMBER=+91 XXXXX XXXXX
WHATSAPP_DEFAULT_MESSAGE=<optional prefilled greeting; blank uses the built-in one>
```

- Write the number in **international format with the leading `+` and country code**.
  Spaces, dashes and brackets are fine. A number without the `+` is rejected.
- **Blank or invalid is safe.** No WhatsApp button and no `wa.me` link is rendered
  anywhere. An invalid value also logs a `WHATSAPP_BUSINESS_NUMBER is set but is not a
  valid international number` warning at startup (§4.1).
- **To replace the number** (e.g. a personal number with a dedicated business number),
  edit this one line and restart Passenger (§2). No code change or redeploy is needed.
  To turn the feature off, blank the line and restart.
- After a restart, the startup log line ends with `whatsapp=enabled` or
  `whatsapp=disabled`. The number itself is never written to the log.
- The number is **not in the page HTML**. Both buttons link to this site's own
  `/whatsapp` and `/products/<id>/whatsapp` routes, which redirect to `wa.me` only when
  clicked (with `X-Robots-Tag: noindex, nofollow`). Anyone who clicks still sees the
  number — in the redirect and in WhatsApp itself — so this keeps it away from page-source
  readers and scrapers, not from a customer who starts a chat.

### 1.6 Configure Maintenance Mode

Copy the template and set a real bypass key (never leave the example's
`development-change-me` value in production):

```bash
cp config/maintenance.example.json config/maintenance.json
```

```json
{
    "enabled": false,
    "maintenance_key": "<a long random value, same idea as SECRET_KEY above>"
}
```

`config/maintenance.json` is gitignored, same as `.env` — see §5 for how this is used
during a deploy.

### 1.7 Enable HTTPS

1. In cPanel, under **SSL/TLS Status** or **AutoSSL**, issue a certificate for the domain
   if one isn't already active.
2. Under **Domains**, enable **Force HTTPS Redirect** for the site.

### 1.8 Start the App

In **Setup Python App**, click **Restart** on the application (equivalent to running
`touch tmp/restart.txt` in the app root, which Passenger watches for). Visit the site URL
and confirm it loads.

---

## 2. Restart Procedure

Passenger only picks up code/config changes after a restart. After **any** deploy:

```bash
touch ~/srideviEnterprises/tmp/restart.txt
```

or use the **Restart** button on the app's page in cPanel's **Setup Python App**.

---

## 3. Redeploying After Changes

Sprint 7 exposed a real deployment gap: new templates land on disk as soon as `git pull`
runs, but Passenger keeps the old Flask process (and its old routes) alive until it is
explicitly restarted. In that window, customers could be served a half-deployed site —
new templates against old routes, or a page referencing a column a pending migration
hasn't added yet. **Maintenance Mode (see §5) exists specifically to close this window.**
Use it for any deploy that changes templates, routes, or the database schema — not just
migrations.

### 3.1 Official Deployment Workflow

```
Enable Maintenance
        |
        v
Backup Database
        |
        v
     git pull
        |
        v
Run SQL Migration (if required)
        |
        v
Restart Passenger
        |
        v
Employee Smoke Test
        |
        v
Customer Smoke Test (using maintenance bypass)
        |
        v
     Bug Found?
      /      \
   Yes        No
    |          |
   Fix    Disable Maintenance
    |          |
  Retest   Website Live
    |
    +---> (back to Employee/Customer Smoke Test)
```

### 3.2 Commands

```bash
# 1. Enable Maintenance (on the server)
ssh USER@your-hostycare-server
cd ~/srideviEnterprises
nano config/maintenance.json     # set "enabled": true
touch tmp/restart.txt            # not strictly required (maintenance.json is read
                                  # fresh on every request), but keep this step so the
                                  # workflow always restarts before touching the DB —
                                  # see the Sprint 8 lesson in §8.

# 2. Backup Database
# In cPanel: phpMyAdmin -> Export (or mysqldump over SSH), before touching any schema.

# 3. git pull
git pull
source /home/USER/virtualenv/srideviEnterprises/3.x/bin/activate
pip install -r requirements.txt  # only if requirements.txt changed
playwright install chromium      # only if requirements.txt's playwright version changed

# 4. Run SQL Migration (only if this deploy adds one — see §6)
# Via phpMyAdmin's Import/SQL tab, one new database/schema/0NN_*.sql file, in order.

# 5. Restart Passenger
touch tmp/restart.txt

# 6. Employee Smoke Test - log in and click through the Employee Portal (see §4)

# 7. Customer Smoke Test - open the site with the bypass key appended once:
#      https://your-domain/?maintenance_key=<the real key from config/maintenance.json>
#    then click through the Customer Website (see §4) - the bypass session persists
#    across every subsequent page, so you only need to append the key one time.

# 8a. Bug found -> fix, git pull again, re-run step 6/7 until clean.
# 8b. No bug -> Disable Maintenance:
nano config/maintenance.json     # set "enabled": false
touch tmp/restart.txt
```

Never skip the Employee Smoke Test even for a customer-facing change — the Employee
Portal is never gated by Maintenance Mode (see §5), so it is reachable, and breakable,
throughout the entire deploy window.

### 3.3 Upgrade: Invoice Number Configuration (migrations 018–020)

For an **existing** server that already has `001`–`017`. SSH is not available on
HostyCare, so every step uses cPanel screens. Allow ~10 minutes.

**Why the order differs from §3.1:** new code needs the new column/tables, and old
code cannot insert an invoice once `InvoiceNumber` is NOT NULL. Running the SQL
**before** the new code is loaded is the safer side: until the restart, the old code
still shows every invoice correctly and only *creating* an invoice fails cleanly
(INV-99, nothing written). The reverse order could let a freshly spawned Passenger
worker load new code against the old schema and break the Invoice History page.
Maintenance Mode does **not** gate the Employee Portal, so pause invoicing manually.

1. **Tell staff to stop generating invoices** until you confirm step 8.
2. **Enable Maintenance** (cPanel File Manager → `config/maintenance.json` →
   `"enabled": true`).
3. **Back up** the database: phpMyAdmin → select the database → **Export** → Quick → SQL.
   Keep the file until the upgrade is verified.
4. **Pre-check** in phpMyAdmin → **SQL** tab:
   ```sql
   SELECT VERSION();                               -- MariaDB 10.2+
   SELECT COUNT(*), MAX(InvoiceID) FROM Invoices;  -- note both values
   SHOW TABLES LIKE 'InvoiceNumber%';              -- expect none
   ```
5. **Apply the migrations** — phpMyAdmin → SQL tab, paste and **Go** for each file's
   full contents, one at a time, in order: `018_alter_invoices_add_invoicenumber.sql`,
   `019_create_invoicenumbersequence.sql`, `020_create_invoicenumberaudit.sql`. (Copy
   them from the repository on GitHub, or upload with File Manager and use **Import**.)
   Each is safe to re-run if one is interrupted.
6. **Verify the data** (SQL tab):
   ```sql
   SELECT COUNT(*) FROM Invoices WHERE InvoiceNumber <> InvoiceID;  -- must be 0
   SELECT COUNT(*), MAX(InvoiceNumber) FROM Invoices;  -- same values as step 4
   SELECT NextNumber FROM InvoiceNumberSequence;        -- MAX(InvoiceNumber) + 1 (1 if empty)
   SHOW INDEX FROM Invoices WHERE Key_name = 'uq_invoices_invoicenumber';  -- 1 row
   ```
7. **Deploy the code** — cPanel **Git Version Control** → Manage → **Pull or Deploy** →
   *Update from Remote* (then *Deploy HEAD Commit* if the repository uses a
   `.cpanel.yml` deploy). No new dependency, so no `pip install`. Then cPanel **Setup
   Python App** → the application → **Restart**.
8. **Verify the application**: `GET /health` shows the expected version; log in as
   Admin → **Invoice Numbers** shows the same highest issued number as step 4 and the
   next number from step 6; Invoice History shows the old invoices with their old
   numbers; generate one real or test-buyer invoice and confirm it gets the next number
   (or, if the business wants a new starting number such as 1001, set it on the
   **Invoice Numbers** page **first** — it can only go up, never back down).
   Log in as an Employee and confirm `/admin/invoice-numbering` returns 403.
9. **Disable Maintenance**, restart in Setup Python App, tell staff invoicing is back.

**Rollback** (only if step 8 fails and cannot be fixed forward): first check
`SELECT COUNT(*) FROM Invoices WHERE InvoiceNumber <> InvoiceID;` — **only if it is 0**,
run `database/rollback/018_020_invoice_numbering_rollback.sql` in the SQL tab, redeploy
the previous commit via Git Version Control, and restart. If it is not 0 (an Admin
changed the number and invoices were issued), do **not** roll back the schema: the old
code would print the wrong numbers. Restore the step-3 backup instead (this discards any
invoices created since), or fix forward.

---

## 4. Smoke-Test Checklist

Run this after every deploy or restart.

### Customer Website

- [*] Homepage (`/`) loads with departments, featured products, and brands.
- [*] Products listing (`/products`) loads; search, filters, and pagination work.
- [*] A product details page (`/products/<id>`) loads with its images and specifications.
- [*] Departments page (`/categories`) loads.
- [ ] Search returns results from the navbar search bar.
- [*] Contact form (`/contact`) submits successfully.
- [*] Customer product enquiry form submits successfully.
- [*] Visiting the site over plain `http://` redirects to `https://`.
- [*] The browser shows a valid HTTPS padlock (no certificate warnings).
- [ ] Footer and Contact page show the **real** business address, phone, email,
      website, and hours — not `.env.example`'s placeholders (`123 Business Road`,
      `info@sridevienterprises.example`). See §1.5 "Public business details".
- [ ] If `WHATSAPP_BUSINESS_NUMBER` is set: the floating WhatsApp button appears on
      customer pages and opens a chat with the **correct** number; a product page's
      "Enquire on WhatsApp" message contains the product name and its page URL only.
      It must **not** appear on `/employee/...` pages. See §1.5 "WhatsApp number".

### Employee Portal

- [*] Employee login (`/employee/login`) succeeds and reaches the dashboard.
- [ ] Dashboard stats (Products / Enquiries / Customers / Inventory) load without error.
- [*] Products list, search, and filters load.
- [*] Add Product (employee) succeeds, including an image upload.
- [*] Edit Product (employee) succeeds.
- [ ] Newly uploaded images render on the product's details page.
- [ ] Product Details page loads for both an active and (if any) an inactive product.
- [ ] Inventory Summary and Inventory Transactions pages load.
- [ ] Departments module loads.
- [ ] Customers and Enquiries lists load.

### Maintenance Mode (Sprint 8 / Sprint 8 Review)

- [ ] With `config/maintenance.json` `"enabled": false` — the site behaves exactly as
      the two checklists above describe; the maintenance banner never appears; the
      Employee Dashboard's Maintenance Mode notice never appears.
- [ ] With `"enabled": true` — any customer-facing URL returns HTTP 503 with the
      **standalone** maintenance page (no navbar links, no search bar, no footer —
      see §5.2), and the Employee Portal still passes every item in the Employee
      Portal checklist above unaffected.
- [ ] The 503 response carries `Cache-Control: no-store`, `Pragma: no-cache`,
      `Expires: 0` (check via browser dev tools' Network tab, or
      `fetch('/').then(r => r.headers.get('Cache-Control'))` in the console).
- [ ] `https://your-domain/?maintenance_key=<correct key>` bypasses maintenance, shows
      the (now bold, high-contrast) "Maintenance Mode" banner, and the bypass persists
      across further customer pages without needing to repeat the query parameter.
- [ ] An incorrect `?maintenance_key=` value stays on the maintenance page.
- [ ] The Employee Dashboard shows the "Maintenance Mode Enabled" notice card while
      maintenance is on, and it disappears once disabled.
- [ ] The 503 page shows the real business phone and email (from `.env`, §1.5), or no
      contact block at all if they are unset — never a placeholder number.
- [ ] `GET /health` returns `{"status": "ok", "maintenance": <true|false>, "version":
      "<Config.APP_VERSION>"}` — and `maintenance` correctly matches the current
      `config/maintenance.json` state — regardless of which customer/employee page you
      last visited.

If anything fails, check cPanel's Python app error log (linked from the **Setup Python
App** page) before making changes — see §4.1 for what the application writes there.

### 4.1 Application Logs

As of v1.0 the application logs to **stderr**, which Passenger captures into the Python
app error log linked from cPanel's **Setup Python App** page. There is no separate log
file to create, rotate, or make writable.

Each line looks like:

```
2026-08-08 07:47:03,409 ERROR    [services.enquiry_service:26592] Enquiry submission FAILED to save - product_id=1 (customer details not logged)
```

`timestamp · level · [module:process-id] · message`. The process id matters on shared
hosting, where Passenger runs several workers concurrently.

Verbosity is set by `LOG_LEVEL` in `.env` (default `INFO`; see §1.5). What each level
means here:

| Level | What appears |
|---|---|
| `INFO` | Worker startup (with version), enquiries saved, stock transactions recorded or refused, products deactivated/restored, images deleted |
| `WARNING` | Maintenance Mode enabled, `config/maintenance.json` missing, image files that could not be deleted, refused image deletions |
| `ERROR` | Every failed write — product save/update, department save, deactivate/restore — and every failed customer enquiry, each with a full traceback |

**What to grep for when something is reported broken:**

```bash
grep "FAILED" ~/logs/*.log        # every failed write operation
grep "Enquiry submission FAILED" ~/logs/*.log   # lost customer enquiries
grep "Maintenance Mode" ~/logs/*.log            # who took the site offline, and when
```

Read-only page views deliberately log nothing, so the log stays readable — anything
present in it is a write, a failure, or a state change.

**Customer personal data is never logged.** A failed enquiry records the product id and
the underlying database error, but not the customer's name, phone, email, or message.
The enquiry is genuinely lost in that case; the log tells you it happened and why, not
who it was. If lost-lead recovery ever becomes a requirement, that needs a durable
store, not the log file.

---

## 5. Maintenance Mode

Maintenance Mode takes the **Customer Website only** offline (HTTP 503, a dedicated
standalone maintenance screen) while a deploy or migration is in progress, without
touching the database and without blocking the Employee Portal. See `AI_CONTEXT.md` →
"Sprint 8 — Maintenance Mode & Deployment Hardening" and "Sprint 8 Review — Maintenance
Page Redesign, Banner, Cache Headers, Health Endpoint, Dashboard Notice" for the full
implementation detail; this section is the operational how-to.

### 5.1 Enabling / Disabling

Edit `config/maintenance.json` directly on the server (it is gitignored — your own
`git pull` can never overwrite or conflict with the live server's setting):

```json
{
    "enabled": true,
    "maintenance_key": "a-long-random-value-here"
}
```

Set `"enabled"` to `true` or `false` and restart Passenger (`touch tmp/restart.txt`).
**No code change, no database change, no redeploy is required to toggle this.**

If `config/maintenance.json` does not yet exist on the server (e.g. first-ever setup),
copy the template:

```bash
cp config/maintenance.example.json config/maintenance.json
```

then edit `maintenance_key` to a real secret — never leave the example's
`development-change-me` value in a production `config/maintenance.json`.

### 5.2 What Customers See

The 503 page (`templates/errors/503.html`, extending the bare `layout/minimal.html`
instead of the normal site layout) is a dedicated, standalone screen: logo, "Sridevi
Enterprises," a maintenance icon, "Scheduled Maintenance," a friendly message, and
optional contact text — **no navbar links, no search bar, no footer links**. This is
deliberate: the original version reused the full site chrome, which meant a customer
could click "Products" or use the search bar and land right back on the same page,
reading as "this one link is broken" rather than "the whole site is down." The
standalone screen makes that unambiguous at a glance. The response also always carries
`Cache-Control: no-store`, `Pragma: no-cache`, `Expires: 0`, so a browser or proxy can
never keep showing a cached maintenance page once you've disabled maintenance and
restarted.

### 5.3 Bypassing Maintenance to Test

Visit the site once with the key appended to any URL:

```
https://your-domain/?maintenance_key=<the real key>
```

This verifies the key and stores `maintenance_verified` in your browser session — every
further page on the customer site works normally for you, with a bold, high-contrast
"Maintenance Mode" banner across the top (title line + "Public visitors are currently
receiving HTTP 503." + "You are viewing the site using the maintenance bypass.")
reminding you the public still sees the maintenance page. This lasts until you close
the browser, or an employee account you're also logged into calls `/employee/logout`
(which clears the whole session, including this).

### 5.4 What Stays Up During Maintenance

- The Employee Portal (`/employee/...`) — login, dashboard, Products, Inventory,
  Inventory Transactions, Departments, Customers, Enquiries, Product Details all
  continue to work normally; none of it depends on Employee login to bypass the
  customer-facing gate, because it was never gated in the first place. The Employee
  Dashboard additionally shows a "Maintenance Mode Enabled" notice card the whole time,
  as a reminder to disable it after the deploy finishes.
- `GET /health` — always returns `{"status": "ok", "maintenance": <bool>, "version":
  "<Config.APP_VERSION>"}`, for use as a post-restart liveness check independent of
  Maintenance Mode (see §5.5).
- Static assets (`/static/...`).

Everything else under the Customer Website returns HTTP 503 with the standalone
maintenance page until disabled or bypassed.

### 5.5 Health Endpoint

`GET /health` never requires a database round-trip (reaching the route already proves
the WSGI process is up) and returns:

```json
{
    "status": "ok",
    "maintenance": false,
    "version": "<Config.APP_VERSION>"
}
```

- `maintenance` — the live `config/maintenance.json` state, so one request after a
  restart confirms both "the process is up" and "Maintenance Mode is in the state I
  expect it to be in" (e.g. still `true` right after step 5 of §3.2, or `false` again
  after step 8b).
- `version` — `Config.APP_VERSION` (`config.py`), a plain hand-maintained string bumped
  per sprint/release. Confirms the restarted process is actually serving the code you
  just deployed, not a stale worker Passenger hasn't fully cycled yet.

---

## 6. Database Migration Workflow

1. **Enable Maintenance** (§5.1) and restart Passenger before touching the database —
   this is what prevents a customer from hitting a page mid-migration that expects a
   column/table the migration hasn't added yet.
2. **Backup the database** (cPanel phpMyAdmin Export, or `mysqldump`) before running
   any new schema file. (Migrations `018`–`020` have their own ordered procedure —
   SQL before code — in §3.3.)
3. **Apply the new file(s)** from `database/schema/` **in numeric order**, via
   phpMyAdmin's Import or SQL tab — the same process already used for the original
   schema (§1.4). Never hand-edit a table directly without also adding/updating the
   corresponding `database/schema/0NN_*.sql` file — see the Sprint 5.1 schema-drift
   lesson in §8; the canonical schema is always what's in version control.

   **When you add a new `0NN_*.sql` file, update §1.4's table and its stated file
   range in the same change.** That list is what a first-time installer follows, and
   it is the one piece of documentation that silently breaks a fresh install when it
   falls behind — see the v1.0 lesson in §8.
4. **Restart Passenger** (`touch tmp/restart.txt`) so the running process picks up any
   code that depends on the new schema.
5. **Run the Employee Smoke Test**, since it exercises write paths (Add/Edit Product,
   Inventory Transactions) most likely to break on a schema mismatch.
6. **Run the Customer Smoke Test using the maintenance bypass** (§5.3).
7. **Disable Maintenance** only once both smoke tests are clean.

If a migration fails partway through, restore from the backup taken in step 2 before
retrying — do not attempt to manually patch a partially-applied schema change.

---

## 7. Deployment Checklist

A condensed version of §3.1 for pinning to the terminal/notes while deploying:

- [ ] Enable Maintenance Mode, restart Passenger.
- [ ] Back up the database.
- [ ] `git pull`, `pip install -r requirements.txt` if `requirements.txt` changed.
- [ ] Apply any new `database/schema/0NN_*.sql` file(s), in order (§6).
- [ ] Restart Passenger (`touch tmp/restart.txt`).
- [ ] `GET /health` returns `{"status": "ok", "maintenance": true, "version": "..."}`
      with `maintenance` matching what you just set (§5.5).
- [ ] Employee Smoke Test passes (§4), including the Dashboard's "Maintenance Mode
      Enabled" notice being visible.
- [ ] Customer Smoke Test passes, using the maintenance bypass key (§4).
- [ ] Disable Maintenance Mode, restart Passenger.
- [ ] Re-check the homepage loads normally with Maintenance Mode off.

### 7.1 Business Configuration Verification

**Run this before the first go-live, and again after any change to `.env`.** The site
will render perfectly well with none of these set — every unset value is silently
omitted from the page (see §1.5). That safe-failure behaviour is deliberate, but it
also means a deployment can go live with **no contact information at all** and nothing
will look broken. This section is the gate that prevents that.

Confirm each value is present in the server's `.env` **and** is a real business value,
not the development placeholder shipped in `.env.example`:

```
□ BUSINESS_ADDRESS configured
□ BUSINESS_PHONE configured
□ BUSINESS_EMAIL configured
□ BUSINESS_WEBSITE configured
□ BUSINESS_HOURS configured
□ WHATSAPP_BUSINESS_NUMBER configured with leading + and country code (optional)
```

Also confirm the session cookie is hardened (§1.5). In the browser's dev tools,
Application → Cookies, the `session` cookie on the live site must show:

```
□ Secure   flag set    (SESSION_COOKIE_SECURE=True, or absent from .env)
□ HttpOnly flag set
□ SameSite = Lax
```

If `Secure` is missing, the error log will also contain a `SESSION_COOKIE_SECURE is
False` warning from startup — fix `.env` and restart Passenger.

Then verify the business details actually reached the pages (Passenger must have been
restarted after editing `.env` — these are read once at process start):

- [ ] Footer shows the real address, phone, email, and hours on the live site.
- [ ] Contact page shows all five values, and the phone/email/website links work.
- [ ] Enable Maintenance Mode briefly and confirm the 503 screen shows the real phone
      and email, then disable it again.
- [ ] Search the live pages for the placeholder strings `123 Business Road`,
      `+91 98765 43210`, `info@sridevienterprises.example`, and
      `www.sridevienterprises.example`. **Any hit means `.env.example`'s development
      values reached production** — fix before announcing the site.

---

## 8. Lessons Learned

**Sprint 7 (pre-Maintenance Mode).** Deploying new templates without restarting
Passenger left an old Flask process serving stale routes/templates against newly
deployed files, so customers could hit a broken or half-deployed page during that
window. Rule: **any** deploy that changes templates, routes, or schema must restart
Passenger (§2), and — as of Sprint 8 — should also wrap the deploy in Maintenance Mode
(§5) so that window is never customer-visible at all.

**Sprint 5.1 (schema drift).** A live-database column change was made directly against
production/dev, outside of any `database/schema/0NN_*.sql` file, and was only caught
because a later sprint verified the live schema against version control before writing
new queries against it. Rule (already in `AI_CONTEXT.md`): the canonical schema is
always what's committed under `database/schema/` — never hand-modify a live schema
without adding/updating the matching migration file in the same change.

**v0.8.0 (initial deployment).** The first production database was created from an
outdated schema snapshot, not the current `database/schema/` files. Rule: always create
a new database strictly from the current, numerically-ordered `database/schema/` files
(§1.4) — never from an old export or a partially-applied prior attempt.

**v1.0 Sprint 11 (documentation drift broke fresh installs).** §1.4 and README.md both
told installers to import `001` through `009`, but two further migrations had shipped
since that instruction was written (`010_create_departmentimages.sql`,
`011_alter_catalog_add_soft_delete.sql`). Following the documentation literally
produced a database with no `DepartmentImages` table and no `Catalog.IsActive` column —
against which essentially every page fails. Nothing in the codebase pointed at the
documentation, so the drift was invisible until it was tested. Two rules came out of
this: **(a)** adding a `0NN_*.sql` file and updating §1.4 are one change, not two
(§6 step 3); **(b)** a release must actually build a database from
`database/schema/` and boot the app against it, rather than trusting that the install
instructions still describe reality. That simulation immediately found a second,
unrelated fresh-install bug — the Employee Dashboard and Inventory Summary returned
HTTP 500 against an empty `Catalog`, because an unfiltered `SUM()` over zero rows
returns `NULL`, not `0` (fixed in `services/product_service.py:get_inventory_summary()`).
**An install is only proven by installing it.**

**Sprint 8 (Maintenance Mode design).** Maintenance state is a config file
(`config/maintenance.json`), not a database row — deliberately, so that flipping it
never depends on the database being reachable or schema-compatible, which is exactly
the condition Maintenance Mode exists to protect a migration through. See
`AI_CONTEXT.md` → "Sprint 8 — Maintenance Mode & Deployment Hardening" for the full
reasoning.

**Sprint 8 Review (maintenance page reused site chrome).** The first version of the 503
page extended the normal site layout, so it still had working navbar links and a search
bar — every one of which just re-triggered the same 503, which reads as "this link is
broken," not "the whole site is down." Rule: a full-site-outage page must never share a
layout with pages that imply partial availability; it needs its own dedicated,
link-free layout (`layout/minimal.html`) so the "everything is down" message is
unambiguous. If a future page needs the same treatment (e.g. a splash/loading screen),
extend `layout/minimal.html` rather than reusing `layout/base.html` and stripping
things back out of it.
