-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 028_gem_stock_reservations.sql
-- Purpose : GeM stock reservations - stock set aside for an open GeM
--           order before it is dispatched.
--
--           A reservation is a HOLD, not a stock movement (user decision,
--           Dec 2026): Catalog.stock_quantity does not change and nothing
--           is written to StockHistory. Free stock = stock_quantity minus
--           everything reserved. Stock leaves at dispatch (a later stage).
--
--           One row per order and Sridevi product, not per order line:
--           order lines are replaced as a whole when an order is edited,
--           and the hold must survive that. A line's own share is worked
--           out on screen (lines filled in position order).
--
--           Staff reserve per order (Purchase area); stock that arrives
--           later is never handed out automatically. Reservations are
--           released when the order is cancelled, completed or moved to
--           a status after dispatch, or by hand.
--
--           Requires: 024 (GemOrders), 026.
-- =========================================================

CREATE TABLE IF NOT EXISTS `GemStockReservations` (
    `GemOrderID` INT NOT NULL,
    `ProductID` INT NOT NULL,
    `Quantity` INT NOT NULL,
    `ReservedBy` INT NOT NULL,
    `ReservedAt` DATETIME NOT NULL,

    PRIMARY KEY (`GemOrderID`, `ProductID`),
    CONSTRAINT `chk_gemreservations_quantity` CHECK (`Quantity` > 0),
    CONSTRAINT `fk_gemreservations_order` FOREIGN KEY (`GemOrderID`) REFERENCES `GemOrders` (`GemOrderID`),
    -- Catalog FK: same precedent as InvoiceItems and GemOrderItems.
    CONSTRAINT `fk_gemreservations_product` FOREIGN KEY (`ProductID`) REFERENCES `Catalog` (`id`),
    CONSTRAINT `fk_gemreservations_reservedby` FOREIGN KEY (`ReservedBy`) REFERENCES `Users` (`UserID`),

    INDEX `idx_gemreservations_product` (`ProductID`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;
