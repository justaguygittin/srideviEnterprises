"""
=========================================================
Project : Sridevi Enterprises
File    : vendor_service.py
Purpose : Vendor validation, listing and persistence.

          Payment details (bank name, account, IFSC, UPI ID) are Admin-only.
          Every function that reads or writes them takes
          `include_payment`; without it those columns are never selected,
          validated or updated, so an Employee's save cannot see or erase
          them.

Author  : Srikar
=========================================================
"""

import logging
import re
from typing import Any

import mysql.connector
from mysql.connector import errorcode

from database.db import fetch_all, fetch_one, transaction
from services.gst_service import is_valid_gstin

logger = logging.getLogger(__name__)

# form field -> (column, label, maximum length)
FIELDS = {
    "vendor_name": ("VendorName", "Vendor name", 150),
    "phone": ("Phone", "Phone", 20),
    "alt_phone": ("AltPhone", "Second phone or WhatsApp", 20),
    "contact_person": ("ContactPerson", "Contact person", 100),
    "email": ("Email", "Email", 100),
    "gstin": ("GSTIN", "GSTIN", 15),
    "address": ("Address", "Address", 500),
    "supplies": ("Supplies", "What they supply", 500),
    "notes": ("Notes", "Notes", 1000),
}
PAYMENT_FIELDS = {
    "bank_name": ("BankName", "Bank name", 100),
    "bank_account": ("BankAccountNumber", "Bank account number", 20),
    "bank_ifsc": ("BankIFSC", "IFSC", 11),
    "upi_id": ("UPIID", "UPI ID", 100),
}

# Suggestions for the vendor form. Any other bank name may be typed.
BANK_NAMES = (
    "Andhra Pradesh Grameena Bank", "AU Small Finance Bank", "Axis Bank", "Bandhan Bank", "Bank of Baroda",
    "Bank of India", "Bank of Maharashtra", "Canara Bank", "Central Bank of India", "City Union Bank",
    "CSB Bank", "DCB Bank", "Dhanlaxmi Bank", "Equitas Small Finance Bank", "ESAF Small Finance Bank",
    "Federal Bank", "HDFC Bank", "ICICI Bank", "IDBI Bank", "IDFC FIRST Bank", "India Post Payments Bank",
    "Indian Bank", "Indian Overseas Bank", "IndusInd Bank", "Jammu & Kashmir Bank", "Jana Small Finance Bank",
    "Karnataka Bank", "Karur Vysya Bank", "Kotak Mahindra Bank", "Punjab & Sind Bank", "Punjab National Bank",
    "RBL Bank", "South Indian Bank", "State Bank of India", "Tamilnad Mercantile Bank",
    "Telangana Grameena Bank", "UCO Bank", "Ujjivan Small Finance Bank", "Union Bank of India", "YES Bank",
)

# Details that make a vendor "incomplete" when missing (Notes never does).
_EXPECTED = ("alt_phone", "contact_person", "email", "gstin", "address", "supplies")
_EXPECTED_PAYMENT = ("bank_name", "bank_account", "bank_ifsc", "upi_id")

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_PATTERN = re.compile(r"^\+?\d{7,15}$")
_ACCOUNT_PATTERN = re.compile(r"^\d{9,18}$")
_IFSC_PATTERN = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
_UPI_PATTERN = re.compile(r"^[A-Za-z0-9._-]{2,}@[A-Za-z][A-Za-z0-9.-]+$")


class DuplicateVendorError(Exception):
    """Another vendor already uses this GSTIN."""


def _fields(include_payment: bool) -> dict[str, tuple[str, str, int]]:
    return {**FIELDS, **PAYMENT_FIELDS} if include_payment else FIELDS


def normalise_phone(value: str) -> str:
    """Drop spaces and punctuation, and a leading +91/91 from a 10-digit Indian number."""

    phone = re.sub(r"[\s\-().]", "", value or "")
    match = re.fullmatch(r"\+?91(\d{10})", phone)
    return match.group(1) if match else phone


