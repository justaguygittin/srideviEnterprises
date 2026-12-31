"""
=========================================================
Project : Sridevi Enterprises
File    : gem_order_service.py
Purpose : GeM orders (GeM module stage 1): validation, listing, details,
          status changes, notes and the append-only activity history.

          Orders are entered by hand. There is no official GeM API access
          yet, and the client has ruled out scraping or automated logins,
          so nothing here talks to the GeM portal.

          Statuses: every status belongs to an area (see
          gem_access_service.AREAS). Moving an order INTO a status needs
          that area. Completing, cancelling and reopening are Admin only.
          Completed and cancelled orders are read-only until an Admin
          reopens them; notes can still be added.

          Every write records one GemOrderActivity row in the same
          transaction, so the history can never miss a change.

Author  : Srikar
=========================================================
"""

import logging
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import mysql.connector
from mysql.connector import errorcode

from database.db import fetch_all, fetch_one, transaction
from services import gem_buyer_service, gem_stock_service, gst_service
from services.gem_access_service import get_assignable_users
from services.product_service import (  # noqa: F401  (catalog_reference/get_catalog_choices are used via this module too)
    CATALOG_REF as _CATALOG_REF,
    catalog_reference,
    get_catalog_choices,
    parse_gst_percent,
    parse_price,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Statuses
# ---------------------------------------------------------------------------

# The normal path, in order. (status, area needed to move an order into it)
FLOW = (
    ("New Order", "orders"),
    ("Under Verification", "orders"),
    ("Order Confirmed", "orders"),
    ("Procurement Pending", "purchase"),
    ("Procurement in Progress", "purchase"),
    ("Material Ready", "purchase"),
    ("Quality/Specification Verification", "purchase"),
    ("Dispatch Pending", "logistics"),
    ("Dispatched", "logistics"),
    ("In Transit", "logistics"),
    ("Delivered", "logistics"),
    ("Installation Pending", "service"),
    ("Installation Completed", "service"),
    ("Buyer Acceptance Pending", "service"),
    ("Buyer Accepted", "service"),
    ("Invoice Pending", "accounts"),
    ("Invoice Submitted", "accounts"),
    ("Payment Pending", "accounts"),
    ("Partially Paid", "accounts"),
    ("Payment Received", "accounts"),
    ("Completed / Closed", "admin"),
)
# Off the normal path. Moving into any of these always needs a reason.
EXCEPTIONS = (
    ("On Hold", "orders"),
    ("Dispute / Issue", "orders"),
    ("Returned / Rejected", "logistics"),
    ("Cancelled", "admin"),
)
STATUSES = FLOW + EXCEPTIONS
STATUS_AREA = dict(STATUSES)
STATUS_NAMES = tuple(name for name, _ in STATUSES)
_FLOW_INDEX = {name: index for index, (name, _) in enumerate(FLOW)}

FIRST_STATUS = "New Order"
COMPLETED = "Completed / Closed"
CANCELLED = "Cancelled"
CLOSED = (COMPLETED, CANCELLED)
# An order in one of these has been delivered (or is closed / returned), so
# it can no longer be late for delivery.
_NOT_DUE = tuple(name for name, _ in FLOW[_FLOW_INDEX["Delivered"]:]) + ("Returned / Rejected", CANCELLED)
# Orders in these still need their goods, so they can hold reserved stock
# (gem_stock_service). Moving an order to any other status releases it:
# from "Dispatched" on the goods have left (stock out comes with the
# dispatch stage); Returned / Rejected, Completed and Cancelled are done.
NEEDS_STOCK = tuple(name for name, _ in FLOW[:_FLOW_INDEX["Dispatched"]]) + ("On Hold", "Dispute / Issue")

AREA_LABELS = {
    "orders": "Orders", "purchase": "Purchase", "logistics": "Logistics",
    "service": "Service", "accounts": "Accounts", "admin": "Admin",
}

BID_TYPES = ("Bid", "Reverse Auction", "Direct Purchase", "L1 Purchase", "Other")

# ---------------------------------------------------------------------------
# Form fields
# ---------------------------------------------------------------------------

# form field -> (column, label, maximum length)
ORDER_FIELDS = {
    "order_number": ("OrderNumber", "GeM order number", 60),
    "contract_number": ("ContractNumber", "Contract number", 60),
    "bid_number": ("BidNumber", "Bid number", 60),
    "bid_type": ("BidType", "How it was won", 30),
    "buyer_name": ("BuyerName", "Buyer name", 150),
    "buyer_designation": ("BuyerDesignation", "Buyer designation", 100),
    "buyer_organisation": ("BuyerOrganisation", "Organisation / department / ministry", 255),
    "buyer_gem_user_id": ("BuyerGemUserID", "Buyer GeM user ID", 100),
    "buyer_phone": ("BuyerPhone", "Buyer phone", 20),
    "buyer_email": ("BuyerEmail", "Buyer email", 100),
    "buyer_gstin": ("BuyerGSTIN", "Buyer GSTIN", 15),
    # Printed on GeM contracts (migration 026); optional for hand-entered orders.
    "buyer_org_type": ("BuyerOrgType", "Organisation type", 100),
    "buyer_ministry": ("BuyerMinistry", "Ministry", 255),
    "buyer_department": ("BuyerDepartment", "Department", 255),
    "buyer_office_zone": ("BuyerOfficeZone", "Office zone", 255),
    "buyer_address": ("BuyerAddress", "Buyer address", 500),
    "paying_role": ("PayingRole", "Paying authority role", 50),
    "paying_mode": ("PayingMode", "Payment mode", 50),
    "paying_designation": ("PayingDesignation", "Paying authority designation", 150),
    "paying_email": ("PayingEmail", "Paying authority email", 100),
    "paying_gstin": ("PayingGSTIN", "Paying authority GSTIN", 15),
    "paying_address": ("PayingAddress", "Paying authority address", 500),
}
SOURCES = ("Manual", "Contract PDF")
_DATE_FIELDS = {"order_date": ("OrderDate", "Order date"), "delivery_due_date": ("DeliveryDueDate", "Delivery due date")}

CONSIGNEE_FIELDS = {
    "name": ("ConsigneeName", "Consignee name", 150),
    "contact_person": ("ContactPerson", "Contact person", 100),
    "phone": ("Phone", "Phone", 20),
    "email": ("Email", "Email", 100),
    "address": ("Address", "Address", 500),
    "city": ("City", "City", 100),
    "district": ("District", "District", 100),
    "state": ("ConsigneeState", "State", 2),
    "pin": ("PINCode", "PIN code", 6),
    "gstin": ("GSTIN", "GSTIN", 15),
    "installation_location": ("InstallationLocation", "Installation location", 255),
}
ITEM_TEXT_FIELDS = {
    "gem_catalogue_id": ("GemCatalogueID", "GeM catalogue ID", 60),
    "product_name": ("ProductName", "Product name", 255),
    "brand": ("Brand", "Brand / OEM", 255),
    "model": ("Model", "Model / part number", 255),
    "warranty": ("Warranty", "Warranty", 100),
    "unit": ("Unit", "Unit", 30),
}
_ITEM_DATE_FIELDS = {"delivery_start": ("DeliveryStart", "Delivery start"),
                     "delivery_by": ("DeliveryBy", "Deliver by")}

MAX_ROWS = 100
_ROW_KEY = re.compile(r"^(consignee|item)-(\d{1,3})-([a-z_]+)$")
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_PATTERN = re.compile(r"^\+?\d{7,15}$")
_PIN_PATTERN = re.compile(r"^[1-9]\d{5}$")
_QUANTITY_PATTERN = re.compile(r"^\d{1,7}$")


class DuplicateOrderError(Exception):
    """Another GeM order already has this order number."""


class OrderChangedError(Exception):
    """The order was changed by someone else since the page was loaded."""


class StatusChangeError(Exception):
    """A status change that is not allowed; the message is shown to the user."""


def _clean_phone(value: str) -> str:
    phone = re.sub(r"[\s\-().]", "", value or "")
    match = re.fullmatch(r"\+?91(\d{10})", phone)
    return match.group(1) if match else phone


def _parse_date(raw: str) -> date | None:
    try:
        return datetime.strptime((raw or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def _rows(form: Any, kind: str) -> list[tuple[int, dict[str, str]]]:
    """Group submitted '<kind>-<n>-<field>' values by n, in n order, skipping blank rows."""

    grouped: dict[int, dict[str, str]] = {}
    for key in form.keys():
        match = _ROW_KEY.match(key)
        if match and match.group(1) == kind:
            grouped.setdefault(int(match.group(2)), {})[match.group(3)] = (form.get(key) or "").strip()
    return [(number, values) for number, values in sorted(grouped.items())
            if any(value for field, value in values.items() if field not in ("consignee", "installation_required"))]


def validate_order(form: Any) -> tuple[dict[str, Any], dict[str, str]]:
    """
    Return (cleaned order, errors). Errors use the keys the form uses:
    'buyer_name', 'consignee-2-state', 'item-1-quantity', and 'consignees' /
    'items' for problems with the lists as a whole.

    Rows are renumbered 1..n in the order submitted; an item's consignee is
    returned as that consignee's new position.
    """

    data: dict[str, Any] = {name: (form.get(name) or "").strip() for name in ORDER_FIELDS}
    errors: dict[str, str] = {}

    data["buyer_phone"] = _clean_phone(data["buyer_phone"])
    data["buyer_gstin"] = re.sub(r"\s", "", data["buyer_gstin"]).upper()
    data["paying_gstin"] = re.sub(r"\s", "", data["paying_gstin"]).upper()
    data["order_number"] = re.sub(r"\s+", "", data["order_number"]).upper()

    for name, message in (("order_number", "Enter the GeM order number."), ("buyer_name", "Enter the buyer's name.")):
        if not data[name]:
            errors[name] = message
    if data["bid_type"] and data["bid_type"] not in BID_TYPES:
        errors["bid_type"] = "Choose how the order was won."
    if data["buyer_phone"] and not _PHONE_PATTERN.match(data["buyer_phone"]):
        errors["buyer_phone"] = "Enter a valid phone number, 7 to 15 digits."
    if data["buyer_email"] and not _EMAIL_PATTERN.match(data["buyer_email"]):
        errors["buyer_email"] = "Enter a valid email address."
    if data["buyer_gstin"] and not gst_service.is_valid_gstin(data["buyer_gstin"]):
        errors["buyer_gstin"] = "Enter a valid 15-character GSTIN, or leave it empty."
    if data["paying_email"] and not _EMAIL_PATTERN.match(data["paying_email"]):
        errors["paying_email"] = "Enter a valid email address."
    if data["paying_gstin"] and not gst_service.is_valid_gstin(data["paying_gstin"]):
        errors["paying_gstin"] = "Enter a valid 15-character GSTIN, or leave it empty."
    for name, (_, label, maximum) in ORDER_FIELDS.items():
        if name not in errors and len(data[name]) > maximum:
            errors[name] = f"{label} must be {maximum} characters or fewer."

    for name, (_, label) in _DATE_FIELDS.items():
        raw = (form.get(name) or "").strip()
        data[name] = raw
        data[name + "_value"] = _parse_date(raw) if raw else None
        if raw and data[name + "_value"] is None:
            errors[name] = f"Enter the {label.lower()} as a date."
    if not data["order_date"]:
        errors["order_date"] = "Enter the order date."
    if (data["order_date_value"] and data["delivery_due_date_value"]
            and data["delivery_due_date_value"] < data["order_date_value"]):
        errors["delivery_due_date"] = "The delivery due date cannot be before the order date."

    assigned = (form.get("assigned_to") or "").strip()
    data["assigned_to"] = None
    if assigned:
        allowed = {str(user["UserID"]): user["UserID"] for user in get_assignable_users()}
        if assigned in allowed:
            data["assigned_to"] = allowed[assigned]
        else:
            errors["assigned_to"] = "Choose someone who has GeM access."

    # Buyers register: a picked buyer, or empty to match by email / GSTIN
    # (a new buyer is created from these details when there is no match).
    data["buyer_ref"] = (form.get("buyer_ref") or "").strip()
    data["buyer_id"] = None
    if data["buyer_ref"]:
        buyer_id = gem_buyer_service.parse_reference(data["buyer_ref"])
        if buyer_id is None or gem_buyer_service.get_buyer_brief(buyer_id) is None:
            errors["buyer_ref"] = "Pick a buyer from the list, or leave it empty to match by email."
        else:
            data["buyer_id"] = buyer_id

    data["consignees"], positions = _validate_consignees(form, errors)
    data["items"] = _validate_items(form, positions, len(data["consignees"]), errors)
    return data, errors


def _validate_consignees(form: Any, errors: dict[str, str]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    consignees: list[dict[str, Any]] = []
    positions: dict[str, int] = {}  # submitted row number -> new position
    rows = _rows(form, "consignee")
    if len(rows) > MAX_ROWS:
        errors["consignees"] = f"An order can have at most {MAX_ROWS} consignees."
        rows = rows[:MAX_ROWS]

    for position, (number, raw) in enumerate(rows, start=1):
        positions[str(number)] = position
        row = {name: raw.get(name, "") for name in CONSIGNEE_FIELDS}
        row["phone"] = _clean_phone(row["phone"])
        row["gstin"] = re.sub(r"\s", "", row["gstin"]).upper()
        row["pin"] = re.sub(r"\s", "", row["pin"])
        key = f"consignee-{position}-"
        if not row["name"]:
            errors[key + "name"] = "Enter the consignee's name."
        if not row["address"]:
            errors[key + "address"] = "Enter the delivery address."
        if row["state"] not in gst_service.STATE_NAMES:
            errors[key + "state"] = "Choose the state."
        if row["phone"] and not _PHONE_PATTERN.match(row["phone"]):
            errors[key + "phone"] = "Enter a valid phone number, 7 to 15 digits."
        if row["email"] and not _EMAIL_PATTERN.match(row["email"]):
            errors[key + "email"] = "Enter a valid email address."
        if row["pin"] and not _PIN_PATTERN.match(row["pin"]):
            errors[key + "pin"] = "Enter a 6-digit PIN code."
        if row["gstin"] and not gst_service.is_valid_gstin(row["gstin"]):
            errors[key + "gstin"] = "Enter a valid 15-character GSTIN, or leave it empty."
        for name, (_, label, maximum) in CONSIGNEE_FIELDS.items():
            if key + name not in errors and len(row[name]) > maximum:
                errors[key + name] = f"{label} must be {maximum} characters or fewer."
        consignees.append(row)

    if not consignees:
        errors["consignees"] = "Add at least one consignee (where the goods go)."
    return consignees, positions


def _validate_items(form: Any, positions: dict[str, int], consignee_count: int,
                    errors: dict[str, str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    rows = _rows(form, "item")
    if len(rows) > MAX_ROWS:
        errors["items"] = f"An order can have at most {MAX_ROWS} products."
        rows = rows[:MAX_ROWS]
    catalog: dict[int, dict[str, Any]] | None = None

    for position, (_, raw) in enumerate(rows, start=1):
        key = f"item-{position}-"
        row: dict[str, Any] = {name: raw.get(name, "") for name in ITEM_TEXT_FIELDS}
        row.update({
            "catalog": raw.get("catalog", ""),
            "quantity": raw.get("quantity", "").replace(",", ""),
            "unit_price": raw.get("unit_price", ""),
            "gst_percent": raw.get("gst_percent", ""),
            "installation_required": raw.get("installation_required") == "1",
            "product_id": None,
            "mrp": raw.get("mrp", ""),
            "mrp_value": None,
        })
        if row["mrp"]:
            mrp, problem = parse_price(row["mrp"], allow_zero=False)
            if problem:
                errors[key + "mrp"] = problem
            else:
                row["mrp_value"] = mrp
        for name, (_, label) in _ITEM_DATE_FIELDS.items():
            row[name] = raw.get(name, "")
            row[name + "_value"] = _parse_date(row[name]) if row[name] else None
            if row[name] and row[name + "_value"] is None:
                errors[key + name] = f"Enter the {label.lower()} date as a date."
        if (row["delivery_start_value"] and row["delivery_by_value"]
                and row["delivery_by_value"] < row["delivery_start_value"]):
            errors[key + "delivery_by"] = "The deliver-by date cannot be before the delivery start."

        if row["catalog"]:
            match = _CATALOG_REF.search(row["catalog"])
            if catalog is None:
                catalog = {product["id"]: product for product in get_catalog_choices()}
            product = catalog.get(int(match.group(1))) if match else None
            if product is None:
                errors[key + "catalog"] = "Pick a product from the list, or clear this box."
            else:
                row["product_id"] = product["id"]
                row["catalog"] = product["reference"]

        if not row["product_name"]:
            errors[key + "product_name"] = "Enter the product name as it appears on the GeM order."
        if not _QUANTITY_PATTERN.match(row["quantity"]) or int(row["quantity"]) == 0:
            errors[key + "quantity"] = "Enter a whole number of units, 1 or more."
        price, problem = parse_price(row["unit_price"], allow_zero=False)
        if problem:
            errors[key + "unit_price"] = problem
        elif price >= Decimal("10000000000"):
            errors[key + "unit_price"] = "That unit price is too large."
        row["unit_price_value"] = price
        gst, problem = parse_gst_percent(row["gst_percent"])
        if problem:
            errors[key + "gst_percent"] = problem
        row["gst_percent_value"] = gst

        chosen = raw.get("consignee", "")
        if consignee_count == 1:
            row["consignee"] = 1
        elif chosen in positions:
            row["consignee"] = positions[chosen]
        else:
            row["consignee"] = None
            if consignee_count:
                errors[key + "consignee"] = "Choose where this product goes."

        for name, (_, label, maximum) in ITEM_TEXT_FIELDS.items():
            if key + name not in errors and len(row[name]) > maximum:
                errors[key + name] = f"{label} must be {maximum} characters or fewer."
        items.append(row)

    if not items:
        errors["items"] = "Add at least one product."
    return items


def find_duplicate(order_number: str, exclude_id: int | None = None) -> dict[str, Any] | None:
    return fetch_one(
        "SELECT GemOrderID, OrderNumber FROM GemOrders WHERE OrderNumber = %s AND GemOrderID <> %s LIMIT 1;",
        (order_number, exclude_id or 0),
    )


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------

def _log(cursor, order_id: int, activity: str, user_id: int, ip: str | None, *, old_status=None,
         new_status=None, detail: str | None = None, reason: str | None = None) -> None:
    cursor.execute("""
        INSERT INTO GemOrderActivity
            (GemOrderID, ActivityType, OldStatus, NewStatus, Detail, Reason, UserID, IPAddress, CreatedAt)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, UTC_TIMESTAMP());
    """, (order_id, activity, old_status, new_status, detail, reason or None, user_id, (ip or "")[:45] or None))


def _order_values(data: dict[str, Any]) -> dict[str, Any]:
    values = {column: data[name] or None for name, (column, _, _) in ORDER_FIELDS.items()}
    values["OrderDate"] = data["order_date_value"]
    values["DeliveryDueDate"] = data["delivery_due_date_value"]
    values["AssignedTo"] = data["assigned_to"]
    return values


def _insert_lines(cursor, order_id: int, data: dict[str, Any]) -> None:
    consignee_ids: dict[int, int] = {}
    for position, row in enumerate(data["consignees"], start=1):
        values = {column: row[name] or None for name, (column, _, _) in CONSIGNEE_FIELDS.items()}
        cursor.execute(f"""
            INSERT INTO GemOrderConsignees (GemOrderID, Position, {", ".join(values)})
            VALUES (%s, %s, {", ".join(["%s"] * len(values))});
        """, (order_id, position, *values.values()))
        consignee_ids[position] = cursor.lastrowid

    for position, row in enumerate(data["items"], start=1):
        text = {column: row[name] or None for name, (column, _, _) in ITEM_TEXT_FIELDS.items()}
        cursor.execute(f"""
            INSERT INTO GemOrderItems
                (GemOrderID, ConsigneeID, Position, ProductID, {", ".join(text)},
                 Quantity, UnitPrice, MRP, GSTPercent, InstallationRequired, DeliveryStart, DeliveryBy)
            VALUES (%s, %s, %s, %s, {", ".join(["%s"] * len(text))}, %s, %s, %s, %s, %s, %s, %s);
        """, (order_id, consignee_ids[row["consignee"]], position, row["product_id"], *text.values(),
              int(row["quantity"]), row["unit_price_value"], row["mrp_value"], row["gst_percent_value"],
              1 if row["installation_required"] else 0, row["delivery_start_value"], row["delivery_by_value"]))


def _remember_product_links(cursor, items: list[dict[str, Any]], user_id: int) -> None:
    """Remember which Sridevi product each GeM catalogue id is, for the next contract."""

    for row in items:
        if row["product_id"] and row["gem_catalogue_id"]:
            cursor.execute("""
                INSERT INTO GemProductLinks (GemCatalogueID, ProductID, UpdatedBy, UpdatedAt)
                VALUES (%s, %s, %s, UTC_TIMESTAMP())
                ON DUPLICATE KEY UPDATE ProductID = VALUES(ProductID), UpdatedBy = VALUES(UpdatedBy),
                                        UpdatedAt = VALUES(UpdatedAt);
            """, (row["gem_catalogue_id"], row["product_id"], user_id))


def _first_state(data: dict[str, Any]) -> str | None:
    return data["consignees"][0]["state"] if data["consignees"] else None


def _execute_order_write(cursor, query: str, params) -> None:
    try:
        cursor.execute(query, params)
    except mysql.connector.IntegrityError as error:
        # find_duplicate() normally catches this first; this covers two
        # people entering the same order number at the same moment.
        if error.errno == errorcode.ER_DUP_ENTRY:
            raise DuplicateOrderError from error
        raise


def create_order(data: dict[str, Any], user_id: int, ip: str | None, source: str = "Manual",
                 document: dict[str, Any] | None = None) -> int:
    """
    Insert an order with its consignees and items; return its GemOrderID.
    `document` (from gem_contract_service) records the contract PDF the
    order was read from, in the same transaction.
    """

    if source not in SOURCES:
        raise ValueError(f"Unknown order source {source!r}")
    values = _order_values(data)
    with transaction() as conn:
        cursor = conn.cursor()
        try:
            values["BuyerID"] = gem_buyer_service.attach(
                cursor, gem_buyer_service.resolve(cursor, data), values, _first_state(data), user_id
            )
            _execute_order_write(cursor, f"""
                INSERT INTO GemOrders ({", ".join(values)}, Status, Source, CreatedBy, CreatedAt, UpdatedBy, UpdatedAt)
                VALUES ({", ".join(["%s"] * len(values))}, %s, %s, %s, UTC_TIMESTAMP(), %s, UTC_TIMESTAMP());
            """, (*values.values(), FIRST_STATUS, source, user_id, user_id))
            order_id = cursor.lastrowid
            _insert_lines(cursor, order_id, data)
            _remember_product_links(cursor, data["items"], user_id)
            detail = f"{len(data['consignees'])} consignee(s), {len(data['items'])} product line(s)"
            if document:
                cursor.execute("""
                    INSERT INTO GemOrderDocuments
                        (GemOrderID, DocType, OriginalName, StoredName, SizeBytes, SHA256, UploadedBy, UploadedAt)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, UTC_TIMESTAMP());
                """, (order_id, document["doc_type"], document["original_name"], document["stored_name"],
                      document["size"], document["sha256"], user_id))
                detail += f"; read from {document['original_name']}"
            _log(cursor, order_id, "created", user_id, ip, new_status=FIRST_STATUS, detail=detail)
            return order_id
        finally:
            cursor.close()


def _display(value: Any) -> str:
    if value is None or value == "":
        return "(empty)"
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    return str(value)


def _signature_value(value: Any) -> str:
    # 1180 typed and 1180.00 stored are the same price.
    if isinstance(value, Decimal):
        return str(gst_service.quantize(value))
    return str(value or "")


def _lines_signature(rows: list[dict[str, Any]], fields) -> list[tuple]:
    return [tuple(_signature_value(row.get(name)) for name in fields) for row in rows]


def update_order(order_id: int, data: dict[str, Any], expected_updated_at: str, user_id: int,
                 ip: str | None) -> bool:
    """
    Save an edited order. Consignees and items are replaced as a whole
    (nothing references them yet - a later stage that links invoices or
    dispatches to items must switch this to in-place updates). Stock
    reservations are per order and product, so they survive this; they
    are trimmed to what the edited order still needs.

    Refuses with OrderChangedError if someone saved the order after this
    form was opened (UpdatedAt no longer matches), and with
    StatusChangeError if the order is closed. Returns False when nothing
    changed.
    """

    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT * FROM GemOrders WHERE GemOrderID = %s FOR UPDATE;", (order_id,))
            current = cursor.fetchone()
            if current is None:
                raise StatusChangeError("That order no longer exists.")
            if current["Status"] in CLOSED:
                raise StatusChangeError("This order is closed. An admin must reopen it before it can be edited.")
            if str(current["UpdatedAt"]) != expected_updated_at:
                raise OrderChangedError

            values = _order_values(data)
            changes = []
            labels = {column: label for _, (column, label, _) in ORDER_FIELDS.items()}
            labels.update({column: label for _, (column, label) in _DATE_FIELDS.items()})
            labels["AssignedTo"] = "Assigned to"
            names = {user["UserID"]: user["DisplayName"] for user in get_assignable_users()}
            for column, new in values.items():
                old = current[column]
                if (old or None) != (new or None):
                    if column == "AssignedTo":
                        old, new = names.get(old, old), names.get(new, new)
                    changes.append(f"{labels[column]}: {_display(old)} → {_display(new)}")

            new_buyer = gem_buyer_service.resolve(cursor, data)
            if new_buyer is None or new_buyer != current["BuyerID"]:
                cursor.execute("SELECT BuyerID, BuyerName FROM GemBuyers WHERE BuyerID IN (%s, %s);",
                               (current["BuyerID"] or 0, new_buyer or 0))
                buyer_names = {row["BuyerID"]: row["BuyerName"] for row in cursor.fetchall()}
                changes.append(f"Buyer: {buyer_names.get(current['BuyerID'], '(none)')} → "
                               f"{buyer_names.get(new_buyer, 'new buyer from these details')}")

            cursor.execute("SELECT * FROM GemOrderConsignees WHERE GemOrderID = %s ORDER BY Position;", (order_id,))
            old_consignees = cursor.fetchall()
            cursor.execute("""
                SELECT i.*, c.Position AS ConsigneePosition
                FROM GemOrderItems i JOIN GemOrderConsignees c ON c.ConsigneeID = i.ConsigneeID
                WHERE i.GemOrderID = %s ORDER BY i.Position;
            """, (order_id,))
            old_items = cursor.fetchall()

            consignee_columns = [column for column, _, _ in CONSIGNEE_FIELDS.values()]
            old_c = _lines_signature(old_consignees, consignee_columns)
            new_c = _lines_signature([{column: row[name] for name, (column, _, _) in CONSIGNEE_FIELDS.items()}
                                      for row in data["consignees"]], consignee_columns)
            if old_c != new_c:
                changes.append(f"Consignees updated ({len(old_c)} → {len(new_c)})")

            item_fields = ("ProductID", "GemCatalogueID", "ProductName", "Brand", "Model", "Quantity",
                           "UnitPrice", "GSTPercent", "Warranty", "InstallationRequired", "ConsigneePosition",
                           "Unit", "MRP", "DeliveryStart", "DeliveryBy")
            old_i = _lines_signature(old_items, item_fields)
            new_i = _lines_signature([{
                "ProductID": row["product_id"], "GemCatalogueID": row["gem_catalogue_id"],
                "ProductName": row["product_name"], "Brand": row["brand"], "Model": row["model"],
                "Quantity": int(row["quantity"]), "UnitPrice": row["unit_price_value"],
                "GSTPercent": row["gst_percent_value"], "Warranty": row["warranty"],
                "InstallationRequired": 1 if row["installation_required"] else 0,
                "ConsigneePosition": row["consignee"], "Unit": row["unit"], "MRP": row["mrp_value"],
                "DeliveryStart": row["delivery_start_value"], "DeliveryBy": row["delivery_by_value"],
            } for row in data["items"]], item_fields)
            if old_i != new_i:
                changes.append(f"Products updated ({len(old_i)} → {len(new_i)} line(s))")

            if not changes:
                return False

            _execute_order_write(cursor, f"""
                UPDATE GemOrders SET {", ".join(f"{column} = %s" for column in values)},
                    UpdatedBy = %s, UpdatedAt = UTC_TIMESTAMP()
                WHERE GemOrderID = %s;
            """, (*values.values(), user_id, order_id))
            buyer_id = gem_buyer_service.attach(cursor, new_buyer, values, _first_state(data), user_id)
            if buyer_id != current["BuyerID"]:
                cursor.execute("UPDATE GemOrders SET BuyerID = %s WHERE GemOrderID = %s;", (buyer_id, order_id))
            if old_c != new_c or old_i != new_i:
                cursor.execute("DELETE FROM GemOrderItems WHERE GemOrderID = %s;", (order_id,))
                cursor.execute("DELETE FROM GemOrderConsignees WHERE GemOrderID = %s;", (order_id,))
                _insert_lines(cursor, order_id, data)
                _remember_product_links(cursor, data["items"], user_id)
                changes += gem_stock_service.trim_after_edit(cursor, order_id)
            _log(cursor, order_id, "edited", user_id, ip, detail="\n".join(changes))
            return True
        finally:
            cursor.close()


def allowed_statuses(current: str, access: dict[str, bool]) -> list[str]:
    """Statuses this user may move an order to from `current` (not reopening)."""

    if current in CLOSED:
        return []
    return [name for name, area in STATUSES if name != current and access.get(area)]


def reason_required(current: str, new: str) -> bool:
    """A reason is needed to go backwards on the normal path, or off it."""

    if new in (name for name, _ in EXCEPTIONS):
        return True
    return current in _FLOW_INDEX and new in _FLOW_INDEX and _FLOW_INDEX[new] < _FLOW_INDEX[current]


def change_status(order_id: int, expected_status: str, new_status: str, reason: str,
                  access: dict[str, bool], user_id: int, ip: str | None) -> list[str]:
    """
    Move an open order to another status, recording who, when and why.
    Leaving NEEDS_STOCK releases the order's reserved stock in the same
    transaction; returns the released lines (usually empty).
    """

    reason = (reason or "").strip()
    if new_status not in STATUS_AREA:
        raise StatusChangeError("Choose a status from the list.")
    if not access.get(STATUS_AREA[new_status]):
        area = AREA_LABELS[STATUS_AREA[new_status]]
        raise StatusChangeError(f'Only {"admins" if area == "Admin" else f"people with {area} access"} can set "{new_status}".')
    if len(reason) > 1000:
        raise StatusChangeError("The reason must be 1000 characters or fewer.")

    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT Status FROM GemOrders WHERE GemOrderID = %s FOR UPDATE;", (order_id,))
            row = cursor.fetchone()
            if row is None:
                raise StatusChangeError("That order no longer exists.")
            current = row["Status"]
            if current != expected_status:
                raise StatusChangeError(f'Someone else just changed this order to "{current}". Check it and try again.')
            if current in CLOSED:
                raise StatusChangeError("This order is closed. An admin must reopen it first.")
            if new_status == current:
                raise StatusChangeError(f'The order is already "{current}".')
            if reason_required(current, new_status) and not reason:
                raise StatusChangeError(f'Give a reason for moving this order to "{new_status}".')

            cursor.execute(
                "UPDATE GemOrders SET Status = %s, UpdatedBy = %s, UpdatedAt = UTC_TIMESTAMP() WHERE GemOrderID = %s;",
                (new_status, user_id, order_id),
            )
            _log(cursor, order_id, "status", user_id, ip, old_status=current, new_status=new_status, reason=reason)
            if new_status not in NEEDS_STOCK:
                return gem_stock_service.release_order(
                    order_id, user_id, ip, why=f'Released: the order moved to "{new_status}".', cursor=cursor
                )
            return []
        finally:
            cursor.close()


def reopen_order(order_id: int, new_status: str, reason: str, user_id: int, ip: str | None) -> None:
    """Admin only (checked by the route): reopen a completed or cancelled order."""

    reason = (reason or "").strip()
    if new_status not in _FLOW_INDEX or new_status == COMPLETED:
        raise StatusChangeError("Choose the step the order goes back to.")
    if not reason:
        raise StatusChangeError("Give a reason for reopening this order.")
    if len(reason) > 1000:
        raise StatusChangeError("The reason must be 1000 characters or fewer.")

    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT Status FROM GemOrders WHERE GemOrderID = %s FOR UPDATE;", (order_id,))
            row = cursor.fetchone()
            if row is None:
                raise StatusChangeError("That order no longer exists.")
            if row["Status"] not in CLOSED:
                raise StatusChangeError("Only completed or cancelled orders can be reopened.")
            cursor.execute(
                "UPDATE GemOrders SET Status = %s, UpdatedBy = %s, UpdatedAt = UTC_TIMESTAMP() WHERE GemOrderID = %s;",
                (new_status, user_id, order_id),
            )
            _log(cursor, order_id, "reopened", user_id, ip, old_status=row["Status"], new_status=new_status,
                 reason=reason)
        finally:
            cursor.close()


def add_note(order_id: int, body: str, user_id: int) -> str | None:
    """Add an internal note. Returns an error message, or None on success."""

    body = (body or "").strip()
    if not body:
        return "Write a note first."
    if len(body) > 2000:
        return "A note must be 2000 characters or fewer."
    with transaction() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT GemOrderID FROM GemOrders WHERE GemOrderID = %s;", (order_id,))
            if cursor.fetchone() is None:
                return "That order no longer exists."
            cursor.execute(
                "INSERT INTO GemOrderNotes (GemOrderID, Body, UserID, CreatedAt) VALUES (%s, %s, %s, UTC_TIMESTAMP());",
                (order_id, body, user_id),
            )
        finally:
            cursor.close()
    return None


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

_PERSON = "COALESCE((SELECT e.Name FROM Employees e WHERE e.UserID = {0} ORDER BY e.EmployeeID LIMIT 1), " \
          "(SELECT u.Username FROM Users u WHERE u.UserID = {0}))"


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _build_filters(filters: dict[str, Any], today: date) -> tuple[str, list[Any]]:
    clauses = ["1=1"]
    params: list[Any] = []

    search = filters.get("search", "")
    if search:
        like = f"%{_escape_like(search)}%"
        columns = ("o.OrderNumber", "o.ContractNumber", "o.BidNumber", "o.BuyerName", "o.BuyerOrganisation")
        clauses.append("(" + " OR ".join(f"{column} LIKE %s" for column in columns)
                       + " OR EXISTS (SELECT 1 FROM GemOrderConsignees c WHERE c.GemOrderID = o.GemOrderID"
                         " AND (c.ConsigneeName LIKE %s OR c.City LIKE %s))"
                       + " OR EXISTS (SELECT 1 FROM GemOrderItems i WHERE i.GemOrderID = o.GemOrderID"
                         " AND (i.ProductName LIKE %s OR i.Brand LIKE %s OR i.Model LIKE %s OR i.GemCatalogueID LIKE %s)))")
        params += [like] * (len(columns) + 6)

    status = filters.get("status", "")
    if status == "open":
        clauses.append(f"o.Status NOT IN ({', '.join(['%s'] * len(CLOSED))})")
        params += list(CLOSED)
    elif status in STATUS_AREA:
        clauses.append("o.Status = %s")
        params.append(status)

    if filters.get("assigned_to"):
        clauses.append("o.AssignedTo = %s")
        params.append(filters["assigned_to"])

    if filters.get("overdue"):
        clauses.append(f"o.DeliveryDueDate < %s AND o.Status NOT IN ({', '.join(['%s'] * len(_NOT_DUE))})")
        params += [today, *_NOT_DUE]

    return " AND ".join(clauses), params


def get_order_count(filters: dict[str, Any], today: date | None = None) -> int:
    where, params = _build_filters(filters, today or date.today())
    return fetch_one(f"SELECT COUNT(*) AS total FROM GemOrders o WHERE {where};", tuple(params))["total"]


def get_orders(filters: dict[str, Any], page: int, per_page: int, today: date | None = None) -> list[dict[str, Any]]:
    """One page of orders, newest order date first."""

    today = today or date.today()
    where, params = _build_filters(filters, today)
    orders = fetch_all(f"""
        SELECT o.GemOrderID, o.OrderNumber, o.ContractNumber, o.OrderDate, o.DeliveryDueDate, o.BuyerName,
               o.BuyerOrganisation, o.Status, {_PERSON.format('o.AssignedTo')} AS AssignedName,
               (SELECT COALESCE(SUM(i.Quantity * i.UnitPrice), 0) FROM GemOrderItems i
                 WHERE i.GemOrderID = o.GemOrderID) AS OrderValue,
               (SELECT COUNT(*) FROM GemOrderItems i WHERE i.GemOrderID = o.GemOrderID) AS ItemCount
        FROM GemOrders o
        WHERE {where}
        ORDER BY o.OrderDate DESC, o.GemOrderID DESC
        LIMIT %s OFFSET %s;
    """, (*params, per_page, (page - 1) * per_page))
    for order in orders:
        order["due"] = due_state(order, today)
    return orders


def due_state(order: dict[str, Any], today: date) -> str | None:
    """'overdue', 'soon' (within 7 days) or None."""

    due = order.get("DeliveryDueDate")
    if not due or order["Status"] in _NOT_DUE:
        return None
    if due < today:
        return "overdue"
    if (due - today).days <= 7:
        return "soon"
    return None


def get_order(order_id: int, today: date | None = None) -> dict[str, Any] | None:
    """One order with consignees, priced items, totals, activity and notes."""

    today = today or date.today()
    order = fetch_one(f"""
        SELECT o.*, {_PERSON.format('o.AssignedTo')} AS AssignedName,
               {_PERSON.format('o.CreatedBy')} AS CreatedName
        FROM GemOrders o WHERE o.GemOrderID = %s;
    """, (order_id,))
    if order is None:
        return None

    order["due"] = due_state(order, today)
    order["closed"] = order["Status"] in CLOSED
    order["buyer"] = gem_buyer_service.get_buyer_brief(order["BuyerID"]) if order["BuyerID"] else None
    order["consignees"] = fetch_all(
        "SELECT * FROM GemOrderConsignees WHERE GemOrderID = %s ORDER BY Position;", (order_id,)
    )
    for consignee in order["consignees"]:
        consignee["StateName"] = gst_service.state_name(consignee["ConsigneeState"])
    by_id = {consignee["ConsigneeID"]: consignee for consignee in order["consignees"]}

    seller_state = gst_service.get_seller_state()
    order["tax_known"] = bool(seller_state)
    order["items"] = fetch_all("""
        SELECT i.*, c.Position AS ConsigneePosition, p.IsActive AS ProductActive,
               p.product_name AS CatalogName, p.brand AS CatalogBrand, p.model AS CatalogModel
        FROM GemOrderItems i
        JOIN GemOrderConsignees c ON c.ConsigneeID = i.ConsigneeID
        LEFT JOIN Catalog p ON p.id = i.ProductID
        WHERE i.GemOrderID = %s ORDER BY i.Position;
    """, (order_id,))
    for item in order["items"]:
        consignee = by_id[item["ConsigneeID"]]
        item["consignee"] = consignee
        tax_type = gst_service.determine_tax_type(seller_state, consignee["ConsigneeState"]) if seller_state else "IGST"
        item.update(gst_service.calculate_line_item(item["Quantity"], item["UnitPrice"], item["GSTPercent"], tax_type))
        item["tax_type"] = tax_type if seller_state else None
        item["gst_label"] = format_percent(item["GSTPercent"])
    order["totals"] = gst_service.calculate_invoice_totals(order["items"]) if order["items"] else None

    order["activity"] = fetch_all(f"""
        SELECT a.*, {_PERSON.format('a.UserID')} AS PersonName
        FROM GemOrderActivity a WHERE a.GemOrderID = %s ORDER BY a.CreatedAt DESC, a.ActivityID DESC;
    """, (order_id,))
    order["documents"] = fetch_all(f"""
        SELECT d.DocumentID, d.DocType, d.OriginalName, d.SizeBytes, d.UploadedAt,
               {_PERSON.format('d.UploadedBy')} AS PersonName
        FROM GemOrderDocuments d WHERE d.GemOrderID = %s ORDER BY d.DocumentID;
    """, (order_id,))
    order["notes"] = fetch_all(f"""
        SELECT n.*, {_PERSON.format('n.UserID')} AS PersonName
        FROM GemOrderNotes n WHERE n.GemOrderID = %s ORDER BY n.CreatedAt DESC, n.NoteID DESC;
    """, (order_id,))
    return order


def format_percent(value: Decimal) -> str:
    """18.00 -> '18', 12.50 -> '12.5'."""

    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def order_to_form(order: dict[str, Any]) -> dict[str, Any]:
    """Turn get_order() output into the edit form's values."""

    data: dict[str, Any] = {name: order[column] or "" for name, (column, _, _) in ORDER_FIELDS.items()}
    data["order_date"] = order["OrderDate"].isoformat() if order["OrderDate"] else ""
    data["delivery_due_date"] = order["DeliveryDueDate"].isoformat() if order["DeliveryDueDate"] else ""
    data["assigned_to"] = order["AssignedTo"]
    data["buyer_ref"] = gem_buyer_service.buyer_reference(order["buyer"]) if order.get("buyer") else ""
    data["consignees"] = [
        {name: consignee[column] or "" for name, (column, _, _) in CONSIGNEE_FIELDS.items()}
        for consignee in order["consignees"]
    ]
    data["items"] = []
    for item in order["items"]:
        row = {name: item[column] or "" for name, (column, _, _) in ITEM_TEXT_FIELDS.items()}
        row.update({
            "catalog": catalog_reference({"id": item["ProductID"], "product_name": item["CatalogName"],
                                          "brand": item["CatalogBrand"], "model": item["CatalogModel"]})
            if item["ProductID"] else "",
            "quantity": str(item["Quantity"]),
            "unit_price": str(item["UnitPrice"]),
            "gst_percent": format_percent(item["GSTPercent"]),
            "installation_required": bool(item["InstallationRequired"]),
            "consignee": item["ConsigneePosition"],
            "mrp": str(item["MRP"]) if item["MRP"] is not None else "",
            "delivery_start": item["DeliveryStart"].isoformat() if item["DeliveryStart"] else "",
            "delivery_by": item["DeliveryBy"].isoformat() if item["DeliveryBy"] else "",
        })
        data["items"].append(row)
    return data
