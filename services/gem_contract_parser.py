"""
=========================================================
Project : Sridevi Enterprises
File    : gem_contract_parser.py
Purpose : Read a GeM contract PDF (downloaded from the GeM portal by
          staff) into plain fields. Pure: bytes in, dict out, no database.
          gem_contract_service turns the result into a GeM order form.

          GeM contracts are system-generated text PDFs with bilingual
          labels ("हिंदी|English Label : value"). Only the English labels
          are relied on; the Hindi text does not extract cleanly.

          How it reads the page:
          - Boxes (Organisation, Buyer, Financial Approval, Paying
            Authority, Seller) are found by their English headings. Inside
            a box, words left of the value column are labels and the rest
            are values; each value line belongs to the label nearest to it
            vertically, because the PDF centres labels against values that
            wrap over several lines (addresses).
          - The product and consignee tables are read as tables.
          - The "View Product" link carries GeM's product id
            (p-<n>-<n>), used to link the line to a Sridevi product.

          Anything not found is left empty and reported in `warnings`;
          the person reviewing the form fills it in.

Author  : Srikar
=========================================================
"""

import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import pdfplumber

MAX_PAGES = 40

_CONTRACT_NO = re.compile(r"\b(GEMC-\d{6,})\b")
_GENERATED = re.compile(r"Generated Date\s*:\s*(\d{1,2}-[A-Za-z]{3}-\d{4})")
_MODE = re.compile(r"Procurement Mode\s*:\s*([^\n]+)")
_BID_NUMBER = re.compile(r"\b(GEM/\d{4}/[A-Z]/\d+)\b")
_PRODUCT_LINK = re.compile(r"/(p-\d+-\d+)-cat\.html")
_STATE_PIN = re.compile(r"([A-Za-z][A-Za-z .&]+?)\s*-\s*(\d{6})\b")

# (first word, second word) of each English heading.
_HEADINGS = {
    "organisation": ("Organisation", "Details"),
    "buyer": ("Buyer", "Details"),
    "financial": ("Financial", "Approval"),
    "paying": ("Paying", "Authority"),
    "seller": ("Seller", "Details"),
    "products": ("Product", "Details"),
}

# English labels inside each box -> field name.
_BOX_LABELS = {
    "organisation": {"Type": "org_type", "Ministry": "ministry", "Department": "department",
                     "Organisation Name": "organisation", "Office Zone": "office_zone"},
    "buyer": {"Designation": "designation", "Contact No.": "phone", "Email ID": "email", "GSTIN": "gstin",
              "Address": "address"},
    "paying": {"Role": "role", "Payment Mode": "payment_mode", "Designation": "designation",
               "Email ID": "email", "GSTIN": "gstin", "Address": "address"},
    "seller": {"GeM Seller ID": "seller_id", "Company Name": "company", "GSTIN": "gstin"},
}

_PRODUCT_LABELS = {
    "Product Name": "product_name", "View Product": None, "Brand Type": None, "Brand": "brand",
    "Catalogue Status": None, "Selling As": None, "Category Name & Quadrant": "category", "Model": "model",
    "HSN Code": "hsn", "Country Of Origin": None, "MII Supplier category": None,
    "MII Local Content Percentage": None,
}
_CONSIGNEE_LABELS = {"Designation": "designation", "Email ID": "email", "Contact": "phone", "GSTIN": "gstin",
                     "Address": "address"}


