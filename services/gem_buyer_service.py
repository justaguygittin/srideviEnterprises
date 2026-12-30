"""
=========================================================
Project : Sridevi Enterprises
File    : gem_buyer_service.py
Purpose : GeM buyers register: the government offices that place GeM
          orders, grouped across orders.

          Matching: an order belongs to the buyer that owns its buyer email
          (GemBuyerEmails, lower-cased), else the one buyer with its GSTIN.
          With no match a new buyer is created from the order when it is
          saved. Staff can pick a different buyer on the order form.

          The buyer columns on GemOrders are what that order said; the
          GemBuyers row is the current record. Linking an order fills only
          the buyer's empty fields, so edits made in the register are never
          overwritten by a later contract.

          Who: everyone with GeM access can view, add and edit buyers
          (the routes check this). Merging two buyers is Admin only.

Author  : Srikar
=========================================================
"""

import re
from datetime import date
from typing import Any

from database.db import fetch_all, fetch_one, transaction
from services import gst_service
from services.gem_contract_parser import split_address

# form field -> (column, label, maximum length)
BUYER_FIELDS = {
    "name": ("BuyerName", "Buyer name", 150),
    "designation": ("Designation", "Designation", 100),
    "organisation": ("Organisation", "Organisation name", 255),
    "org_type": ("OrgType", "Organisation type", 100),
    "ministry": ("Ministry", "Ministry", 255),
    "department": ("Department", "Department", 255),
    "office_zone": ("OfficeZone", "Office zone", 255),
    "email": ("Email", "Email", 100),
    "phone": ("Phone", "Phone", 20),
    "gstin": ("GSTIN", "GSTIN", 15),
    "address": ("Address", "Address", 500),
    "state": ("BuyerState", "State", 2),
    "notes": ("Notes", "Notes", 2000),
}

# Order column -> buyer column, for creating a buyer from an order and
# filling a buyer's empty fields.
_FROM_ORDER = {
    "BuyerName": "BuyerName", "BuyerDesignation": "Designation", "BuyerOrganisation": "Organisation",
    "BuyerOrgType": "OrgType", "BuyerMinistry": "Ministry", "BuyerDepartment": "Department",
    "BuyerOfficeZone": "OfficeZone", "BuyerEmail": "Email", "BuyerPhone": "Phone", "BuyerGSTIN": "GSTIN",
    "BuyerAddress": "Address",
}

BUYER_REF = re.compile(r"\[#(\d+)\]\s*$")
_STATE_CODES = {name.upper(): code for code, name in gst_service.STATE_NAMES.items()}  # later codes win (AP -> 37)
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_PATTERN = re.compile(r"^\+?\d{7,15}$")

SORTS = {
    "recent": "LastOrderDate IS NULL, LastOrderDate DESC, b.BuyerID DESC",
    "name": "b.BuyerName, b.BuyerID",
    "value": "TotalValue DESC, b.BuyerID DESC",
    "orders": "OrderCount DESC, b.BuyerID DESC",
}


class BuyerError(ValueError):
    """A buyer change that is not allowed; the message is shown to the user."""


class BuyerChangedError(Exception):
    """The buyer was changed by someone else since the page was loaded."""


def email_key(email: str | None) -> str:
    return (email or "").strip().lower()


def buyer_reference(buyer: dict[str, Any]) -> str:
    """'SSPOs · Department of Posts · sspo@x.gov.in [#12]' - parsed back by BUYER_REF."""

    parts = [buyer["BuyerName"]]
    place = buyer.get("OfficeZone") or buyer.get("Organisation")
    if place:
        parts.append(place)
    if buyer.get("Email"):
        parts.append(buyer["Email"])
    return f'{" · ".join(parts)} [#{buyer["BuyerID"]}]'


def get_buyer_choices() -> list[dict[str, Any]]:
    """Every buyer, for the order form's buyer list (with details, to fill an empty buyer section)."""

    buyers = fetch_all("""
        SELECT BuyerID, BuyerName, Designation, Organisation, OrgType, Ministry, Department, OfficeZone,
               Email, Phone, GSTIN, Address
        FROM GemBuyers ORDER BY BuyerName, BuyerID;
    """)
    for buyer in buyers:
        buyer["reference"] = buyer_reference(buyer)
    return buyers


