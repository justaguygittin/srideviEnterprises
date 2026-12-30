"""
=========================================================
Project : Sridevi Enterprises
File    : gem_contract_service.py
Purpose : GeM contract import: keep an uploaded contract PDF, turn what
          gem_contract_parser read into GeM order form values, and attach
          the PDF to the order once it is saved.

          Flow: upload -> the file is read; if it is a GeM contract for this
          seller it is kept under <instance>/gem_documents/ with a random
          name and its token is remembered in the uploader's session ->
          review page (the normal order form, filled in, with notes on what
          to check) -> save: gem_order_service.create_order(...,
          source='Contract PDF', document=...) records the file.

          Files are never under static/: contracts carry buyers' names,
          phone numbers and email addresses. They are served only through
          routes that check GeM access. Uploads that are never saved are
          deleted after PENDING_DAYS.

Author  : Srikar
=========================================================
"""

import hashlib
import logging
import os
import re
import time
import uuid
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any

from flask import current_app, session

from config import Config
from database.db import fetch_all, fetch_one
from services import gem_buyer_service, gst_service
from services.gem_contract_parser import ContractReadError, parse_contract, split_address
from services.gem_order_service import find_duplicate, format_percent
from services.product_service import catalog_reference

logger = logging.getLogger(__name__)

MAX_BYTES = 5 * 1024 * 1024
PENDING_DAYS = 2
_SESSION_KEY = "gem_contracts"
_MAX_PENDING = 10
_TOKEN = re.compile(r"^[0-9a-f]{32}$")
_STATE_CODES = {name.upper(): code for code, name in gst_service.STATE_NAMES.items()}  # later codes win (AP -> 37)

# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

def _folder() -> str:
    folder = os.path.join(current_app.instance_path, "gem_documents")
    os.makedirs(folder, exist_ok=True)
    return folder


def _path(stored_name: str) -> str | None:
    return os.path.join(_folder(), stored_name + ".pdf") if _TOKEN.match(stored_name or "") else None


def _clean_up_pending() -> None:
    """Delete uploads older than PENDING_DAYS that were never saved with an order."""

    cutoff = time.time() - PENDING_DAYS * 86400
    try:
        names = [name[:-4] for name in os.listdir(_folder()) if name.endswith(".pdf")]
        old = [name for name in names if _TOKEN.match(name)
               and os.path.getmtime(os.path.join(_folder(), name + ".pdf")) < cutoff]
        if not old:
            return
        kept = {row["StoredName"] for row in fetch_all(
            f"SELECT StoredName FROM GemOrderDocuments WHERE StoredName IN ({', '.join(['%s'] * len(old))});", old)}
        for name in old:
            if name not in kept:
                os.remove(os.path.join(_folder(), name + ".pdf"))
    except OSError:
        logger.warning("Could not clean up old GeM contract uploads.", exc_info=True)


