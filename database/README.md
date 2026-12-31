# Database Documentation

## Database

MariaDB

## Development Configuration

Host: 127.0.0.1

Port: 3307

Database:
gsrikari_Sridevi_Enterprises

## Tables

- Catalog
- Customers
- DepartmentImages
- Employees
- Enquiries
- GemAccess
- GemOrderActivity
- GemOrderConsignees
- GemOrderDocuments
- GemOrderItems
- GemOrderNotes
- GemOrders
- GemProductLinks
- InvoiceItems
- Invoices
- ProductDetails
- ProductImages
- StockHistory
- Users
- VendorBillItems
- VendorBills
- Vendors

## Schema Files

The canonical schema is `database/schema/`, files `001_create_catalog.sql` through
`028_gem_stock_reservations.sql`. Create any new database by importing **all**
of them in numeric order — see DEPLOYMENT.md § 1.4, which lists what each file does.
Never create a database from an export or a partial import.

## Notes

- Catalog was historically the shared table with the Receipt Generator - see
  the Invoice Generator Module (Merge) note below; that project has since
  been folded into this application, so Catalog is now fully internal.
- Invoices / InvoiceItems (`013_create_invoices.sql`, `014_create_invoiceitems.sql`
  — Invoice Generator Module merge, see AI_CONTEXT.md) store every generated
  GST invoice. InvoiceItems snapshots each line's product name/model/HSN/
  price/GST% at generation time and is never re-derived from Catalog later.
  `InvoiceItems.ProductID` is Catalog's first real inbound foreign key -
  every other table below deliberately has none, because Catalog used to be
  shared with the independently-deployed Receipt Generator project; that
  reason no longer applies now that Catalog is fully internal.
- Catalog gained `IsActive`, `DeletedAt`, and `DeletedBy` in
  `011_alter_catalog_add_soft_delete.sql` (v1.0 Sprint 7, Product Lifecycle
  Management). Products are soft-deleted (deactivated) by setting `IsActive = 0` -
  there is no hard `DELETE` anywhere in this codebase. `IsActive` defaults to `TRUE`,
  so existing rows, and any row the Receipt Generator inserts, stay visible by default.
- Department is used for homepage category grouping.
- DepartmentImages (`010_create_departmentimages.sql`, Department Image Management) stores presentation-only data (image filename, display order, active flag) for each Catalog department, matched by `DepartmentName` (UNIQUE). It is not a Departments table and does not replace `Catalog.Department` as the source of truth for product classification - a department only needs a Catalog row, never the other way around.
- ProductDetails stores specifications.
- ProductImages stores image paths.
- StockHistory is employee-only. Extended in `009_alter_stockhistory_add_transaction_columns.sql` (v1.0 Sprint 5 foundation) with `TransactionType`, `QuantityChanged`, `ReferenceType`, `ReferenceID` - no new table, no rename, no existing columns/data touched.
- Users manages authentication.
- GemAccess (`023_create_gemaccess.sql`) grants the GeM module to individual Employees, with optional areas `Purchase`, `Logistics`, `Service`, `Accounts`. No row = no GeM access. Admins never need a row. `Users.Role` is unchanged.
- GemOrders and its children (`024_create_gemorders.sql`) hold GeM orders entered by hand. `OrderNumber` is UNIQUE (stored without spaces, upper case). `GemOrderItems.UnitPrice` includes GST, as GeM contracts state it; `GemOrderItems.ProductID` optionally links a line to `Catalog` (real FK). `GemOrderConsignees.ConsigneeState` is a GST state code. `GemOrderActivity` and `GemOrderNotes` are append-only: the application never updates or deletes them. Rollback: `database/rollback/023_024_gem_rollback.sql`.
- `026_gem_contract_import.sql` adds optional buyer organisation (`BuyerOrgType`, `BuyerMinistry`, `BuyerDepartment`, `BuyerOfficeZone`, `BuyerAddress`) and paying authority (`Paying*`) columns to GemOrders and `Unit`, `MRP`, `DeliveryStart`, `DeliveryBy` to GemOrderItems, as printed on GeM contracts. GemProductLinks maps a GeM catalogue/product id to a Catalog product (real FK), updated whenever an order line links the two. GemOrderDocuments lists files kept with an order (the contract PDF); the file is `<instance>/gem_documents/<StoredName>.pdf`, never under `static/`. `GemOrders.Source` is `'Contract PDF'` for orders read from a contract. Rollback: `database/rollback/026_gem_contract_import_rollback.sql`.
- `027_gem_buyers.sql` adds the GeM buyers register. GemBuyers holds each buyer office's current details and internal notes; GemOrders.BuyerID (FK) links each order to its buyer, while the order's own `Buyer*` columns stay as that contract stated them. GemBuyerEmails (`EmailKey` = lower-cased email, PRIMARY KEY, so an email belongs to one buyer) lists every email that matches a buyer: new orders are linked by buyer email, else by GSTIN when exactly one buyer has it, else a new buyer is created. Merging two buyers moves their orders and emails and deletes the merged row. The migration groups existing orders into buyers (email, else GSTIN, else name + organisation) using a temporary `_GemBuyerBackfill` table and `BackfillKey` column, both dropped at the end. Rollback: `database/rollback/027_gem_buyers_rollback.sql`.
- `028_gem_stock_reservations.sql` adds GemStockReservations: stock held for an open GeM order, one row per (GemOrderID, ProductID), Quantity > 0. A reservation is a hold only: it never changes `Catalog.stock_quantity` or writes StockHistory; free stock = stock − all reservations. Rows are removed when the order is dispatched, returned, completed or cancelled, or released by hand. Rollback: `database/rollback/028_gem_stock_reservations_rollback.sql`.
- Vendors (`021_create_vendors.sql`) is the vendor list; `022_alter_vendors_add_bankname.sql` adds `BankName`. `BankName`, `BankAccountNumber`, `BankIFSC` and `UPIID` are Admin-only; `services/vendor_service.py` never selects them for an Employee. `HasNoGSTIN = 1` means "not registered", while `GSTIN IS NULL` alone means "not entered yet".
- VendorBills and VendorBillItems (`025_create_vendorbills.sql`) hold purchase bills from vendors (Admin only). `UnitPrice` is per unit excluding GST; `TaxType` is `CGST_SGST`, `IGST` or `NONE`. `LineType` `Product` lines have a `ProductID` (real FK to `Catalog`) and added stock through `StockHistory` (`ReferenceType = 'VENDOR_BILL'`, `ReferenceID = BillID`); `Charge` lines have none. Bills are never updated except to cancel them (`Status`, `CancelReason`, `CancelledBy`, `CancelledAt`) and never deleted. `ActiveBillNumber` (stored generated column) is `BillNumber` while Posted and NULL once Cancelled; UNIQUE (`VendorID`, `ActiveBillNumber`) stops the same bill being posted twice. Rollback: `database/rollback/025_vendorbills_rollback.sql`.
- `012_add_performance_indexes.sql` (v1.1 Sprint 12) adds indexes on `Catalog.Department`/`category`/`brand` and `ProductImages`/`ProductDetails.ProductID` - purely additive, no column/table change.
