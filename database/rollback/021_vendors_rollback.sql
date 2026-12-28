-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 021_vendors_rollback.sql
-- Purpose : EMERGENCY ONLY - undo 021_create_vendors.sql.
--
--           This DELETES every vendor, including bank details. Export the
--           Vendors table first. Redeploy the previous application version
--           as well: the current one needs this table for /employee/vendors.
-- =========================================================

DROP TABLE IF EXISTS `Vendors`;
