-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 023_024_gem_rollback.sql
-- Purpose : EMERGENCY ONLY - undo 023_create_gemaccess.sql and
--           024_create_gemorders.sql.
--
--           This DELETES every GeM order, its consignees, items, notes and
--           full history, and every employee's GeM access. Export these
--           tables first. Redeploy the previous application version as
--           well: the current one needs them for /employee/gem.
--
--           Dropped children first, because of the foreign keys.
-- =========================================================

DROP TABLE IF EXISTS `GemOrderNotes`;
DROP TABLE IF EXISTS `GemOrderActivity`;
DROP TABLE IF EXISTS `GemOrderItems`;
DROP TABLE IF EXISTS `GemOrderConsignees`;
DROP TABLE IF EXISTS `GemOrders`;
DROP TABLE IF EXISTS `GemAccess`;
