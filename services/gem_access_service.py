"""
=========================================================
Project : Sridevi Enterprises
File    : gem_access_service.py
Purpose : Who may use the GeM module, and which parts of it.

          Users.Role stays Customer / Employee / Admin (see AI_CONTEXT.md,
          RBAC). GeM access is a per-employee grant stored in GemAccess:

            row present   -> "orders": open the module, add/edit orders,
                             add notes, move orders through the order steps
            Purchase      -> procurement steps
            Logistics     -> dispatch and delivery steps
            Service       -> installation and acceptance steps
            Accounts      -> invoice and payment steps

          Admins always have every area and never need a row. Access is
          read from the database on every request (never cached in the
          session), so a change takes effect on the employee's next click.

Author  : Srikar
=========================================================
"""

import logging
from typing import Any

import mysql.connector
from flask import g, session

from database.db import fetch_all, fetch_one, transaction

logger = logging.getLogger(__name__)

# area key -> (GemAccess column, label shown to Admins, what it allows)
AREAS = {
    "purchase": ("Purchase", "Purchase", "Procurement steps"),
    "logistics": ("Logistics", "Logistics", "Dispatch and delivery steps"),
    "service": ("Service", "Service", "Installation and acceptance steps"),
    "accounts": ("Accounts", "Accounts", "Invoice and payment steps"),
}

_NO_ACCESS = {"gem": False, "orders": False, "admin": False, **{area: False for area in AREAS}}


def get_access(user_id: int | None, role: str | None) -> dict[str, bool]:
    """
    Return {"gem", "orders", "admin", "purchase", "logistics", "service",
    "accounts"} for one user. "gem" (module visible) and "orders" are the
    same thing today; "admin" is only for Admins.
    """

    if not user_id or role not in ("Employee", "Admin"):
        return dict(_NO_ACCESS)
    if role == "Admin":
        return {key: True for key in _NO_ACCESS}

    columns = ", ".join(column for column, _, _ in AREAS.values())
    row = fetch_one(f"SELECT {columns} FROM GemAccess WHERE UserID = %s;", (user_id,))
    if row is None:
        return dict(_NO_ACCESS)
    access = {"gem": True, "orders": True, "admin": False}
    access.update({area: bool(row[column]) for area, (column, _, _) in AREAS.items()})
    return access


def current_access() -> dict[str, bool]:
    """
    The logged-in user's access, looked up once per request. Exposed to
    templates (the portal menu) as get_gem_access(). A database failure
    shows the menu without GeM rather than breaking every portal page.
    """

    if "gem_access" not in g:
        try:
            g.gem_access = get_access(session.get("UserID"), session.get("Role"))
        except mysql.connector.Error:
            logger.exception("GeM access could not be loaded")
            g.gem_access = dict(_NO_ACCESS)
    return g.gem_access


def get_access_list() -> list[dict[str, Any]]:
    """Every Employee account with its GeM access, for the Admin page."""

    columns = ", ".join(f"a.{column}" for column, _, _ in AREAS.values())
    rows = fetch_all(f"""
        SELECT u.UserID, u.Username, e.Name, e.Designation,
               a.UserID IS NOT NULL AS HasAccess, {columns}
        FROM Users u
        LEFT JOIN Employees e ON e.UserID = u.UserID
        LEFT JOIN GemAccess a ON a.UserID = u.UserID
        WHERE u.Role = 'Employee'
        ORDER BY COALESCE(e.Name, u.Username), u.UserID;
    """)
    for row in rows:
        row["HasAccess"] = bool(row["HasAccess"])
        row["areas"] = {area: bool(row[column]) for area, (column, _, _) in AREAS.items()}
    return rows


class NotAnEmployeeError(Exception):
    """GeM access can only be granted to Employee accounts."""


def set_access(user_id: int, enabled: bool, areas: set[str], admin_id: int) -> None:
    """
    Grant (with the given areas) or remove one employee's GeM access.
    Removing it deletes the row; the employee's past orders, notes and
    history are untouched.
    """

    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT Role FROM Users WHERE UserID = %s FOR UPDATE;", (user_id,))
            user = cursor.fetchone()
            if user is None or user["Role"] != "Employee":
                raise NotAnEmployeeError
            if not enabled:
                cursor.execute("DELETE FROM GemAccess WHERE UserID = %s;", (user_id,))
                return
            flags = [1 if area in areas else 0 for area in AREAS]
            columns = [column for column, _, _ in AREAS.values()]
            cursor.execute(f"""
                INSERT INTO GemAccess (UserID, {", ".join(columns)}, UpdatedBy, UpdatedAt)
                VALUES (%s, {", ".join(["%s"] * len(columns))}, %s, UTC_TIMESTAMP())
                ON DUPLICATE KEY UPDATE {", ".join(f"{c} = VALUES({c})" for c in columns)},
                    UpdatedBy = VALUES(UpdatedBy), UpdatedAt = VALUES(UpdatedAt);
            """, (user_id, *flags, admin_id))
        finally:
            cursor.close()


def get_assignable_users() -> list[dict[str, Any]]:
    """Admins and employees with GeM access - the people an order can be assigned to."""

    return fetch_all("""
        SELECT u.UserID, COALESCE(e.Name, u.Username) AS DisplayName, u.Role
        FROM Users u
        LEFT JOIN Employees e ON e.UserID = u.UserID
        LEFT JOIN GemAccess a ON a.UserID = u.UserID
        WHERE u.Role = 'Admin' OR (u.Role = 'Employee' AND a.UserID IS NOT NULL)
        ORDER BY DisplayName, u.UserID;
    """)