def parse_reference(raw: str) -> int | None:
    """The buyer id in a reference picked from the list, or None."""

    match = BUYER_REF.search(raw or "")
    return int(match.group(1)) if match else None


def get_buyer_brief(buyer_id: int) -> dict[str, Any] | None:
    return fetch_one("SELECT BuyerID, BuyerName, Organisation, OfficeZone, Email FROM GemBuyers WHERE BuyerID = %s;",
                     (buyer_id,))


def _state_for(gstin: str | None, address: str | None, fallback: str | None = None) -> str | None:
    if gstin and gstin[:2] in gst_service.STATE_NAMES:
        return gstin[:2]
    code = _STATE_CODES.get(split_address(address or "")["state_name"].upper())
    return code or fallback or None


# ---------------------------------------------------------------------------
# Matching orders to buyers
# ---------------------------------------------------------------------------

def find_match(email: str | None, gstin: str | None, cursor=None) -> tuple[dict[str, Any] | None, str]:
    """
    The buyer an order with this email / GSTIN belongs to, and how it was
    found ('email' or 'GSTIN'); (None, '') when there is none.
    """

    def one(query, params):
        if cursor is None:
            return fetch_all(query, params)
        cursor.execute(query, params)
        rows = cursor.fetchall()
        return [row if isinstance(row, dict) else dict(zip(cursor.column_names, row)) for row in rows]

    key = email_key(email)
    if key:
        rows = one("""
            SELECT b.BuyerID, b.BuyerName, b.Organisation, b.OfficeZone, b.Email
            FROM GemBuyerEmails e JOIN GemBuyers b ON b.BuyerID = e.BuyerID WHERE e.EmailKey = %s;
        """, (key,))
        if rows:
            return rows[0], "email"
    gstin = (gstin or "").strip().upper()
    if gstin:
        rows = one("""
            SELECT BuyerID, BuyerName, Organisation, OfficeZone, Email FROM GemBuyers WHERE GSTIN = %s LIMIT 2;
        """, (gstin,))
        if len(rows) == 1:
            return rows[0], "GSTIN"
    return None, ""


def resolve(cursor, data: dict[str, Any]) -> int | None:
    """The buyer this order should be linked to: the one picked, else the match; None = create one."""

    if data.get("buyer_id"):
        return data["buyer_id"]
    buyer, _ = find_match(data.get("buyer_email"), data.get("buyer_gstin"), cursor)
    return buyer["BuyerID"] if buyer else None


def attach(cursor, buyer_id: int | None, order_values: dict[str, Any], consignee_state: str | None,
           user_id: int) -> int:
    """
    Inside an order write: create the buyer (buyer_id None) or fill the
    chosen buyer's empty fields from the order, and remember the order's
    buyer email for this buyer unless another buyer already owns it.
    `order_values` uses GemOrders column names. Returns the buyer id.
    """

    fields = {column: (order_values.get(source) or None) for source, column in _FROM_ORDER.items()}
    if buyer_id is None:
        fields["BuyerState"] = _state_for(fields["GSTIN"], fields["Address"], consignee_state)
        cursor.execute(f"""
            INSERT INTO GemBuyers ({", ".join(fields)}, CreatedBy, CreatedAt, UpdatedBy, UpdatedAt)
            VALUES ({", ".join(["%s"] * len(fields))}, %s, UTC_TIMESTAMP(), %s, UTC_TIMESTAMP());
        """, (*fields.values(), user_id, user_id))
        buyer_id = cursor.lastrowid
    else:
        cursor.execute("SELECT * FROM GemBuyers WHERE BuyerID = %s FOR UPDATE;", (buyer_id,))
        row = cursor.fetchone()
        if row is None:
            raise BuyerError("The buyer picked for this order no longer exists. Pick another.")
        current = row if isinstance(row, dict) else dict(zip(cursor.column_names, row))
        fields.pop("BuyerName")
        if not current["BuyerState"]:
            fields["BuyerState"] = _state_for(fields["GSTIN"] or current["GSTIN"],
                                              fields["Address"] or current["Address"], consignee_state)
        fill = {column: value for column, value in fields.items() if value and not current[column]}
        if fill:
            cursor.execute(f"""
                UPDATE GemBuyers SET {", ".join(f"{column} = %s" for column in fill)},
                    UpdatedBy = %s, UpdatedAt = UTC_TIMESTAMP()
                WHERE BuyerID = %s;
            """, (*fill.values(), user_id, buyer_id))

    key = email_key(order_values.get("BuyerEmail"))
    if key:
        cursor.execute("""
            INSERT IGNORE INTO GemBuyerEmails (EmailKey, BuyerID, AddedAt) VALUES (%s, %s, UTC_TIMESTAMP());
        """, (key, buyer_id))
    return buyer_id


