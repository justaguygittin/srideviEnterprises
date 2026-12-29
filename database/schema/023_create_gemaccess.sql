-- =========================================================
-- Project : Sridevi Enterprises
-- File    : 023_create_gemaccess.sql
-- Purpose : GeM module stage 1 - which employees may use the GeM module.
--
--           Users.Role stays Customer / Employee / Admin. GeM access is a
--           per-employee grant on top of the Employee role:
--
--             a row here          -> the employee can open the GeM module,
--                                    add and edit orders, add notes and
--                                    move orders through the "Order" steps
--             Purchase = 1        -> also the procurement steps
--             Logistics = 1       -> also the dispatch / delivery steps
--             Service = 1         -> also installation / acceptance steps
--             Accounts = 1        -> also invoice / payment steps
--
--           No row means no GeM access at all. Admins never need a row:
--           they always have every area. Enforced in
--           services/gem_access_service.py, read fresh on every request,
--           so removing access takes effect on the employee's next click.
--
--           UpdatedAt is UTC (UTC_TIMESTAMP()).
-- =========================================================

CREATE TABLE IF NOT EXISTS `GemAccess` (
    `UserID` INT NOT NULL PRIMARY KEY,
    `Purchase` TINYINT(1) NOT NULL DEFAULT 0,
    `Logistics` TINYINT(1) NOT NULL DEFAULT 0,
    `Service` TINYINT(1) NOT NULL DEFAULT 0,
    `Accounts` TINYINT(1) NOT NULL DEFAULT 0,
    `UpdatedBy` INT NOT NULL,
    `UpdatedAt` DATETIME NOT NULL,

    CONSTRAINT `fk_gemaccess_userid` FOREIGN KEY (`UserID`) REFERENCES `Users` (`UserID`),
    CONSTRAINT `fk_gemaccess_updatedby` FOREIGN KEY (`UpdatedBy`) REFERENCES `Users` (`UserID`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;