def save_upload(upload) -> str:
    """
    Read and keep an uploaded contract; return its token. Raises
    ContractReadError (nothing kept) if it is too big, not a GeM contract,
    or not for this seller.
    """

    content = upload.stream.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ContractReadError("That file is larger than 5 MB. GeM contract PDFs are much smaller.")
    parsed = parse_contract(content)
    _check_seller(parsed)

    _clean_up_pending()
    token = uuid.uuid4().hex
    with open(_path(token), "wb") as handle:
        handle.write(content)

    pending = dict(session.get(_SESSION_KEY) or {})
    pending[token] = {
        "name": os.path.basename(upload.filename or "contract.pdf")[-200:],
        "size": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    session[_SESSION_KEY] = dict(list(pending.items())[-_MAX_PENDING:])
    return token


def pending_path(token: str) -> str | None:
    """Path of an upload this user made and has not saved yet, or None."""

    if token not in (session.get(_SESSION_KEY) or {}):
        return None
    path = _path(token)
    return path if path and os.path.exists(path) else None


def pending_document(token: str) -> dict[str, Any] | None:
    """The `document` argument for create_order(), or None if the token is not usable."""

    path = pending_path(token)
    if path is None:
        return None
    meta = session[_SESSION_KEY][token]
    return {"doc_type": "Contract", "original_name": meta["name"], "stored_name": token,
            "size": meta["size"], "sha256": meta["sha256"]}


def pending_name(token: str) -> str:
    return ((session.get(_SESSION_KEY) or {}).get(token) or {}).get("name", "contract.pdf")


def forget_pending(token: str) -> None:
    pending = dict(session.get(_SESSION_KEY) or {})
    pending.pop(token, None)
    session[_SESSION_KEY] = pending


def document_path(order_id: int, document_id: int) -> tuple[str, str] | None:
    """(path, original file name) of a document kept with an order, or None."""

    row = fetch_one("SELECT StoredName, OriginalName FROM GemOrderDocuments WHERE DocumentID = %s AND GemOrderID = %s;",
                    (document_id, order_id))
    path = _path(row["StoredName"]) if row else None
    if path is None or not os.path.exists(path):
        return None
    return path, row["OriginalName"]


# ---------------------------------------------------------------------------
# Contract -> order form
# ---------------------------------------------------------------------------

def _seller_gstin(parsed: dict[str, Any]) -> str:
    return (parsed["seller"].get("gstin") or "").split(" ")[0].upper()


def _check_seller(parsed: dict[str, Any]) -> None:
    ours = (Config.SELLER_GSTIN or "").upper()
    theirs = _seller_gstin(parsed)
    if ours and theirs and theirs != ours:
        company = parsed["seller"].get("company") or "another seller"
        raise ContractReadError(f"This contract is for {company} (GSTIN {theirs}), not for this business.")


def _money(value: Decimal | None) -> str:
    if value is None:
        return ""
    text = f"{value:.2f}"
    return text[:-3] if text.endswith(".00") else text


def _gstin(value: str | None) -> str:
    value = re.sub(r"\s", "", value or "").upper()
    return value if gst_service.is_valid_gstin(value) else ""


def _phone(value: str | None) -> str:
    digits = re.sub(r"[^\d+]", "", value or "")
    return digits[-15:]


def _bid_type(mode: str) -> str:
    mode = mode.lower()
    if "direct" in mode:
        return "Direct Purchase"
    if "reverse" in mode or re.search(r"\bra\b", mode):
        return "Reverse Auction"
    if "l1" in mode:
        return "L1 Purchase"
    if "bid" in mode:
        return "Bid"
    return "Other" if mode else ""


def _normal(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _match_product(item: str, products: list[dict[str, Any]]) -> int:
    """Index of the contract product a consignee line refers to (by name)."""

    if len(products) == 1 or not item:
        return 0
    wanted = _normal(item)
    for index, product in enumerate(products):
        name = _normal(product["product_name"])
        if name.startswith(wanted) or wanted.startswith(name):
            return index
    return max(range(len(products)),
               key=lambda index: SequenceMatcher(None, wanted, _normal(products[index]["product_name"])).ratio())


def _linked_products(gem_ids: list[str]) -> dict[str, dict[str, Any]]:
    """GeM product id -> active Sridevi product remembered for it."""

    ids = [gem_id for gem_id in set(gem_ids) if gem_id]
    if not ids:
        return {}
    rows = fetch_all(f"""
        SELECT l.GemCatalogueID, c.id, c.product_name, c.brand, c.model, c.gst_percent
        FROM GemProductLinks l JOIN Catalog c ON c.id = l.ProductID
        WHERE c.IsActive = 1 AND l.GemCatalogueID IN ({', '.join(['%s'] * len(ids))});
    """, ids)
    return {row["GemCatalogueID"]: row for row in rows}


def _consignee_form(row: dict[str, Any]) -> dict[str, Any]:
    address = (row.get("address") or "").strip()
    parts = split_address(address)
    gstin = _gstin(row.get("gstin"))
    state = gstin[:2] if gstin[:2] in gst_service.STATE_NAMES else _STATE_CODES.get(parts["state_name"].upper(), "")
    return {
        "name": row.get("designation") or "",
        "contact_person": "",
        "phone": _phone(row.get("phone")),
        "email": row.get("email") or "",
        "gstin": gstin,
        "address": re.sub(r",?\s*India\s*$", "", address),
        "city": "",
        "district": parts["district"].title() if parts["district"].isupper() else parts["district"],
        "state": state,
        "pin": parts["pin"],
        "installation_location": "",
    }


def review(token: str) -> dict[str, Any] | None:
    """
    Read a pending upload again and build the review page: {'form', 'notes',
    'duplicate', 'contract_number'}. None if the token is not this user's.
    """

    path = pending_path(token)
    if path is None:
        return None
    with open(path, "rb") as handle:
        parsed = parse_contract(handle.read())

    notes: list[str] = []
    organisation, buyer, paying = parsed["organisation"], parsed["buyer"], parsed["paying"]
    products, rows = parsed["products"], parsed["consignees"]

    form: dict[str, Any] = {
        "order_number": parsed["contract_number"],
        "contract_number": "",
        "bid_number": parsed["bid_number"],
        "bid_type": _bid_type(parsed["procurement_mode"]),
        "order_date": parsed["generated_date"].isoformat() if parsed["generated_date"] else "",
        "delivery_due_date": "",
        "assigned_to": None,
        "buyer_name": buyer.get("designation") or "",
        "buyer_designation": buyer.get("designation") or "",
        "buyer_organisation": organisation.get("organisation") or "",
        "buyer_org_type": organisation.get("org_type") or "",
        "buyer_ministry": organisation.get("ministry") or "",
        "buyer_department": organisation.get("department") or "",
        "buyer_office_zone": organisation.get("office_zone") or "",
        "buyer_gem_user_id": "",
        "buyer_phone": _phone(buyer.get("phone")),
        "buyer_email": buyer.get("email") or "",
        "buyer_gstin": _gstin(buyer.get("gstin")),
        "buyer_address": buyer.get("address") or "",
        "paying_role": paying.get("role") or "",
        "paying_mode": paying.get("payment_mode") or "",
        "paying_designation": paying.get("designation") or "",
        "paying_email": paying.get("email") or "",
        "paying_gstin": _gstin(paying.get("gstin")),
        "paying_address": paying.get("address") or "",
    }
    if form["buyer_name"]:
        notes.append("GeM contracts give the buyer's designation, not a name, so Buyer name is the designation. "
                     "Change it if you know the officer's name.")
    buyer, matched_by = gem_buyer_service.find_match(form["buyer_email"], form["buyer_gstin"])
    form["buyer_ref"] = gem_buyer_service.buyer_reference(buyer) if buyer else ""
    if buyer:
        notes.append(f"Buyers register: this is {buyer['BuyerName']}, matched by {matched_by}. "
                     "Pick another buyer if this is a different office.")
    else:
        notes.append("Buyers register: no buyer has this email yet, so a new buyer is added when you save. "
                     "If this office is already there under an older email, pick it instead.")
    if not Config.SELLER_GSTIN:
        notes.append("SELLER_GSTIN is not set, so it was not checked that this contract is for this business.")

    if not products:
        notes.append("No product lines could be read. Add them by hand from the PDF.")
    if not rows:
        notes.append("No consignee lines could be read, so the buyer is used as the only consignee. Check against the PDF.")
        rows = [dict(buyer, item=product["product_name"], quantity=product["quantity"], lot="",
                     delivery_start=None, delivery_by=None) for product in products]

    consignees: list[dict[str, Any]] = []
    keys: dict[tuple, int] = {}
    links = _linked_products([product["gem_product_id"] for product in products])
    items: list[dict[str, Any]] = []
    for row in rows:
        key = (row.get("designation"), row.get("address"), row.get("email"))
        if key not in keys:
            consignees.append(_consignee_form(row))
            keys[key] = len(consignees)
        if not products:
            continue
        product = products[_match_product(row.get("item", ""), products)]
        linked = links.get(product["gem_product_id"])
        items.append({
            "catalog": catalog_reference(linked) if linked else "",
            "gem_catalogue_id": product["gem_product_id"],
            "product_name": product["product_name"],
            "brand": product["brand"],
            "model": product["model"],
            "quantity": str(row["quantity"]) if row.get("quantity") else "",
            "unit": product["unit"],
            "unit_price": _money(product["unit_price"]),
            "mrp": _money(product["mrp"]),
            "gst_percent": format_percent(linked["gst_percent"]) if linked and linked["gst_percent"] is not None else "",
            "warranty": (product.get("warranty") or "")[:100],
            "installation_required": bool(product.get("installation")),
            "consignee": keys[key],
            "delivery_start": row["delivery_start"].isoformat() if row.get("delivery_start") else "",
            "delivery_by": row["delivery_by"].isoformat() if row.get("delivery_by") else "",
            "_linked_name": linked["product_name"] if linked else "",
        })

    for position, item in enumerate(items, start=1):
        if item["_linked_name"]:
            notes.append(f"Line {position} was linked to {item.pop('_linked_name')}, as on earlier orders"
                         + (", and its GST rate taken from that product." if item["gst_percent"] else "."))
        else:
            item.pop("_linked_name")
            notes.append(f"Line {position} is not linked to a Sridevi product yet. Pick it, and the next contract "
                         "for this GeM product will link itself.")
        if not item["gst_percent"]:
            notes.append(f"GeM contracts do not print the GST rate. Enter it for line {position}.")
    for product in products:
        if product["tax_breakdown"] and product["tax_breakdown"].upper() != "NA":
            notes.append(f"The contract shows a tax breakdown for {product['product_name'][:60]} "
                         f"({product['tax_breakdown']}). Check that the unit price includes GST.")

    due = [row["delivery_by"] for row in rows if row.get("delivery_by")]
    if due:
        form["delivery_due_date"] = max(due).isoformat()
    lines_total = sum((product["unit_price"] or 0) * (product["quantity"] or 0) for product in products)
    if parsed["total"] is not None and products and lines_total != parsed["total"]:
        notes.append(f"The product lines add up to ₹{lines_total:,} but the contract total is ₹{parsed['total']:,}. "
                     "Check the quantities and prices.")
    ordered = {index: product["quantity"] or 0 for index, product in enumerate(products)}
    for index, product in enumerate(products):
        sent = sum(int(item["quantity"] or 0) for item in items if item["product_name"] == product["product_name"])
        if rows is parsed["consignees"] and sent != ordered[index]:
            notes.append(f"Consignee quantities for {product['product_name'][:60]} add up to {sent}, "
                         f"not the {ordered[index]} ordered. Check the consignee lines.")

    form["consignees"] = consignees or [{}]
    form["items"] = items or [{}]
    return {
        "form": form,
        "notes": notes,
        "duplicate": find_duplicate(parsed["contract_number"]),
        "contract_number": parsed["contract_number"],
    }
