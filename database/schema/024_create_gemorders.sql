-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 024_create_gemorders.sql
-- Purpose : GeM module stage 1 - GeM orders entered by hand.
--
--           GemOrders            one GeM order / contract
--           GemOrderConsignees   delivery points of an order (one or more)
--           GemOrderItems        products on an order, each sent to one
--                                consignee
--           GemOrderActivity     append-only history: created, edited,
--                                status changed, reopened. Never updated
--                                or deleted by the application.
--           GemOrderNotes        internal notes, append-only
--
--           Status is free text checked by services/gem_order_service.py
--           (STATUSES), so more statuses can be added later without a
--           schema change.
--
--           UnitPrice is per unit INCLUDING GST, as GeM contracts state it.
--           GemOrderItems.ProductID optionally links a line to a Sridevi
--           Catalog product (Catalog is internal since the Receipt
--           Generator merge, so it has a real foreign key, as InvoiceItems).
--
--           ConsigneeState is a 2-digit GST state code
--           (services/gst_service.STATE_NAMES), used for CGST+SGST vs IGST.
--
--           Source is 'Manual' for now; an official GeM API import would
--           add 'GeM API'. OrderNumber is UNIQUE so the same GeM order can
--           never be entered (or later synchronised) twice.
--
--           All DATETIME columns are UTC (UTC_TIMESTAMP()).
-- =========================================================