def validate_vendor(form: Any, include_payment: bool) -> tuple[dict[str, Any], dict[str, str]]:
    """Return (cleaned data, errors by field). Only the name and phone are required."""

    fields = _fields(include_payment)
    data: dict[str, Any] = {name: (form.get(name) or "").strip() for name in fields}
    data["has_no_gstin"] = form.get("has_no_gstin") == "1"
    errors: dict[str, str] = {}

    data["phone"] = normalise_phone(data["phone"])
    data["alt_phone"] = normalise_phone(data["alt_phone"])
    data["gstin"] = "" if data["has_no_gstin"] else re.sub(r"\s", "", data["gstin"]).upper()
    if include_payment:
        data["bank_account"] = re.sub(r"[\s-]", "", data["bank_account"])
        data["bank_ifsc"] = re.sub(r"\s", "", data["bank_ifsc"]).upper()

    if not data["vendor_name"]:
        errors["vendor_name"] = "Enter the vendor's name."
    if not data["phone"]:
        errors["phone"] = "Enter a phone number."

    checks = [
        ("phone", _PHONE_PATTERN.match, "Enter a valid phone number, 7 to 15 digits."),
        ("alt_phone", _PHONE_PATTERN.match, "Enter a valid second phone number, 7 to 15 digits."),
        ("email", _EMAIL_PATTERN.match, "Enter a valid email address."),
        ("gstin", is_valid_gstin, "Enter a valid 15-character GSTIN, or tick No GSTIN."),
    ]
    if include_payment:
        checks += [
            ("bank_account", _ACCOUNT_PATTERN.match, "Enter a valid account number, 9 to 18 digits."),
            ("bank_ifsc", _IFSC_PATTERN.match, "Enter a valid 11-character IFSC, for example SBIN0001234."),
            ("upi_id", _UPI_PATTERN.match, "Enter a valid UPI ID, for example name@bank."),
        ]
    for name, is_valid, message in checks:
        if data[name] and name not in errors and not is_valid(data[name]):
            errors[name] = message

    for name, (_, label, maximum) in fields.items():
        if name not in errors and len(data[name]) > maximum:
            errors[name] = f"{label} must be {maximum} characters or fewer."

    return data, errors


def find_duplicate(data: dict[str, Any], exclude_id: int | None = None) -> dict[str, Any] | None:
    """Return a vendor with the same GSTIN, or the same name and phone, if there is one."""

    return fetch_one("""
        SELECT VendorID, VendorName
        FROM Vendors
        WHERE ((GSTIN IS NOT NULL AND GSTIN = %s) OR (VendorName = %s AND Phone = %s))
          AND VendorID <> %s
        LIMIT 1;
    """, (data["gstin"] or None, data["vendor_name"], data["phone"], exclude_id or 0))


def _column_values(data: dict[str, Any], include_payment: bool) -> dict[str, Any]:
    values = {column: data[name] or None for name, (column, _, _) in _fields(include_payment).items()}
    values["HasNoGSTIN"] = 1 if data["has_no_gstin"] else 0
    return values


def _write(conn, query: str, params: list[Any]) -> int:
    cursor = conn.cursor()
    try:
        cursor.execute(query, params)
        return cursor.lastrowid
    except mysql.connector.IntegrityError as error:
        # find_duplicate() normally catches this first; this covers two
        # people saving the same GSTIN at the same moment.
        if error.errno == errorcode.ER_DUP_ENTRY:
            raise DuplicateVendorError from error
        raise
    finally:
        cursor.close()


def _insert(conn, data: dict[str, Any], user_id: int, include_payment: bool) -> int:
    values = _column_values(data, include_payment)
    columns = ", ".join(values)
    placeholders = ", ".join(["%s"] * len(values))
    return _write(conn, f"""
        INSERT INTO Vendors ({columns}, CreatedBy, CreatedAt, UpdatedBy, UpdatedAt)
        VALUES ({placeholders}, %s, UTC_TIMESTAMP(), %s, UTC_TIMESTAMP());
    """, [*values.values(), user_id, user_id])


