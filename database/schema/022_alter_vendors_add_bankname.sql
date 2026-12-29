-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 022_alter_vendors_add_bankname.sql
-- Purpose : Add the vendor's bank name beside the account number and IFSC.
--
--           Admin-only, like the other payment columns (enforced in
--           services/vendor_service.py). Existing vendors keep NULL
--           ("not entered yet"). Safe to run twice.
--
--           Import this BEFORE restarting on the code that uses it: vendor
--           pages fail for Admins without the column.
-- =========================================================

ALTER TABLE `Vendors`
    ADD COLUMN IF NOT EXISTS `BankName` VARCHAR(100) NULL AFTER `Supplies`;