CREATE TABLE IF NOT EXISTS `GemOrders` (
    `GemOrderID` INT AUTO_INCREMENT PRIMARY KEY,
    `OrderNumber` VARCHAR(60) NOT NULL,
    `ContractNumber` VARCHAR(60) NULL,
    `BidNumber` VARCHAR(60) NULL,
    `BidType` VARCHAR(30) NULL,
    `OrderDate` DATE NOT NULL,
    `DeliveryDueDate` DATE NULL,
    `BuyerName` VARCHAR(150) NOT NULL,
    `BuyerDesignation` VARCHAR(100) NULL,
    `BuyerOrganisation` VARCHAR(255) NULL,
    `BuyerGemUserID` VARCHAR(100) NULL,
    `BuyerPhone` VARCHAR(20) NULL,
    `BuyerEmail` VARCHAR(100) NULL,
    `BuyerGSTIN` CHAR(15) NULL,
    `Status` VARCHAR(50) NOT NULL,
    `AssignedTo` INT NULL,
    `Source` VARCHAR(20) NOT NULL DEFAULT 'Manual',
    `CreatedBy` INT NOT NULL,
    `CreatedAt` DATETIME NOT NULL,
    `UpdatedBy` INT NOT NULL,
    `UpdatedAt` DATETIME NOT NULL,

    CONSTRAINT `uq_gemorders_ordernumber` UNIQUE (`OrderNumber`),
    CONSTRAINT `fk_gemorders_assignedto` FOREIGN KEY (`AssignedTo`) REFERENCES `Users` (`UserID`),
    CONSTRAINT `fk_gemorders_createdby` FOREIGN KEY (`CreatedBy`) REFERENCES `Users` (`UserID`),
    CONSTRAINT `fk_gemorders_updatedby` FOREIGN KEY (`UpdatedBy`) REFERENCES `Users` (`UserID`),

    INDEX `idx_gemorders_status` (`Status`),
    INDEX `idx_gemorders_orderdate` (`OrderDate`),
    INDEX `idx_gemorders_duedate` (`DeliveryDueDate`),
    INDEX `idx_gemorders_assignedto` (`AssignedTo`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `GemOrderConsignees` (
    `ConsigneeID` INT AUTO_INCREMENT PRIMARY KEY,
    `GemOrderID` INT NOT NULL,
    `Position` INT NOT NULL,
    `ConsigneeName` VARCHAR(150) NOT NULL,
    `ContactPerson` VARCHAR(100) NULL,
    `Phone` VARCHAR(20) NULL,
    `Email` VARCHAR(100) NULL,
    `Address` VARCHAR(500) NOT NULL,
    `City` VARCHAR(100) NULL,
    `District` VARCHAR(100) NULL,
    `ConsigneeState` CHAR(2) NOT NULL,
    `PINCode` CHAR(6) NULL,
    `GSTIN` CHAR(15) NULL,
    `InstallationLocation` VARCHAR(255) NULL,

    CONSTRAINT `fk_gemconsignees_order` FOREIGN KEY (`GemOrderID`) REFERENCES `GemOrders` (`GemOrderID`),
    INDEX `idx_gemconsignees_order` (`GemOrderID`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `GemOrderItems` (
    `ItemID` INT AUTO_INCREMENT PRIMARY KEY,
    `GemOrderID` INT NOT NULL,
    `ConsigneeID` INT NOT NULL,
    `Position` INT NOT NULL,
    `ProductID` INT NULL,
    `GemCatalogueID` VARCHAR(60) NULL,
    `ProductName` VARCHAR(255) NOT NULL,
    `Brand` VARCHAR(255) NULL,
    `Model` VARCHAR(255) NULL,
    `Quantity` INT NOT NULL,
    `UnitPrice` DECIMAL(12, 2) NOT NULL,
    `GSTPercent` DECIMAL(5, 2) NOT NULL,
    `Warranty` VARCHAR(100) NULL,
    `InstallationRequired` TINYINT(1) NOT NULL DEFAULT 0,

    CONSTRAINT `fk_gemitems_order` FOREIGN KEY (`GemOrderID`) REFERENCES `GemOrders` (`GemOrderID`),
    CONSTRAINT `fk_gemitems_consignee` FOREIGN KEY (`ConsigneeID`) REFERENCES `GemOrderConsignees` (`ConsigneeID`),
    CONSTRAINT `fk_gemitems_product` FOREIGN KEY (`ProductID`) REFERENCES `Catalog` (`id`),
    CONSTRAINT `chk_gemitems_quantity` CHECK (`Quantity` > 0),
    INDEX `idx_gemitems_order` (`GemOrderID`),
    INDEX `idx_gemitems_product` (`ProductID`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `GemOrderActivity` (
    `ActivityID` INT AUTO_INCREMENT PRIMARY KEY,
    `GemOrderID` INT NOT NULL,
    `ActivityType` VARCHAR(20) NOT NULL,
    `OldStatus` VARCHAR(50) NULL,
    `NewStatus` VARCHAR(50) NULL,
    `Detail` TEXT NULL,
    `Reason` VARCHAR(1000) NULL,
    `UserID` INT NOT NULL,
    `IPAddress` VARCHAR(45) NULL,
    `CreatedAt` DATETIME NOT NULL,

    CONSTRAINT `fk_gemactivity_order` FOREIGN KEY (`GemOrderID`) REFERENCES `GemOrders` (`GemOrderID`),
    CONSTRAINT `fk_gemactivity_user` FOREIGN KEY (`UserID`) REFERENCES `Users` (`UserID`),
    INDEX `idx_gemactivity_order` (`GemOrderID`, `CreatedAt`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `GemOrderNotes` (
    `NoteID` INT AUTO_INCREMENT PRIMARY KEY,
    `GemOrderID` INT NOT NULL,
    `Body` VARCHAR(2000) NOT NULL,
    `UserID` INT NOT NULL,
    `CreatedAt` DATETIME NOT NULL,

    CONSTRAINT `fk_gemnotes_order` FOREIGN KEY (`GemOrderID`) REFERENCES `GemOrders` (`GemOrderID`),
    CONSTRAINT `fk_gemnotes_user` FOREIGN KEY (`UserID`) REFERENCES `Users` (`UserID`),
    INDEX `idx_gemnotes_order` (`GemOrderID`, `CreatedAt`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;