def create_vendor(data: dict[str, Any], user_id: int, include_payment: bool) -> int:
    """Insert one vendor and return its VendorID."""

    with transaction() as conn:
        return _insert(conn, data, user_id, include_payment)


def create_vendors(rows: list[dict[str, Any]], user_id: int) -> None:
    """Insert many vendors (Excel import, Admin only) - all of them or none."""

    with transaction() as conn:
        for data in rows:
            _insert(conn, data, user_id, include_payment=True)


def update_vendor(vendor_id: int, data: dict[str, Any], user_id: int, include_payment: bool) -> None:
    """Update one vendor. Payment columns are untouched unless include_payment."""

    values = _column_values(data, include_payment)
    assignments = ", ".join(f"{column} = %s" for column in values)
    with transaction() as conn:
        _write(
            conn,
            f"UPDATE Vendors SET {assignments}, UpdatedBy = %s, UpdatedAt = UTC_TIMESTAMP() WHERE VendorID = %s;",
            [*values.values(), user_id, vendor_id],
        )


def _select_columns(include_payment: bool) -> str:
    columns = [f"{column} AS {name}" for name, (column, _, _) in _fields(include_payment).items()]
    return ", ".join(["VendorID AS vendor_id", "HasNoGSTIN AS has_no_gstin", *columns])


def _missing_labels(vendor: dict[str, Any], include_payment: bool) -> list[str]:
    expected = _EXPECTED + (_EXPECTED_PAYMENT if include_payment else ())
    fields = _fields(include_payment)
    return [
        fields[name][1]
        for name in expected
        if not vendor[name] and not (name == "gstin" and vendor["has_no_gstin"])
    ]


def get_vendor(vendor_id: int, include_payment: bool) -> dict[str, Any] | None:
    """Return one vendor keyed by form field name, plus `missing` labels."""

    vendor = fetch_one(
        f"SELECT {_select_columns(include_payment)} FROM Vendors WHERE VendorID = %s;", (vendor_id,)
    )
    if vendor:
        vendor["missing"] = _missing_labels(vendor, include_payment)
    return vendor


def _build_filters(filters: dict[str, Any], include_payment: bool) -> tuple[str, list[Any]]:
    clauses = ["1=1"]
    params: list[Any] = []

    search = filters.get("search", "")
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        columns = ("VendorName", "Phone", "AltPhone", "ContactPerson", "Email", "GSTIN", "Supplies")
        clauses.append("(" + " OR ".join(f"{column} LIKE %s" for column in columns) + ")")
        params += [f"%{escaped}%"] * len(columns)

    if filters.get("incomplete"):
        expected = _EXPECTED + (_EXPECTED_PAYMENT if include_payment else ())
        fields = _fields(include_payment)
        clauses.append("(" + " OR ".join(
            "(GSTIN IS NULL AND HasNoGSTIN = 0)" if name == "gstin" else f"{fields[name][0]} IS NULL"
            for name in expected
        ) + ")")

    return " AND ".join(clauses), params


def get_vendor_count(filters: dict[str, Any], include_payment: bool) -> int:
    """Return how many vendors match the filters (`search`, `incomplete`)."""

    where, params = _build_filters(filters, include_payment)
    return fetch_one(f"SELECT COUNT(*) AS total FROM Vendors WHERE {where};", tuple(params))["total"]


def get_vendors(filters: dict[str, Any], page: int, per_page: int, include_payment: bool) -> list[dict[str, Any]]:
    """Return one page of vendors in name order."""

    where, params = _build_filters(filters, include_payment)
    vendors = fetch_all(f"""
        SELECT {_select_columns(include_payment)}
        FROM Vendors
        WHERE {where}
        ORDER BY VendorName, VendorID
        LIMIT %s OFFSET %s;
    """, (*params, per_page, (page - 1) * per_page))
    for vendor in vendors:
        vendor["missing"] = _missing_labels(vendor, include_payment)
    return vendors