class ContractReadError(ValueError):
    """The file is not a readable GeM contract; the message is for the user."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _amount(text: str | None) -> Decimal | None:
    value = (text or "").replace(",", "").replace("₹", "").strip()
    try:
        return Decimal(value) if value else None
    except InvalidOperation:
        return None


def _date(text: str | None) -> date | None:
    # Narrow table columns wrap dates ("28-Nov-" / "2026").
    try:
        return datetime.strptime(re.sub(r"\s+", "", text or ""), "%d-%b-%Y").date()
    except ValueError:
        return None


def _label_pattern(labels) -> re.Pattern:
    # Longest first, so "Brand Type" wins over "Brand".
    names = sorted(labels, key=len, reverse=True)
    return re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(name) for name in names) + r")\s*:\s*(.*)$")


def _labelled_lines(text: str, labels: dict[str, str | None]) -> dict[str, str]:
    """
    Parse 'Label : value' lines from one table cell. A line with no label
    continues the previous label's value (long product names wrap).
    """

    pattern = _label_pattern(labels)
    values: dict[str, list[str]] = {}
    current = None
    for line in (text or "").splitlines():
        match = pattern.search(line)
        if match:
            current = labels[match.group(1)]
            if current:
                values.setdefault(current, []).append(match.group(2))
        elif current and line.strip():
            values[current].append(line)
    return {name: _clean(" ".join(parts)) for name, parts in values.items()}


# ---------------------------------------------------------------------------
# Boxes on page 1
# ---------------------------------------------------------------------------

def _find_headings(words: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """
    Heading key -> {top, bottom, x0}. Top/bottom cover every word on the
    heading's line on its side of the page: the Hindi half of a heading
    sits higher and lower than the English word.
    """

    found: dict[str, dict[str, Any]] = {}
    for index, word in enumerate(words[:-1]):
        following = words[index + 1]
        for key, (first, second) in _HEADINGS.items():
            if key not in found and word["text"].endswith(first) and following["text"].startswith(second):
                found[key] = word
    bands: dict[str, dict[str, Any]] = {}
    for key, word in found.items():
        same_line = [w for w in words if abs(w["top"] - word["top"]) < 6 and abs(w["x0"] - word["x0"]) < 260]
        bands[key] = {"top": min(w["top"] for w in same_line), "bottom": max(w["bottom"] for w in same_line),
                      "x0": word["x0"]}
    return bands


def _lines(words: list[dict[str, Any]], tolerance: float = 2.5) -> list[list[dict[str, Any]]]:
    rows: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if rows and abs(rows[-1][0]["top"] - word["top"]) <= tolerance:
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row, key=lambda w: w["x0"]) for row in rows]


def _box_fields(page, bbox, labels: dict[str, str]) -> dict[str, str]:
    """Label -> value pairs from one box; see the module notes."""

    words = page.within_bbox(bbox).extract_words(x_tolerance=1.5, y_tolerance=2)
    lines = _lines(words)

    # The value column starts where the first word after a label's colon starts.
    starts = []
    for line in lines:
        for index, word in enumerate(line[:-1]):
            if word["text"].endswith(":"):
                starts.append(line[index + 1]["x0"])
                break
    if not starts:
        return {}
    value_x = min(starts) - 1

    label_lines = _lines([w for w in words if w["x0"] < value_x])
    value_lines = _lines([w for w in words if w["x0"] >= value_x])

    # A label may wrap ("हिंदी|" then "Payment Mode:"); it ends at a colon.
    blocks: list[dict[str, Any]] = []
    pending: list[list[dict[str, Any]]] = []
    for line in label_lines:
        pending.append(line)
        text = " ".join(word["text"] for word in line)
        if text.rstrip().endswith(":"):
            blocks.append({
                "text": " ".join(" ".join(w["text"] for w in row) for row in pending),
                "top": pending[0][0]["top"],
                "bottom": max(w["bottom"] for w in pending[-1]),
                "values": [],
            })
            pending = []
    if not blocks:
        return {}

    for line in value_lines:
        middle = (line[0]["top"] + max(w["bottom"] for w in line)) / 2
        nearest = min(blocks, key=lambda block: abs((block["top"] + block["bottom"]) / 2 - middle))
        nearest["values"].append(" ".join(word["text"] for word in line))

    names = sorted(labels, key=len, reverse=True)
    fields: dict[str, str] = {}
    for block in blocks:
        text = block["text"].rstrip(": ").rstrip()
        for name in names:
            if re.search(r"(?<![A-Za-z])" + re.escape(name) + r"\s*$", text):
                field = labels[name]
                if field not in fields:
                    fields[field] = _clean(", ".join(block["values"]).replace(",,", ","))
                break
    return fields


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------

def _filled(cells) -> list[str]:
    return [cell for cell in cells if cell not in (None, "")]


def _product_row(cells: list[str], gem_id: str | None) -> dict[str, Any] | None:
    description_index = next((i for i, cell in enumerate(cells) if cell and "Product Name" in cell), None)
    if description_index is None:
        return None
    numbers = _filled(cells[description_index + 1:])
    if len(numbers) < 5:
        return None
    details = _labelled_lines(cells[description_index], _PRODUCT_LABELS)
    quantity = _amount(numbers[0])
    return {
        "product_name": details.get("product_name", ""),
        "brand": details.get("brand", ""),
        "model": details.get("model", ""),
        "category": details.get("category", ""),
        "hsn": "" if "not specified" in details.get("hsn", "").lower() else details.get("hsn", ""),
        "gem_product_id": gem_id or "",
        "quantity": int(quantity) if quantity is not None and quantity == int(quantity) else None,
        "unit": _clean(numbers[1]),
        "mrp": _amount(numbers[-4]) if len(numbers) >= 6 else None,
        "unit_price": _amount(numbers[-3]),
        "tax_breakdown": _clean(numbers[-2]),
        "total": _amount(numbers[-1]),
    }


def _consignee_row(cells: list[str]) -> dict[str, Any] | None:
    filled = _filled(cells)
    if len(filled) < 6 or not filled[0].strip().isdigit():
        return None
    if _date(filled[-1]) is None or _date(filled[-2]) is None:
        return None
    details_cell = next((cell for cell in filled if "Designation" in cell or "Address" in cell), None)
    if details_cell is None:
        return None
    quantity = _amount(filled[-3])
    details = _labelled_lines(details_cell, _CONSIGNEE_LABELS)
    details.update({
        "item": _clean(filled[-5]) if len(filled) >= 7 else "",
        "lot": "" if _clean(filled[-4]) == "-" else _clean(filled[-4]),
        "quantity": int(quantity) if quantity is not None and quantity == int(quantity) else None,
        "delivery_start": _date(filled[-2]),
        "delivery_by": _date(filled[-1]),
    })
    return details


def split_address(address: str) -> dict[str, str]:
    """'O/o ..., PRAKASHAM, ANDHRA PRADESH-523001, India' -> district, state name, PIN."""

    result = {"district": "", "state_name": "", "pin": ""}
    matches = list(_STATE_PIN.finditer(address or ""))
    if not matches:
        return result
    last = matches[-1]
    result["state_name"] = _clean(last.group(1)).strip(",")
    result["pin"] = last.group(2)
    before = [part.strip() for part in address[:last.start()].split(",") if part.strip()]
    if before:
        result["district"] = before[-1]
    return result


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def parse_contract(content: bytes) -> dict[str, Any]:
    """Read a GeM contract PDF. Raises ContractReadError if it is not one."""

    if not content.startswith(b"%PDF-"):
        raise ContractReadError("This file is not a PDF.")
    try:
        pdf = pdfplumber.open(io.BytesIO(content))
    except Exception as error:  # pdfminer raises many types for damaged files
        raise ContractReadError("This PDF could not be opened. Download the contract from GeM again.") from error

    with pdf:
        if not pdf.pages or len(pdf.pages) > MAX_PAGES:
            raise ContractReadError("This does not look like a GeM contract (wrong number of pages).")
        try:
            pages = [page.dedupe_chars() for page in pdf.pages]
            full_text = "\n".join(page.extract_text() or "" for page in pages)
            first = pages[0]
            words = first.extract_words(x_tolerance=1.5, y_tolerance=2)
            headings = _find_headings(words)

            contract = _CONTRACT_NO.search(full_text)
            if contract is None or not {"organisation", "buyer", "paying", "seller"} <= headings.keys():
                raise ContractReadError(
                    "This does not look like a GeM contract. Upload the contract PDF downloaded from the GeM portal."
                )

            # Boxes. The right-hand column starts at the Buyer heading's line.
            buyer_word = headings["buyer"]
            right_x = min(w["x0"] for w in words
                          if abs(w["top"] - buyer_word["top"]) < 6 and w["x0"] > first.width * 0.35)
            middle = right_x - 3
            financial_top = headings.get("financial", headings["paying"])["top"]
            seller_top = headings["seller"]["top"]
            seller_bottom = headings["products"]["top"] if "products" in headings else first.height
            boxes = {
                "organisation": (0, headings["organisation"]["bottom"] + 1, middle, financial_top - 1),
                "buyer": (middle, headings["buyer"]["bottom"] + 1, first.width, headings["paying"]["top"] - 1),
                "paying": (middle, headings["paying"]["bottom"] + 1, first.width, seller_top - 1),
                "seller": (0, headings["seller"]["bottom"] + 1, first.width, seller_bottom - 1),
            }
            fields = {name: _box_fields(first, bbox, _BOX_LABELS[name]) for name, bbox in boxes.items()}

            header_text = first.crop((0, 0, first.width, headings["organisation"]["top"])).extract_text() or ""
            generated = _GENERATED.search(header_text) or _GENERATED.search(full_text)
            mode = _MODE.search(header_text) or _MODE.search(full_text)

            products: list[dict[str, Any]] = []
            consignees: list[dict[str, Any]] = []
            specs: dict[str, dict[str, str]] = {}
            spec_for = None
            total = None
            for page_index, (raw_page, page) in enumerate(zip(pdf.pages, pages)):
                links = [link for link in raw_page.hyperlinks if _PRODUCT_LINK.search(link.get("uri") or "")]
                for table in page.find_tables():
                    for row, cells in zip(table.rows, table.extract()):
                        title = next((cell for cell in cells if cell and "Product Specification for" in cell), None)
                        if title:
                            spec_for = _clean(title.split("Product Specification for", 1)[1])
                            specs[spec_for] = {}
                            continue
                        if spec_for is not None and len(_filled(cells)) >= 2:
                            filled = _filled(cells)
                            specs[spec_for][_clean(filled[-2])] = _clean(filled[-1])
                        if any(cell and "Total Order Value" in cell for cell in cells):
                            total = _amount(_filled(cells)[-1]) if _filled(cells) else None
                            continue
                        link = next((link for link in links
                                     if row.bbox[1] - 1 <= link["top"] <= row.bbox[3] + 1), None)
                        gem_id = _PRODUCT_LINK.search(link["uri"]).group(1) if link else None
                        product = _product_row(cells, gem_id)
                        if product:
                            products.append(product)
                            continue
                        consignee = _consignee_row(cells)
                        if consignee:
                            consignees.append(consignee)
        except ContractReadError:
            raise
        except Exception as error:
            raise ContractReadError("This PDF could not be read as a GeM contract.") from error

    for product in products:
        spec = specs.get(product["product_name"]) or next(
            (values for name, values in specs.items()
             if name.startswith(product["product_name"][:40]) or product["product_name"].startswith(name[:40])), {})
        product["warranty"] = next((value for name, value in spec.items()
                                    if "warranty" in name.lower() and "service" not in name.lower()), "")
        product["installation"] = any(value.lower().startswith("yes") for name, value in spec.items()
                                      if "installation" in name.lower() and "scope" in name.lower())

    bid = _BID_NUMBER.search(full_text)
    return {
        "contract_number": contract.group(1),
        "generated_date": _date(generated.group(1)) if generated else None,
        "procurement_mode": _clean(mode.group(1)) if mode else "",
        "bid_number": bid.group(1) if bid else "",
        "organisation": fields["organisation"],
        "buyer": fields["buyer"],
        "paying": fields["paying"],
        "seller": fields["seller"],
        "products": products,
        "consignees": consignees,
        "total": total,
    }