# ---------------------------------------------------------------------------
# The register's own add / edit / merge
# ---------------------------------------------------------------------------

def validate_buyer(form: Any) -> tuple[dict[str, Any], dict[str, str]]:
    data = {name: (form.get(name) or "").strip() for name in BUYER_FIELDS}
    errors: dict[str, str] = {}
    data["phone"] = re.sub(r"[\s\-().]", "", data["phone"])
    data["gstin"] = re.sub(r"\s", "", data["gstin"]).upper()

    if not data["name"]:
        errors["name"] = "Enter the buyer's name or office."
    if data["email"] and not _EMAIL_PATTERN.match(data["email"]):
        errors["email"] = "Enter a valid email address."
    if data["phone"] and not _PHONE_PATTERN.match(data["phone"]):
        errors["phone"] = "Enter a valid phone number, 7 to 15 digits."
    if data["gstin"] and not gst_service.is_valid_gstin(data["gstin"]):
        errors["gstin"] = "Enter a valid 15-character GSTIN, or leave it empty."
    if data["state"] and data["state"] not in gst_service.STATE_NAMES:
        errors["state"] = "Choose a state from the list."
    for name, (_, label, maximum) in BUYER_FIELDS.items():
        if name not in errors and len(data[name]) > maximum:
            errors[name] = f"{label} must be {maximum} characters or fewer."
    return data, errors


def email_owner(email: str, exclude_id: int | None = None) -> dict[str, Any] | None:
    """The other buyer that already owns this email, if any."""

    key = email_key(email)
    if not key:
        return None
    return fetch_one("""
        SELECT b.BuyerID, b.BuyerName FROM GemBuyerEmails e JOIN GemBuyers b ON b.BuyerID = e.BuyerID
        WHERE e.EmailKey = %s AND b.BuyerID <> %s;
    """, (key, exclude_id or 0))


def _values(data: dict[str, Any]) -> dict[str, Any]:
    return {column: data[name] or None for name, (column, _, _) in BUYER_FIELDS.items()}


def create_buyer(data: dict[str, Any], user_id: int) -> int:
    values = _values(data)
    with transaction() as conn:
        cursor = conn.cursor()
        try:
            _claim_email(cursor, data["email"], None)
            cursor.execute(f"""
                INSERT INTO GemBuyers ({", ".join(values)}, CreatedBy, CreatedAt, UpdatedBy, UpdatedAt)
                VALUES ({", ".join(["%s"] * len(values))}, %s, UTC_TIMESTAMP(), %s, UTC_TIMESTAMP());
            """, (*values.values(), user_id, user_id))
            buyer_id = cursor.lastrowid
            if data["email"]:
                cursor.execute("INSERT INTO GemBuyerEmails (EmailKey, BuyerID, AddedAt) VALUES (%s, %s, UTC_TIMESTAMP());",
                               (email_key(data["email"]), buyer_id))
            return buyer_id
        finally:
            cursor.close()


