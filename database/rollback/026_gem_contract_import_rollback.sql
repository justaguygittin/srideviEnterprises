-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 026_gem_contract_import_rollback.sql
-- Purpose : EMERGENCY ONLY - undo 026_gem_contract_import.sql.
--
--           This DELETES the list of stored contract PDFs and the
--           remembered GeM-to-catalog product links, and drops the buyer
--           organisation, paying authority, unit, MRP and delivery date
--           columns with their data. Export first. Redeploy the previous
--           application version as well.
--
--           The PDF files themselves stay in instance/gem_documents/;
--           delete that folder by hand if they should go too.
-- =========================================================

DROP TABLE IF EXISTS `GemOrderDocuments`;
DROP TABLE IF EXISTS `GemProductLinks`;

ALTER TABLE `GemOrderItems`
    DROP COLUMN `DeliveryBy`,
    DROP COLUMN `DeliveryStart`,
    DROP COLUMN `MRP`,
    DROP COLUMN `Unit`;

ALTER TABLE `GemOrders`
    DROP COLUMN `PayingAddress`,
    DROP COLUMN `PayingGSTIN`,
    DROP COLUMN `PayingEmail`,
    DROP COLUMN `PayingDesignation`,
    DROP COLUMN `PayingMode`,
    DROP COLUMN `PayingRole`,
    DROP COLUMN `BuyerAddress`,
    DROP COLUMN `BuyerOfficeZone`,
    DROP COLUMN `BuyerDepartment`,
    DROP COLUMN `BuyerMinistry`,
    DROP COLUMN `BuyerOrgType`;
