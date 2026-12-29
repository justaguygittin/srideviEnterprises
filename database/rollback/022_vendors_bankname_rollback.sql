-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 022_vendors_bankname_rollback.sql
-- Purpose : EMERGENCY ONLY - undo 022_alter_vendors_add_bankname.sql.
--
--           This DELETES every saved vendor bank name; nothing else is
--           touched. Redeploy the previous application version first: the
--           current one needs this column.
-- =========================================================

ALTER TABLE `Vendors` DROP COLUMN IF EXISTS `BankName`;