def _claim_email(cursor, email: str, buyer_id: int | None) -> None:
    key = email_key(email)
    if not key:
        return
    cursor.execute("""
        SELECT b.BuyerID, b.BuyerName FROM GemBuyerEmails e JOIN GemBuyers b ON b.BuyerID = e.BuyerID
        WHERE e.EmailKey = %s FOR UPDATE;
    """, (key,))
    row = cursor.fetchone()
    if row is None:
        return
    owner_id, owner_name = (row["BuyerID"], row["BuyerName"]) if isinstance(row, dict) else row
    if owner_id != buyer_id:
        raise BuyerError(f"{email} already belongs to the buyer {owner_name}. If they are the same office, "
                         "ask an Admin to merge the two buyers.")


def update_buyer(buyer_id: int, data: dict[str, Any], expected_updated_at: str, user_id: int) -> bool:
    """Save an edited buyer. Returns False when nothing changed."""

    values = _values(data)
    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT * FROM GemBuyers WHERE BuyerID = %s FOR UPDATE;", (buyer_id,))
            current = cursor.fetchone()
            if current is None:
                raise BuyerError("That buyer no longer exists.")
            if str(current["UpdatedAt"]) != expected_updated_at:
                raise BuyerChangedError
            if all((current[column] or None) == (value or None) for column, value in values.items()):
                return False
            _claim_email(cursor, data["email"], buyer_id)
            cursor.execute(f"""
                UPDATE GemBuyers SET {", ".join(f"{column} = %s" for column in values)},
                    UpdatedBy = %s, UpdatedAt = UTC_TIMESTAMP()
                WHERE BuyerID = %s;
            """, (*values.values(), user_id, buyer_id))
            if data["email"]:
                cursor.execute("INSERT IGNORE INTO GemBuyerEmails (EmailKey, BuyerID, AddedAt) "
                               "VALUES (%s, %s, UTC_TIMESTAMP());", (email_key(data["email"]), buyer_id))
            return True
        finally:
            cursor.close()


def forget_email(buyer_id: int, key: str) -> bool:
    """Stop matching new orders to this buyer by an old email. The current email cannot be forgotten."""

    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT Email FROM GemBuyers WHERE BuyerID = %s FOR UPDATE;", (buyer_id,))
            buyer = cursor.fetchone()
            if buyer is None:
                return False
            if email_key(buyer["Email"]) == key:
                raise BuyerError("This is the buyer's current email. Change the email on the buyer first.")
            cursor.execute("DELETE FROM GemBuyerEmails WHERE BuyerID = %s AND EmailKey = %s;", (buyer_id, key))
            return cursor.rowcount > 0
        finally:
            cursor.close()


