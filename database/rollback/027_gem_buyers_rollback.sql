-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 027_gem_buyers_rollback.sql
-- Purpose : EMERGENCY ONLY - undo 027_gem_buyers.sql.
--
--           This DELETES the GeM buyers register: buyer records, their
--           known emails, notes and each order's link to its buyer. The
--           buyer details stored on each order (BuyerName, BuyerEmail ...)
--           are not touched. Export first. Redeploy the previous
--           application version as well.
-- =========================================================

ALTER TABLE `GemOrders`
    DROP FOREIGN KEY `fk_gemorders_buyer`;

ALTER TABLE `GemOrders`
    DROP INDEX `idx_gemorders_buyer`,
    DROP COLUMN `BuyerID`;

DROP TABLE IF EXISTS `GemBuyerEmails`;
DROP TABLE IF EXISTS `GemBuyers`;
