-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 028_gem_stock_reservations_rollback.sql
-- Purpose : EMERGENCY ONLY - undo 028_gem_stock_reservations.sql.
--
--           This DELETES every GeM stock reservation (which orders hold
--           which stock). Stock quantities are not touched: reservations
--           never changed them. Redeploy the previous application
--           version as well.
-- =========================================================

DROP TABLE IF EXISTS `GemStockReservations`;