def merge_buyers(keep_id: int, merge_id: int, user_id: int, ip: str | None) -> int:
    """
    Move every order and email of buyer `merge_id` to `keep_id`, add its
    notes and fill keep's empty fields from it, then delete it. Each moved
    order gets an activity line. Returns the number of orders moved.
    """

    if keep_id == merge_id:
        raise BuyerError("Pick a different buyer to merge.")
    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT * FROM GemBuyers WHERE BuyerID IN (%s, %s) ORDER BY BuyerID FOR UPDATE;",
                           (keep_id, merge_id))
            rows = {row["BuyerID"]: row for row in cursor.fetchall()}
            if keep_id not in rows or merge_id not in rows:
                raise BuyerError("One of these buyers no longer exists.")
            keep, other = rows[keep_id], rows[merge_id]

            fill = {column: other[column] for _, (column, _, _) in BUYER_FIELDS.items()
                    if column not in ("BuyerName", "Notes") and other[column] and not keep[column]}
            notes = [text for text in (keep["Notes"], other["Notes"]) if text]
            if other["Notes"]:
                fill["Notes"] = "\n\n".join(notes)[:2000]
            if fill:
                cursor.execute(f"UPDATE GemBuyers SET {', '.join(f'{column} = %s' for column in fill)} "
                               "WHERE BuyerID = %s;", (*fill.values(), keep_id))
            cursor.execute("UPDATE GemBuyers SET UpdatedBy = %s, UpdatedAt = UTC_TIMESTAMP() WHERE BuyerID = %s;",
                           (user_id, keep_id))

            cursor.execute("SELECT GemOrderID FROM GemOrders WHERE BuyerID = %s FOR UPDATE;", (merge_id,))
            order_ids = [row["GemOrderID"] for row in cursor.fetchall()]
            cursor.execute("UPDATE GemOrders SET BuyerID = %s WHERE BuyerID = %s;", (keep_id, merge_id))
            detail = f"Buyer: {other['BuyerName']} → {keep['BuyerName']} (buyers merged)"
            for order_id in order_ids:
                cursor.execute("""
                    INSERT INTO GemOrderActivity (GemOrderID, ActivityType, Detail, UserID, IPAddress, CreatedAt)
                    VALUES (%s, 'edited', %s, %s, %s, UTC_TIMESTAMP());
                """, (order_id, detail, user_id, (ip or "")[:45] or None))
            cursor.execute("UPDATE GemBuyerEmails SET BuyerID = %s WHERE BuyerID = %s;", (keep_id, merge_id))
            cursor.execute("DELETE FROM GemBuyers WHERE BuyerID = %s;", (merge_id,))
            return len(order_ids)
        finally:
            cursor.close()


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _build_filters(filters: dict[str, Any]) -> tuple[str, list[Any]]:
    clauses, params = ["1=1"], []
    search = filters.get("search", "")
    if search:
        like = f"%{_escape_like(search)}%"
        columns = ("b.BuyerName", "b.Designation", "b.Organisation", "b.Ministry", "b.Department",
                   "b.OfficeZone", "b.Email", "b.Phone", "b.GSTIN", "b.Address")
        clauses.append("(" + " OR ".join(f"{column} LIKE %s" for column in columns)
                       + " OR EXISTS (SELECT 1 FROM GemBuyerEmails e WHERE e.BuyerID = b.BuyerID AND e.EmailKey LIKE %s)"
                       + " OR EXISTS (SELECT 1 FROM GemOrders o WHERE o.BuyerID = b.BuyerID AND o.OrderNumber LIKE %s))")
        params += [like] * (len(columns) + 2)
    if filters.get("state"):
        clauses.append("b.BuyerState = %s")
        params.append(filters["state"])
    return " AND ".join(clauses), params


def _closed_statuses() -> tuple[str, ...]:
    from services.gem_order_service import CLOSED  # imported here: gem_order_service imports this module
    return CLOSED


def _stats_sql() -> tuple[str, list[Any]]:
    closed = _closed_statuses()
    sql = f"""
        (SELECT COUNT(*) FROM GemOrders o WHERE o.BuyerID = b.BuyerID) AS OrderCount,
        (SELECT COUNT(*) FROM GemOrders o WHERE o.BuyerID = b.BuyerID
           AND o.Status NOT IN ({", ".join(["%s"] * len(closed))})) AS OpenCount,
        (SELECT MAX(o.OrderDate) FROM GemOrders o WHERE o.BuyerID = b.BuyerID) AS LastOrderDate,
        (SELECT MIN(o.OrderDate) FROM GemOrders o WHERE o.BuyerID = b.BuyerID) AS FirstOrderDate,
        (SELECT COALESCE(SUM(i.Quantity * i.UnitPrice), 0) FROM GemOrderItems i
           JOIN GemOrders o ON o.GemOrderID = i.GemOrderID
          WHERE o.BuyerID = b.BuyerID AND o.Status <> %s) AS TotalValue
    """
    from services.gem_order_service import CANCELLED
    return sql, [*closed, CANCELLED]


def get_buyer_count(filters: dict[str, Any]) -> int:
    where, params = _build_filters(filters)
    return fetch_one(f"SELECT COUNT(*) AS total FROM GemBuyers b WHERE {where};", tuple(params))["total"]


def get_buyers(filters: dict[str, Any], page: int, per_page: int) -> list[dict[str, Any]]:
    where, params = _build_filters(filters)
    stats, stats_params = _stats_sql()
    order_by = SORTS.get(filters.get("sort"), SORTS["recent"])
    buyers = fetch_all(f"""
        SELECT * FROM (
            SELECT b.BuyerID, b.BuyerName, b.Designation, b.Organisation, b.Department, b.OfficeZone,
                   b.Email, b.Phone, b.BuyerState, {stats}
            FROM GemBuyers b WHERE {where}
        ) b
        ORDER BY {order_by}
        LIMIT %s OFFSET %s;
    """, (*stats_params, *params, per_page, (page - 1) * per_page))
    for buyer in buyers:
        buyer["StateName"] = gst_service.state_name(buyer["BuyerState"]) if buyer["BuyerState"] else ""
    return buyers


