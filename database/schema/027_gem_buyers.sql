-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 027_gem_buyers.sql
-- Purpose : GeM buyers register - the government offices that place GeM
--           orders, grouped across orders.
--
--           GemBuyers        one buyer office: current contact details
--                            and organisation, plus internal notes.
--           GemBuyerEmails   every official email known for a buyer,
--                            lower-cased. A new order is matched to a
--                            buyer by its buyer email (else by GSTIN, when
--                            exactly one buyer has it). Officers change
--                            but an office keeps its old emails here, and
--                            merging two buyers moves the emails too, so
--                            the next contract from either email still
--                            finds the right buyer. An email belongs to
--                            one buyer only (PRIMARY KEY).
--           GemOrders.BuyerID  the buyer an order belongs to. The buyer
--                            columns on GemOrders stay as they were: they
--                            are what that order / contract said; the
--                            GemBuyers row is the current record.
--
--           Existing orders are grouped into buyers below: by buyer email,
--           else GSTIN, else buyer name + organisation. Details come from
--           each group's latest order. Staff can merge buyers that should
--           be one afterwards.
--
--           Times are UTC (UTC_TIMESTAMP()).
-- =========================================================

CREATE TABLE IF NOT EXISTS `GemBuyers` (
    `BuyerID` INT AUTO_INCREMENT PRIMARY KEY,
    `BuyerName` VARCHAR(150) NOT NULL,
    `Designation` VARCHAR(100) NULL,
    `Organisation` VARCHAR(255) NULL,
    `OrgType` VARCHAR(100) NULL,
    `Ministry` VARCHAR(255) NULL,
    `Department` VARCHAR(255) NULL,
    `OfficeZone` VARCHAR(255) NULL,
    `Email` VARCHAR(100) NULL,
    `Phone` VARCHAR(20) NULL,
    `GSTIN` CHAR(15) NULL,
    `Address` VARCHAR(500) NULL,
    `BuyerState` CHAR(2) NULL,
    `Notes` VARCHAR(2000) NULL,
    `CreatedBy` INT NOT NULL,
    `CreatedAt` DATETIME NOT NULL,
    `UpdatedBy` INT NOT NULL,
    `UpdatedAt` DATETIME NOT NULL,
    -- Used only by the grouping of existing orders below, then dropped.
    `BackfillKey` VARCHAR(420) NULL,

    CONSTRAINT `fk_gembuyers_createdby` FOREIGN KEY (`CreatedBy`) REFERENCES `Users` (`UserID`),
    CONSTRAINT `fk_gembuyers_updatedby` FOREIGN KEY (`UpdatedBy`) REFERENCES `Users` (`UserID`),
    INDEX `idx_gembuyers_name` (`BuyerName`),
    INDEX `idx_gembuyers_gstin` (`GSTIN`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `GemBuyerEmails` (
    `EmailKey` VARCHAR(100) NOT NULL PRIMARY KEY,
    `BuyerID` INT NOT NULL,
    `AddedAt` DATETIME NOT NULL,

    CONSTRAINT `fk_gembuyeremails_buyer` FOREIGN KEY (`BuyerID`) REFERENCES `GemBuyers` (`BuyerID`),
    INDEX `idx_gembuyeremails_buyer` (`BuyerID`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

ALTER TABLE `GemOrders`
    ADD COLUMN `BuyerID` INT NULL AFTER `BuyerName`,
    ADD CONSTRAINT `fk_gemorders_buyer` FOREIGN KEY (`BuyerID`) REFERENCES `GemBuyers` (`BuyerID`),
    ADD INDEX `idx_gemorders_buyer` (`BuyerID`);

-- ---------------------------------------------------------
-- Group existing orders into buyers.
-- ---------------------------------------------------------

CREATE TABLE `_GemBuyerBackfill` (
    `GemOrderID` INT NOT NULL PRIMARY KEY,
    `BKey` VARCHAR(420) NOT NULL,
    INDEX `idx_backfill_key` (`BKey`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

INSERT INTO `_GemBuyerBackfill` (`GemOrderID`, `BKey`)
SELECT `GemOrderID`,
       CASE
           WHEN TRIM(COALESCE(`BuyerEmail`, '')) <> '' THEN CONCAT('e:', LOWER(TRIM(`BuyerEmail`)))
           WHEN TRIM(COALESCE(`BuyerGSTIN`, '')) <> '' THEN CONCAT('g:', UPPER(TRIM(`BuyerGSTIN`)))
           ELSE CONCAT('n:', LOWER(TRIM(`BuyerName`)), '|', LOWER(TRIM(COALESCE(`BuyerOrganisation`, ''))))
       END
FROM `GemOrders`
WHERE `BuyerID` IS NULL;

-- One buyer per key, with the details of that key's latest order.
INSERT INTO `GemBuyers`
    (`BuyerName`, `Designation`, `Organisation`, `OrgType`, `Ministry`, `Department`, `OfficeZone`,
     `Email`, `Phone`, `GSTIN`, `Address`, `BuyerState`, `Notes`,
     `CreatedBy`, `CreatedAt`, `UpdatedBy`, `UpdatedAt`, `BackfillKey`)
SELECT TRIM(o.`BuyerName`), o.`BuyerDesignation`, o.`BuyerOrganisation`, o.`BuyerOrgType`, o.`BuyerMinistry`,
       o.`BuyerDepartment`, o.`BuyerOfficeZone`, NULLIF(TRIM(o.`BuyerEmail`), ''), o.`BuyerPhone`,
       NULLIF(o.`BuyerGSTIN`, ''), o.`BuyerAddress`,
       IF(o.`BuyerGSTIN` REGEXP '^[0-9]{2}', LEFT(o.`BuyerGSTIN`, 2), NULL), NULL,
       o.`CreatedBy`, UTC_TIMESTAMP(), o.`CreatedBy`, UTC_TIMESTAMP(), k.`BKey`
FROM `_GemBuyerBackfill` k
JOIN `GemOrders` o ON o.`GemOrderID` = k.`GemOrderID`
WHERE NOT EXISTS (
    SELECT 1
    FROM `_GemBuyerBackfill` k2
    JOIN `GemOrders` o2 ON o2.`GemOrderID` = k2.`GemOrderID`
    WHERE k2.`BKey` = k.`BKey`
      AND (o2.`OrderDate` > o.`OrderDate` OR (o2.`OrderDate` = o.`OrderDate` AND o2.`GemOrderID` > o.`GemOrderID`))
);

INSERT INTO `GemBuyerEmails` (`EmailKey`, `BuyerID`, `AddedAt`)
SELECT SUBSTRING(`BackfillKey`, 3), `BuyerID`, UTC_TIMESTAMP()
FROM `GemBuyers`
WHERE `BackfillKey` LIKE 'e:%';

UPDATE `GemOrders` o
JOIN `_GemBuyerBackfill` k ON k.`GemOrderID` = o.`GemOrderID`
JOIN `GemBuyers` b ON b.`BackfillKey` = k.`BKey`
SET o.`BuyerID` = b.`BuyerID`;

DROP TABLE `_GemBuyerBackfill`;

ALTER TABLE `GemBuyers` DROP COLUMN `BackfillKey`;
