-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 025_vendorbills_rollback.sql
-- Purpose : EMERGENCY ONLY - undo 025_create_vendorbills.sql.
--
--           This DELETES every vendor bill and its lines. Export both
--           tables first. Redeploy the previous application version as
--           well: the current one needs them for /employee/vendor-bills.
--
--           Stock is NOT changed: the stock the bills added stays in
--           Catalog.stock_quantity, and their StockHistory rows
--           (ReferenceType 'VENDOR_BILL') stay as history, pointing at
--           bill ids that no longer exist.
-- =========================================================

DROP TABLE IF EXISTS `VendorBillItems`;
DROP TABLE IF EXISTS `VendorBills`;
