"""
=========================================================
Project : Sridevi Enterprises
File    : vendor_bill_service.py
Purpose : Vendor bills (Vendor Management stage 2): purchase bills from
          vendors, and the stock they add.

          Admin only: bills hold purchase cost, which must not reach
          Employees (AI_CONTEXT.md Business Rules). The routes enforce that.

          Saving a bill adds every product line to Catalog.stock_quantity
          and writes one StockHistory row per product, in the same
          transaction as the bill (ReferenceType 'VENDOR_BILL', ReferenceID
          = BillID). Bills are never edited or deleted: cancelling one
          takes its stock back out the same way, and is refused if that
          stock is no longer there.

          Prices are per unit EXCLUDING GST, as vendor tax invoices show
          them. GST is worked out per line and rounded to the paisa.

Author  : Srikar
=========================================================
"""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import mysql.connector
from mysql.connector import errorcode

from database.db import fetch_all, fetch_one, transaction
from services import gst_service
from services.product_service import CATALOG_REF, catalog_reference, get_catalog_choices, parse_gst_percent, parse_price

POSTED = "Posted"
CANCELLED = "Cancelled"
STATUSES = (POSTED, CANCELLED)

TAX_TYPES = {
    "CGST_SGST": "CGST + SGST (vendor in our state)",
    "IGST": "IGST (vendor in another state)",
    "NONE": "No GST (vendor not GST registered)",
}
LINE_TYPES = {"product": "Product", "charge": "Charge"}

REFERENCE_TYPE = "VENDOR_BILL"
MAX_ROWS = 100
MAX_ROUND_OFF = Decimal("10")

_ROW_KEY = re.compile(r"^item-(\d{1,3})-([a-z_]+)$")
_VENDOR_REF = re.compile(r"\[#(\d+)\]\s*$")
_QUANTITY_PATTERN = re.compile(r"^\d{1,7}$")
_HSN_PATTERN = re.compile(r"^\d{4,8}$")
_ROUND_OFF_PATTERN = re.compile(r"^[-+]?\d{1,2}(\.\d{1,2})?$")
_ZERO = Decimal("0.00")

_PERSON = "COALESCE((SELECT e.Name FROM Employees e WHERE e.UserID = {0} ORDER BY e.EmployeeID LIMIT 1), " \
          "(SELECT u.Username FROM Users u WHERE u.UserID = {0}))"


class BillError(ValueError):
    """A bill could not be saved or cancelled; the message is for the user."""


class DuplicateBillError(BillError):
    """This vendor already has a posted bill with that number."""

    def __init__(self):
        super().__init__("This vendor already has a bill with that number. Open it from the bill list.")


# ---------------------------------------------------------------------------
# Choices for the form
# ---------------------------------------------------------------------------

def vendor_reference(vendor: dict[str, Any]) -> str:
    """The text shown in the bill form's vendor box; ends in [#id]."""

    return f"{vendor['VendorName']} · {vendor['Phone']} [#{vendor['VendorID']}]"


def default_tax_type(gstin: str | None, has_no_gstin: bool) -> str:
    """Suggested tax type for a vendor: '' when it cannot be told."""

    if has_no_gstin:
        return "NONE"
    seller_state = gst_service.get_seller_state()
    if gstin and seller_state:
        return gst_service.determine_tax_type(seller_state, gstin[:2])
    return ""


def get_vendor_choices() -> list[dict[str, Any]]:
    vendors = fetch_all("""
        SELECT VendorID, VendorName, Phone, GSTIN, HasNoGSTIN
        FROM Vendors ORDER BY VendorName, VendorID;
    """)
    for vendor in vendors:
        vendor["reference"] = vendor_reference(vendor)
        vendor["tax_type"] = default_tax_type(vendor["GSTIN"], bool(vendor["HasNoGSTIN"]))
    return vendors


