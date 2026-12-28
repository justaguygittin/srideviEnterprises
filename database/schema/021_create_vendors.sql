-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 021_create_vendors.sql
-- Purpose : Vendor Management stage 1 - the vendor list.
--
--           Only VendorName and Phone are required. Every other detail may
--           be filled in later; the application lists what is missing.
--
--           HasNoGSTIN = 1 records "this vendor is not GST registered",
--           which is different from GSTIN IS NULL ("not entered yet").
--           GSTIN is UNIQUE; NULLs do not collide.
--
--           BankAccountNumber, BankIFSC and UPIID are Admin-only. That is
--           enforced in services/vendor_service.py, which never selects
--           them for an Employee.
--
--           CreatedAt/UpdatedAt are UTC (UTC_TIMESTAMP()).
-- =========================================================

CREATE TABLE IF NOT EXISTS `Vendors` (
    `VendorID` INT AUTO_INCREMENT PRIMARY KEY,
    `VendorName` VARCHAR(150) NOT NULL,
    `Phone` VARCHAR(20) NOT NULL,
    `AltPhone` VARCHAR(20) NULL,
    `ContactPerson` VARCHAR(100) NULL,
    `Email` VARCHAR(100) NULL,
    `GSTIN` CHAR(15) NULL,
    `HasNoGSTIN` TINYINT(1) NOT NULL DEFAULT 0,
    `Address` VARCHAR(500) NULL,
    `Supplies` VARCHAR(500) NULL,
    `BankAccountNumber` VARCHAR(20) NULL,
    `BankIFSC` CHAR(11) NULL,
    `UPIID` VARCHAR(100) NULL,
    `Notes` VARCHAR(1000) NULL,
    `CreatedBy` INT NOT NULL,
    `CreatedAt` DATETIME NOT NULL,
    `UpdatedBy` INT NOT NULL,
    `UpdatedAt` DATETIME NOT NULL,

    CONSTRAINT `uq_vendors_gstin` UNIQUE (`GSTIN`),
    CONSTRAINT `fk_vendors_createdby` FOREIGN KEY (`CreatedBy`) REFERENCES `Users` (`UserID`),
    CONSTRAINT `fk_vendors_updatedby` FOREIGN KEY (`UpdatedBy`) REFERENCES `Users` (`UserID`),

    INDEX `idx_vendors_name` (`VendorName`),
    INDEX `idx_vendors_phone` (`Phone`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;
