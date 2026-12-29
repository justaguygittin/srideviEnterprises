"""
=========================================================
Project : Sridevi Enterprises
File    : vendor_import_service.py
Purpose : Import vendors from an Excel (.xlsx) sheet, and build the blank
          template. Admin only - the sheet may contain bank details.

          Import only ever ADDS vendors. A row that matches an existing
          vendor, or fails the same validation as the vendor form, is
          skipped and reported; every other row is saved in one
          transaction. Uploading the same sheet twice is therefore safe.

          The upload is read in memory and never written to disk.

Author  : Srikar
=========================================================
"""

import io
import logging
import re
import zipfile
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from database.db import fetch_all
from services.vendor_service import create_vendors, validate_vendor

logger = logging.getLogger(__name__)

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_VENDORS = 1000
_MAX_UNZIPPED_BYTES = 50 * 1024 * 1024
_MAX_SHEET_ROWS = 5000
_HEADING_SEARCH_ROWS = 10
_EXCEL_EXACT_DIGITS = 15

# field -> (template heading, other headings accepted). Compared with case,
# spaces and punctuation removed.
_COLUMNS = {
    "vendor_name": ("Vendor name", ("name", "vendor", "supplier", "suppliername", "company", "companyname")),
    "phone": ("Phone", ("phonenumber", "phoneno", "mobile", "mobilenumber", "mobileno", "contactnumber")),
    "alt_phone": ("Second phone or WhatsApp", ("secondphone", "whatsapp", "whatsappnumber", "alternatephone", "phone2")),
    "contact_person": ("Contact person", ("contact", "contactname")),
    "email": ("Email", ("emailid", "emailaddress", "mail")),
    "gstin": ("GSTIN", ("gst", "gstno", "gstnumber", "gstinnumber")),
    "has_no_gstin": ("No GSTIN (Yes)", ("nogstin", "nogst")),
    "address": ("Address", ()),
    "supplies": ("What they supply", ("supplies", "products", "brands", "items")),
    "bank_name": ("Bank name", ("bank", "nameofbank")),
    "bank_account": ("Bank account number", ("bankaccount", "accountnumber", "accountno", "acno")),
    "bank_ifsc": ("IFSC", ("ifsccode", "bankifsc")),
    "upi_id": ("UPI ID", ("upi",)),
    "notes": ("Notes", ("note", "remarks")),
}
_NO_GSTIN_WORDS = {"no", "none", "nil", "na", "n/a", "-", "unregistered", "no gstin", "no gst"}


class VendorImportError(Exception):
    """The whole file cannot be used; the message is shown to the Admin."""


def _key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


_HEADINGS = {
    _key(name): field for field, (heading, others) in _COLUMNS.items() for name in (heading, *others)
}