def get_vendor_choice(vendor_id: int) -> dict[str, Any] | None:
    vendor = fetch_one(
        "SELECT VendorID, VendorName, Phone, GSTIN, HasNoGSTIN FROM Vendors WHERE VendorID = %s;", (vendor_id,)
    )
    if vendor:
        vendor["reference"] = vendor_reference(vendor)
        vendor["tax_type"] = default_tax_type(vendor["GSTIN"], bool(vendor["HasNoGSTIN"]))
    return vendor


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def _rows(form: Any) -> list[dict[str, str]]:
    """Submitted 'item-<n>-<field>' values grouped by n, in n order, blank rows skipped."""

    grouped: dict[int, dict[str, str]] = {}
    for key in form.keys():
        match = _ROW_KEY.match(key)
        if match:
            grouped.setdefault(int(match.group(1)), {})[match.group(2)] = (form.get(key) or "").strip()
    return [values for _, values in sorted(grouped.items())
            if any(value for field, value in values.items() if field != "kind")]


def validate_bill(form: Any, today: date | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    """
    Return (cleaned bill, errors). Error keys match the form: 'bill_number',
    'item-2-quantity', and 'items' for the list as a whole. Lines are
    renumbered 1..n in the order submitted.
    """

    today = today or date.today()
    data: dict[str, Any] = {
        name: (form.get(name) or "").strip()
        for name in ("vendor", "bill_number", "bill_date", "tax_type", "round_off", "notes")
    }
    errors: dict[str, str] = {}

    data["vendor_id"] = None
    match = _VENDOR_REF.search(data["vendor"])
    vendor = get_vendor_choice(int(match.group(1))) if match else None
    if vendor is None:
        errors["vendor"] = "Pick the vendor from the list. Add the vendor first if it is not there."
    else:
        data["vendor_id"] = vendor["VendorID"]
        data["vendor"] = vendor["reference"]
        data["vendor_name"] = vendor["VendorName"]

    data["bill_number"] = re.sub(r"\s+", " ", data["bill_number"])
    if not data["bill_number"]:
        errors["bill_number"] = "Enter the bill number printed on the vendor's bill."
    elif len(data["bill_number"]) > 50:
        errors["bill_number"] = "Bill number must be 50 characters or fewer."

    data["bill_date_value"] = None
    try:
        data["bill_date_value"] = datetime.strptime(data["bill_date"], "%Y-%m-%d").date()
    except ValueError:
        errors["bill_date"] = "Enter the bill date."
    else:
        if data["bill_date_value"] > today:
            errors["bill_date"] = "The bill date cannot be in the future."
        elif data["bill_date_value"].year < 2000:
            errors["bill_date"] = "Check the year of the bill date."

    if data["tax_type"] not in TAX_TYPES:
        errors["tax_type"] = "Choose how GST is charged on this bill."

    data["round_off_value"] = _ZERO
    if data["round_off"]:
        value = data["round_off"].replace("₹", "").replace(" ", "")
        if not _ROUND_OFF_PATTERN.match(value) or abs(Decimal(value)) > MAX_ROUND_OFF:
            errors["round_off"] = "Round off must be an amount between -10 and 10, like 0.40 or -0.25."
        else:
            data["round_off_value"] = Decimal(value)

    if len(data["notes"]) > 1000:
        errors["notes"] = "Notes must be 1000 characters or fewer."

    data["items"] = _validate_lines(form, data["tax_type"], errors)
    return data, errors


def _validate_lines(form: Any, tax_type: str, errors: dict[str, str]) -> list[dict[str, Any]]:
    rows = _rows(form)
    if len(rows) > MAX_ROWS:
        errors["items"] = f"A bill can have at most {MAX_ROWS} lines."
        rows = rows[:MAX_ROWS]
    catalog: dict[int, dict[str, Any]] | None = None
    lines: list[dict[str, Any]] = []

    for position, raw in enumerate(rows, start=1):
        key = f"item-{position}-"
        line: dict[str, Any] = {
            "kind": raw.get("kind") if raw.get("kind") in LINE_TYPES else "product",
            "catalog": raw.get("catalog", ""),
            "description": raw.get("description", ""),
            "hsn": raw.get("hsn", "").replace(" ", ""),
            "quantity": raw.get("quantity", "").replace(",", ""),
            "unit_price": raw.get("unit_price", ""),
            "gst_percent": raw.get("gst_percent", ""),
            "product_id": None,
        }

        if line["kind"] == "product":
            match = CATALOG_REF.search(line["catalog"])
            if catalog is None:
                catalog = {product["id"]: product for product in get_catalog_choices()}
            product = catalog.get(int(match.group(1))) if match else None
            if product is None:
                errors[key + "catalog"] = (
                    "Pick an active product from the list. Add it under Products first if it is new."
                )
            else:
                line["product_id"] = product["id"]
                line["catalog"] = product["reference"]
                if not line["description"]:
                    line["description"] = catalog_reference(product).rsplit(" [#", 1)[0]
        else:
            line["catalog"] = ""
            if not line["quantity"]:
                line["quantity"] = "1"
            if not line["description"]:
                errors[key + "description"] = "Say what this charge is for, like Freight."

        if len(line["description"]) > 255:
            errors[key + "description"] = "Description must be 255 characters or fewer."
        if line["hsn"] and not _HSN_PATTERN.match(line["hsn"]):
            errors[key + "hsn"] = "HSN / SAC code is 4 to 8 digits."

        if not _QUANTITY_PATTERN.match(line["quantity"]) or int(line["quantity"]) == 0:
            errors[key + "quantity"] = "Enter a whole number of units, 1 or more."
            line["quantity_value"] = 0
        else:
            line["quantity_value"] = int(line["quantity"])

        price, problem = parse_price(line["unit_price"], allow_zero=True)
        if problem:
            errors[key + "unit_price"] = problem
        line["unit_price_value"] = price or _ZERO

        if tax_type == "NONE":
            line["gst_percent"] = "0"
            line["gst_percent_value"] = _ZERO
        else:
            gst, problem = parse_gst_percent(line["gst_percent"])
            if problem:
                errors[key + "gst_percent"] = problem
            line["gst_percent_value"] = gst if gst is not None else _ZERO
        lines.append(line)

    if not lines and "items" not in errors:
        errors["items"] = "Add at least one line."
    return lines


# ---------------------------------------------------------------------------
# Amounts
# ---------------------------------------------------------------------------

def calculate(lines: list[dict[str, Any]], tax_type: str, round_off: Decimal) -> dict[str, Decimal]:
    """
    Add taxable/cgst/sgst/igst/line_total to each line (keys quantity_value,
    unit_price_value, gst_percent_value) and return the bill totals.
    """

    totals = {"taxable": _ZERO, "cgst": _ZERO, "sgst": _ZERO, "igst": _ZERO}
    for line in lines:
        taxable = gst_service.quantize(line["unit_price_value"] * line["quantity_value"])
        gst = _ZERO if tax_type == "NONE" else gst_service.quantize(taxable * line["gst_percent_value"] / 100)
        cgst = sgst = igst = _ZERO
        if tax_type == "CGST_SGST":
            cgst = gst_service.quantize(gst / 2)
            sgst = gst - cgst
        else:
            igst = gst
        line.update(taxable=taxable, cgst=cgst, sgst=sgst, igst=igst, gst=gst, line_total=taxable + gst)
        for name in totals:
            totals[name] += line[name]
    totals["gst"] = totals["cgst"] + totals["sgst"] + totals["igst"]
    totals["round_off"] = round_off
    totals["grand_total"] = totals["taxable"] + totals["gst"] + round_off
    return totals


# Same rounding as calculate(), for the list page. Equal for every bill
# because both round each line's taxable value and GST to the paisa.
_BILL_TOTAL_SQL = """
    (b.RoundOff + COALESCE((SELECT SUM(ROUND(i.Quantity * i.UnitPrice, 2)
                                        + ROUND(ROUND(i.Quantity * i.UnitPrice, 2) * i.GSTPercent / 100, 2))
                             FROM VendorBillItems i WHERE i.BillID = b.BillID), 0))
"""


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------

def find_duplicate(vendor_id: int, bill_number: str) -> dict[str, Any] | None:
    return fetch_one("""
        SELECT BillID FROM VendorBills
        WHERE VendorID = %s AND BillNumber = %s AND Status = %s;
    """, (vendor_id, bill_number, POSTED))


def _product_totals(lines) -> dict[int, int]:
    """Quantity per product across a bill's product lines."""

    totals: dict[int, int] = {}
    for line in lines:
        if line["product_id"] is not None:
            totals[line["product_id"]] = totals.get(line["product_id"], 0) + line["quantity"]
    return totals


def _lock_products(cursor, product_ids) -> dict[int, dict[str, Any]]:
    """Lock the products' Catalog rows, in id order so two bills cannot deadlock."""

    ids = sorted(product_ids)
    if not ids:
        return {}
    cursor.execute(
        f"SELECT id, product_name, stock_quantity, IsActive FROM Catalog "
        f"WHERE id IN ({', '.join(['%s'] * len(ids))}) ORDER BY id FOR UPDATE;",
        ids,
    )
    return {row["id"]: row for row in cursor.fetchall()}


def _move_stock(cursor, product_id: int, old_stock: int, change: int, employee_id: int,
                reason: str, bill_id: int) -> None:
    new_stock = old_stock + change
    cursor.execute("UPDATE Catalog SET stock_quantity = %s WHERE id = %s;", (new_stock, product_id))
    cursor.execute("""
        INSERT INTO StockHistory
            (ProductID, EmployeeID, TransactionType, OldStock, NewStock, QuantityChanged,
             Reason, ReferenceType, ReferenceID)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
    """, (product_id, employee_id, "STOCK_IN" if change > 0 else "STOCK_OUT", old_stock, new_stock, change,
          reason, REFERENCE_TYPE, bill_id))


def create_bill(data: dict[str, Any], user_id: int, employee_id: int) -> int:
    """
    Save a validated bill and add its products to stock, all in one
    transaction. Returns the BillID. Raises BillError (nothing saved) if
    the vendor is gone, a product was deactivated meanwhile, or the bill
    number is already posted for this vendor.
    """

    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT VendorName FROM Vendors WHERE VendorID = %s;", (data["vendor_id"],))
            vendor = cursor.fetchone()
            if vendor is None:
                raise BillError("This vendor could not be found.")
            try:
                cursor.execute("""
                    INSERT INTO VendorBills
                        (VendorID, BillNumber, BillDate, TaxType, RoundOff, Notes, Status, CreatedBy, CreatedAt)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, UTC_TIMESTAMP());
                """, (data["vendor_id"], data["bill_number"], data["bill_date_value"], data["tax_type"],
                      data["round_off_value"], data["notes"] or None, POSTED, user_id))
            except mysql.connector.IntegrityError as error:
                if error.errno == errorcode.ER_DUP_ENTRY:
                    raise DuplicateBillError from error
                raise
            bill_id = cursor.lastrowid

            lines = []
            for position, line in enumerate(data["items"], start=1):
                cursor.execute("""
                    INSERT INTO VendorBillItems
                        (BillID, Position, LineType, ProductID, Description, HSN, Quantity, UnitPrice, GSTPercent)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                """, (bill_id, position, LINE_TYPES[line["kind"]], line["product_id"], line["description"],
                      line["hsn"] or None, line["quantity_value"], line["unit_price_value"],
                      line["gst_percent_value"]))
                lines.append({"product_id": line["product_id"], "quantity": line["quantity_value"]})

            quantities = _product_totals(lines)
            products = _lock_products(cursor, quantities)
            reason = f"Vendor bill {data['bill_number']} from {vendor['VendorName']}"
            for product_id, quantity in sorted(quantities.items()):
                product = products.get(product_id)
                if product is None or not product["IsActive"]:
                    name = product["product_name"] if product else f"Product #{product_id}"
                    raise BillError(f"{name} has been deactivated. Restore it, or remove it from this bill.")
                _move_stock(cursor, product_id, product["stock_quantity"] or 0, quantity, employee_id,
                            reason, bill_id)
        finally:
            cursor.close()
    return bill_id


def cancel_bill(bill_id: int, reason: str, user_id: int, employee_id: int) -> None:
    """
    Cancel a posted bill and take its products back out of stock. Raises
    BillError (nothing changed) without a reason, if the bill is already
    cancelled, or if any product has less stock now than the bill added.
    Works for deactivated products too: removing wrongly entered stock
    should not need the product restored first.
    """

    reason = (reason or "").strip()
    if not reason:
        raise BillError("Give a reason for cancelling this bill.")
    if len(reason) > 500:
        raise BillError("The reason must be 500 characters or fewer.")

    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("""
                SELECT b.BillNumber, b.Status, v.VendorName
                FROM VendorBills b JOIN Vendors v ON v.VendorID = b.VendorID
                WHERE b.BillID = %s FOR UPDATE;
            """, (bill_id,))
            bill = cursor.fetchone()
            if bill is None:
                raise BillError("This bill could not be found.")
            if bill["Status"] != POSTED:
                raise BillError("This bill is already cancelled.")

            cursor.execute("SELECT ProductID AS product_id, Quantity AS quantity FROM VendorBillItems "
                           "WHERE BillID = %s;", (bill_id,))
            quantities = _product_totals(cursor.fetchall())
            products = _lock_products(cursor, quantities)

            short = []
            for product_id, quantity in sorted(quantities.items()):
                stock = products[product_id]["stock_quantity"] or 0
                if stock < quantity:
                    short.append(f"{products[product_id]['product_name']} (bill added {quantity}, "
                                 f"only {stock} in stock now)")
            if short:
                raise BillError(
                    "This bill cannot be cancelled: some of its stock has already been sold or moved - "
                    + "; ".join(short)
                    + ". Correct the stock in Inventory first, or leave the bill as it is."
                )

            history_reason = f"Cancelled vendor bill {bill['BillNumber']} from {bill['VendorName']}: {reason}"
            for product_id, quantity in sorted(quantities.items()):
                _move_stock(cursor, product_id, products[product_id]["stock_quantity"] or 0, -quantity,
                            employee_id, history_reason, bill_id)

            cursor.execute("""
                UPDATE VendorBills
                SET Status = %s, CancelReason = %s, CancelledBy = %s, CancelledAt = UTC_TIMESTAMP()
                WHERE BillID = %s;
            """, (CANCELLED, reason, user_id, bill_id))
        finally:
            cursor.close()


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _build_filters(filters: dict[str, Any]) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if filters.get("search"):
        like = f"%{_escape_like(filters['search'])}%"
        clauses.append("(b.BillNumber LIKE %s OR v.VendorName LIKE %s OR EXISTS ("
                       "SELECT 1 FROM VendorBillItems i WHERE i.BillID = b.BillID AND i.Description LIKE %s))")
        params += [like, like, like]
    if filters.get("status") in STATUSES:
        clauses.append("b.Status = %s")
        params.append(filters["status"])
    if filters.get("vendor_id"):
        clauses.append("b.VendorID = %s")
        params.append(filters["vendor_id"])
    return ("WHERE " + " AND ".join(clauses)) if clauses else "", params


def get_bill_count(filters: dict[str, Any]) -> int:
    where, params = _build_filters(filters)
    row = fetch_one(f"SELECT COUNT(*) AS total FROM VendorBills b JOIN Vendors v ON v.VendorID = b.VendorID "
                    f"{where};", params)
    return row["total"] if row else 0


def get_bills(filters: dict[str, Any], page: int, per_page: int) -> list[dict[str, Any]]:
    where, params = _build_filters(filters)
    return fetch_all(f"""
        SELECT b.BillID, b.BillNumber, b.BillDate, b.Status, b.VendorID, v.VendorName,
               {_BILL_TOTAL_SQL} AS BillTotal,
               (SELECT COUNT(*) FROM VendorBillItems i WHERE i.BillID = b.BillID) AS LineCount
        FROM VendorBills b JOIN Vendors v ON v.VendorID = b.VendorID
        {where}
        ORDER BY b.BillDate DESC, b.BillID DESC
        LIMIT %s OFFSET %s;
    """, params + [per_page, (page - 1) * per_page])


def get_bill(bill_id: int) -> dict[str, Any] | None:
    bill = fetch_one(f"""
        SELECT b.*, v.VendorName, v.Phone AS VendorPhone, v.GSTIN AS VendorGSTIN, v.HasNoGSTIN,
               {_PERSON.format('b.CreatedBy')} AS CreatedName,
               {_PERSON.format('b.CancelledBy')} AS CancelledName
        FROM VendorBills b JOIN Vendors v ON v.VendorID = b.VendorID
        WHERE b.BillID = %s;
    """, (bill_id,))
    if bill is None:
        return None

    lines = fetch_all("""
        SELECT i.*, c.product_name AS CatalogName, c.brand AS CatalogBrand, c.model AS CatalogModel,
               c.IsActive AS CatalogActive
        FROM VendorBillItems i LEFT JOIN Catalog c ON c.id = i.ProductID
        WHERE i.BillID = %s ORDER BY i.Position;
    """, (bill_id,))
    for line in lines:
        line.update(quantity_value=line["Quantity"], unit_price_value=line["UnitPrice"],
                    gst_percent_value=line["GSTPercent"])
    bill["lines"] = lines
    bill["totals"] = calculate(lines, bill["TaxType"], bill["RoundOff"])
    bill["stock_moves"] = fetch_all("""
        SELECT h.ProductID, h.TransactionType, h.OldStock, h.NewStock, h.QuantityChanged, h.UpdateDate,
               c.product_name
        FROM StockHistory h LEFT JOIN Catalog c ON c.id = h.ProductID
        WHERE h.ReferenceType = %s AND h.ReferenceID = %s
        ORDER BY h.HistoryID;
    """, (REFERENCE_TYPE, bill_id))
    return bill


def bill_to_form(bill: dict[str, Any]) -> dict[str, Any]:
    """Form values for a new bill copied from an existing one (to re-enter a cancelled bill)."""

    def number(value: Decimal) -> str:
        text = f"{value:.2f}"
        return text[:-3] if text.endswith(".00") else text

    vendor = get_vendor_choice(bill["VendorID"])
    items = []
    for line in bill["lines"]:
        product_box = ""
        if line["ProductID"] and line["CatalogActive"]:
            product_box = catalog_reference({"id": line["ProductID"], "product_name": line["CatalogName"],
                                             "brand": line["CatalogBrand"], "model": line["CatalogModel"]})
        items.append({
            "kind": "product" if line["LineType"] == "Product" else "charge",
            "catalog": product_box,
            "description": line["Description"],
            "hsn": line["HSN"] or "",
            "quantity": str(line["Quantity"]),
            "unit_price": number(line["UnitPrice"]),
            "gst_percent": number(line["GSTPercent"]),
        })
    return {
        "vendor": vendor["reference"] if vendor else "",
        "bill_number": bill["BillNumber"],
        "bill_date": bill["BillDate"].isoformat(),
        "tax_type": bill["TaxType"],
        "round_off": number(bill["RoundOff"]) if bill["RoundOff"] else "",
        "notes": bill["Notes"] or "",
        "items": items,
    }