def get_buyer(buyer_id: int, today: date | None = None) -> dict[str, Any] | None:
    """One buyer with its emails, totals, orders, products bought and delivery points."""

    from services.gem_order_service import _PERSON, due_state  # see _closed_statuses

    stats, stats_params = _stats_sql()
    buyer = fetch_one(f"""
        SELECT b.*, {stats}, {_PERSON.format('b.UpdatedBy')} AS UpdatedName
        FROM GemBuyers b WHERE b.BuyerID = %s;
    """, (*stats_params, buyer_id))
    if buyer is None:
        return None
    today = today or date.today()
    buyer["StateName"] = gst_service.state_name(buyer["BuyerState"]) if buyer["BuyerState"] else ""
    current = email_key(buyer["Email"])
    buyer["emails"] = fetch_all("SELECT EmailKey, AddedAt FROM GemBuyerEmails WHERE BuyerID = %s ORDER BY AddedAt, EmailKey;",
                                (buyer_id,))
    for row in buyer["emails"]:
        row["current"] = row["EmailKey"] == current
    buyer["orders"] = fetch_all("""
        SELECT o.GemOrderID, o.OrderNumber, o.OrderDate, o.DeliveryDueDate, o.Status, o.BuyerName, o.BuyerEmail,
               (SELECT COALESCE(SUM(i.Quantity * i.UnitPrice), 0) FROM GemOrderItems i
                 WHERE i.GemOrderID = o.GemOrderID) AS OrderValue
        FROM GemOrders o WHERE o.BuyerID = %s
        ORDER BY o.OrderDate DESC, o.GemOrderID DESC;
    """, (buyer_id,))
    for order in buyer["orders"]:
        order["due"] = due_state(order, today)
    buyer["products"] = fetch_all("""
        SELECT COALESCE(p.product_name, i.ProductName) AS ProductName, COALESCE(p.brand, i.Brand) AS Brand,
               i.ProductID, SUM(i.Quantity) AS Quantity, COUNT(DISTINCT i.GemOrderID) AS Orders,
               MAX(o.OrderDate) AS LastOrdered
        FROM GemOrderItems i
        JOIN GemOrders o ON o.GemOrderID = i.GemOrderID
        LEFT JOIN Catalog p ON p.id = i.ProductID
        WHERE o.BuyerID = %s AND o.Status <> %s
        GROUP BY i.ProductID, CASE WHEN i.ProductID IS NULL THEN LOWER(i.ProductName) END,
                 COALESCE(p.product_name, i.ProductName), COALESCE(p.brand, i.Brand)
        ORDER BY Quantity DESC, ProductName
        LIMIT 50;
    """, (buyer_id, stats_params[-1]))
    buyer["delivery_points"] = fetch_all("""
        SELECT c.ConsigneeName, c.City, c.District, c.ConsigneeState, c.PINCode,
               COUNT(DISTINCT c.GemOrderID) AS Orders, MAX(o.OrderDate) AS LastOrdered
        FROM GemOrderConsignees c JOIN GemOrders o ON o.GemOrderID = c.GemOrderID
        WHERE o.BuyerID = %s
        GROUP BY c.ConsigneeName, c.City, c.District, c.ConsigneeState, c.PINCode
        ORDER BY LastOrdered DESC, c.ConsigneeName
        LIMIT 50;
    """, (buyer_id,))
    for point in buyer["delivery_points"]:
        point["StateName"] = gst_service.state_name(point["ConsigneeState"])
    return buyer


def buyer_to_form(buyer: dict[str, Any]) -> dict[str, Any]:
    return {name: buyer[column] or "" for name, (column, _, _) in BUYER_FIELDS.items()}