def _text(value: Any) -> str:
    """Cell value as typed: 9876543210.0 becomes '9876543210'."""

    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _open_sheet(content: bytes):
    if len(content) > MAX_FILE_BYTES:
        raise VendorImportError("The file is larger than 2 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > _MAX_UNZIPPED_BYTES:
                raise VendorImportError("The file is too large to read.")
        return load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
    except VendorImportError:
        raise
    except Exception as error:  # openpyxl raises many types for a damaged file
        logger.warning("Vendor import file could not be read: %s", type(error).__name__)
        raise VendorImportError("This file could not be read. Save it from Excel as .xlsx and try again.") from error


def _read_rows(content: bytes) -> list[tuple[int, dict[str, Any]]]:
    """Return (sheet row number, raw cell values by field) for every non-blank row."""

    sheet = _open_sheet(content)
    columns: dict[int, str] = {}
    rows: list[tuple[int, dict[str, Any]]] = []

    try:
        for number, cells in enumerate(sheet.iter_rows(values_only=True), start=1):
            if number > _MAX_SHEET_ROWS:
                if any(_text(cell) for cell in cells):
                    raise VendorImportError(f"The sheet has more than {_MAX_SHEET_ROWS} rows. Split it into smaller files.")
                break
            if not columns:
                found: dict[int, str] = {}
                for index, cell in enumerate(cells):
                    field = _HEADINGS.get(_key(cell))
                    if field and field not in found.values():
                        found[index] = field
                if {"vendor_name", "phone"} <= set(found.values()):
                    columns = found
                elif number >= _HEADING_SEARCH_ROWS:
                    break
                continue
            raw = {field: cells[index] for index, field in columns.items() if index < len(cells)}
            if any(_text(value) for value in raw.values()):
                rows.append((number, raw))
                if len(rows) > MAX_VENDORS:
                    raise VendorImportError(f"Import at most {MAX_VENDORS} vendors at a time.")
    except VendorImportError:
        raise
    except Exception as error:
        logger.warning("Vendor import sheet could not be read: %s", type(error).__name__)
        raise VendorImportError("This file could not be read. Save it from Excel as .xlsx and try again.") from error

    if not columns:
        raise VendorImportError("No headings found. The first sheet needs at least a Vendor name and a Phone column.")
    if not rows:
        raise VendorImportError("The sheet has headings but no vendors under them.")
    return rows


def _to_form(raw: dict[str, Any]) -> dict[str, str]:
    form = {field: _text(value) for field, value in raw.items()}
    says_no = form.get("has_no_gstin", "").lower() in {"yes", "y", "1", "true"}
    if form.get("gstin", "").lower() in _NO_GSTIN_WORDS:
        form["gstin"] = ""
        says_no = True
    # A real GSTIN in the row wins over a stray "Yes".
    form["has_no_gstin"] = "1" if says_no and not form.get("gstin") else ""
    return form


def import_vendors(content: bytes, user_id: int) -> dict[str, Any]:
    """
    Add every usable row of the sheet. Returns {"added": int,
    "skipped": [{"row", "name", "reason"}]}. Raises VendorImportError when
    the file as a whole cannot be used.
    """

    existing = fetch_all("SELECT VendorName, Phone, GSTIN FROM Vendors;")
    seen_contacts = {(v["VendorName"].casefold(), v["Phone"]) for v in existing}
    seen_gstins = {v["GSTIN"] for v in existing if v["GSTIN"]}
    accepted: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for number, raw in _read_rows(content):
        data, errors = validate_vendor(_to_form(raw), include_payment=True)
        account = raw.get("bank_account")
        contact = (data["vendor_name"].casefold(), data["phone"])

        if isinstance(account, (int, float)) and len(_text(account)) > _EXCEL_EXACT_DIGITS:
            # Excel silently changes the last digits of long numbers, so the
            # value in the file may already be a different account.
            reason = "Excel may have changed this long bank account number. Format the cell as Text and type it again."
        elif errors:
            reason = " ".join(errors.values())
        elif contact in seen_contacts:
            reason = "Already in the vendor list (same name and phone)."
        elif data["gstin"] and data["gstin"] in seen_gstins:
            reason = "Already in the vendor list (same GSTIN)."
        else:
            accepted.append(data)
            seen_contacts.add(contact)
            if data["gstin"]:
                seen_gstins.add(data["gstin"])
            continue
        skipped.append({"row": number, "name": data["vendor_name"] or "(no name)", "reason": reason})

    if accepted:
        create_vendors(accepted, user_id)
    logger.info("Vendor import - user_id=%s added=%s skipped=%s", user_id, len(accepted), len(skipped))
    return {"added": len(accepted), "skipped": skipped}


def build_template() -> bytes:
    """Return a blank .xlsx with the expected headings; cells are Text so long numbers stay exact."""

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Vendors"
    for index, (heading, _) in enumerate(_COLUMNS.values(), start=1):
        sheet.cell(row=1, column=index, value=heading).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(index)].width = max(16, len(heading) + 4)
        for row in range(2, 302):
            sheet.cell(row=row, column=index).number_format = "@"
    sheet.freeze_panes = "A2"
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()
