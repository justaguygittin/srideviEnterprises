-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 026_gem_contract_import.sql
-- Purpose : GeM contract import. Orders can now be read from the
--           contract PDF downloaded from the GeM portal (uploaded by
--           staff; nothing talks to GeM). Adds:
--
--           - GemOrders: buyer organisation details and the paying
--             authority, as printed on the contract. All optional, so
--             hand-entered orders are unaffected.
--           - GemOrderItems: unit, MRP, and the delivery window per line
--             (each consignee line on a contract has its own dates).
--           - GemProductLinks: which Sridevi catalog product a GeM
--             catalogue/product ID is, remembered from saved orders so the
--             next contract for the same GeM product links itself.
--           - GemOrderDocuments: files kept with an order (the contract PDF
--             for now). The file lives outside the web root, in the
--             application's instance folder; StoredName is a random name,
--             never the uploaded file name.
--
--           Times are UTC (UTC_TIMESTAMP()).
-- =========================================================

ALTER TABLE `GemOrders`
    ADD COLUMN `BuyerOrgType` VARCHAR(100) NULL AFTER `BuyerOrganisation`,
    ADD COLUMN `BuyerMinistry` VARCHAR(255) NULL AFTER `BuyerOrgType`,
    ADD COLUMN `BuyerDepartment` VARCHAR(255) NULL AFTER `BuyerMinistry`,
    ADD COLUMN `BuyerOfficeZone` VARCHAR(255) NULL AFTER `BuyerDepartment`,
    ADD COLUMN `BuyerAddress` VARCHAR(500) NULL AFTER `BuyerGSTIN`,
    ADD COLUMN `PayingRole` VARCHAR(50) NULL AFTER `BuyerAddress`,
    ADD COLUMN `PayingMode` VARCHAR(50) NULL AFTER `PayingRole`,
    ADD COLUMN `PayingDesignation` VARCHAR(150) NULL AFTER `PayingMode`,
    ADD COLUMN `PayingEmail` VARCHAR(100) NULL AFTER `PayingDesignation`,
    ADD COLUMN `PayingGSTIN` VARCHAR(15) NULL AFTER `PayingEmail`,
    ADD COLUMN `PayingAddress` VARCHAR(500) NULL AFTER `PayingGSTIN`;

ALTER TABLE `GemOrderItems`
    ADD COLUMN `Unit` VARCHAR(30) NULL AFTER `Quantity`,
    ADD COLUMN `MRP` DECIMAL(12, 2) NULL AFTER `UnitPrice`,
    ADD COLUMN `DeliveryStart` DATE NULL AFTER `InstallationRequired`,
    ADD COLUMN `DeliveryBy` DATE NULL AFTER `DeliveryStart`;

CREATE TABLE IF NOT EXISTS `GemProductLinks` (
    `GemCatalogueID` VARCHAR(60) NOT NULL PRIMARY KEY,
    `ProductID` INT NOT NULL,
    `UpdatedBy` INT NOT NULL,
    `UpdatedAt` DATETIME NOT NULL,

    -- Catalog FK: same precedent as InvoiceItems and GemOrderItems.
    CONSTRAINT `fk_gemproductlinks_product` FOREIGN KEY (`ProductID`) REFERENCES `Catalog` (`id`),
    CONSTRAINT `fk_gemproductlinks_updatedby` FOREIGN KEY (`UpdatedBy`) REFERENCES `Users` (`UserID`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `GemOrderDocuments` (
    `DocumentID` INT AUTO_INCREMENT PRIMARY KEY,
    `GemOrderID` INT NOT NULL,
    `DocType` VARCHAR(30) NOT NULL,
    `OriginalName` VARCHAR(255) NOT NULL,
    `StoredName` CHAR(36) NOT NULL,
    `SizeBytes` INT NOT NULL,
    `SHA256` CHAR(64) NOT NULL,
    `UploadedBy` INT NOT NULL,
    `UploadedAt` DATETIME NOT NULL,

    CONSTRAINT `uq_gemorderdocuments_stored` UNIQUE (`StoredName`),
    CONSTRAINT `fk_gemorderdocuments_order` FOREIGN KEY (`GemOrderID`) REFERENCES `GemOrders` (`GemOrderID`),
    CONSTRAINT `fk_gemorderdocuments_uploadedby` FOREIGN KEY (`UploadedBy`) REFERENCES `Users` (`UserID`),

    INDEX `idx_gemorderdocuments_order` (`GemOrderID`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;
