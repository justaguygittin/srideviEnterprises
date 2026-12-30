-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 025_create_vendorbills.sql
-- Purpose : Vendor Management stage 2 - purchase bills from vendors.
--
--           Admin only (purchase cost must not reach Employees - see
--           AI_CONTEXT.md Business Rules). Saving a bill adds its product
--           lines to Catalog.stock_quantity, with one StockHistory row per
--           product (ReferenceType 'VENDOR_BILL', ReferenceID = BillID).
--
--           Bills are never edited or deleted. A wrong bill is cancelled
--           with a reason (its stock is taken back out, again through
--           StockHistory) and entered again.
--
--           ActiveBillNumber is BillNumber while the bill is Posted and
--           NULL once it is Cancelled, so one vendor cannot have the same
--           bill number posted twice, but a cancelled bill's number can be
--           entered again.
--
--           UnitPrice is per unit EXCLUDING GST, as vendor tax invoices
--           show it. TaxType is chosen per bill: CGST_SGST, IGST, or NONE
--           (vendor not GST registered; GSTPercent is then stored as 0).
--
--           Line types: 'Product' lines name a Catalog product and add
--           stock. 'Charge' lines (freight, packing, installation...) only
--           count in the bill total.
--
--           Times are UTC (UTC_TIMESTAMP()).
-- =========================================================

CREATE TABLE IF NOT EXISTS `VendorBills` (
    `BillID` INT AUTO_INCREMENT PRIMARY KEY,
    `VendorID` INT NOT NULL,
    `BillNumber` VARCHAR(50) NOT NULL,
    `BillDate` DATE NOT NULL,
    `TaxType` VARCHAR(10) NOT NULL,
    `RoundOff` DECIMAL(6, 2) NOT NULL DEFAULT 0.00,
    `Notes` VARCHAR(1000) NULL,
    `Status` VARCHAR(20) NOT NULL DEFAULT 'Posted',
    `ActiveBillNumber` VARCHAR(50) AS (IF(`Status` = 'Posted', `BillNumber`, NULL)) STORED,
    `CancelReason` VARCHAR(500) NULL,
    `CancelledBy` INT NULL,
    `CancelledAt` DATETIME NULL,
    `CreatedBy` INT NOT NULL,
    `CreatedAt` DATETIME NOT NULL,

    CONSTRAINT `chk_vendorbills_taxtype` CHECK (`TaxType` IN ('CGST_SGST', 'IGST', 'NONE')),
    CONSTRAINT `chk_vendorbills_status` CHECK (`Status` IN ('Posted', 'Cancelled')),
    CONSTRAINT `uq_vendorbills_vendor_number` UNIQUE (`VendorID`, `ActiveBillNumber`),
    CONSTRAINT `fk_vendorbills_vendor` FOREIGN KEY (`VendorID`) REFERENCES `Vendors` (`VendorID`),
    CONSTRAINT `fk_vendorbills_createdby` FOREIGN KEY (`CreatedBy`) REFERENCES `Users` (`UserID`),
    CONSTRAINT `fk_vendorbills_cancelledby` FOREIGN KEY (`CancelledBy`) REFERENCES `Users` (`UserID`),

    INDEX `idx_vendorbills_billdate` (`BillDate`),
    INDEX `idx_vendorbills_status` (`Status`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `VendorBillItems` (
    `ItemID` INT AUTO_INCREMENT PRIMARY KEY,
    `BillID` INT NOT NULL,
    `Position` SMALLINT NOT NULL,
    `LineType` VARCHAR(10) NOT NULL,
    `ProductID` INT NULL,
    `Description` VARCHAR(255) NOT NULL,
    `HSN` VARCHAR(10) NULL,
    `Quantity` INT NOT NULL,
    `UnitPrice` DECIMAL(12, 2) NOT NULL,
    `GSTPercent` DECIMAL(5, 2) NOT NULL,

    CONSTRAINT `chk_vendorbillitems_linetype` CHECK (`LineType` IN ('Product', 'Charge')),
    CONSTRAINT `chk_vendorbillitems_product` CHECK ((`LineType` = 'Product') = (`ProductID` IS NOT NULL)),
    CONSTRAINT `chk_vendorbillitems_quantity` CHECK (`Quantity` > 0),
    CONSTRAINT `chk_vendorbillitems_price` CHECK (`UnitPrice` >= 0),
    CONSTRAINT `fk_vendorbillitems_bill` FOREIGN KEY (`BillID`) REFERENCES `VendorBills` (`BillID`),
    -- Catalog FK: same precedent as InvoiceItems and GemOrderItems.
    CONSTRAINT `fk_vendorbillitems_product` FOREIGN KEY (`ProductID`) REFERENCES `Catalog` (`id`),

    INDEX `idx_vendorbillitems_bill` (`BillID`, `Position`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;
