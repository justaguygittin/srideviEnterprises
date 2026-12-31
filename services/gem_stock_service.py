"""
=========================================================
Project : Sridevi Enterprises
File    : gem_stock_service.py
Purpose : Stock for GeM orders: reserving stock for an open order, the
          stock picture on an order, and the "GeM stock needed" list that
          feeds vendor bills.

          A reservation is a hold (migration 028): Catalog.stock_quantity
          does not change and no StockHistory row is written. Free stock
          is stock_quantity minus everything reserved. Stock leaves at
          dispatch, a later stage.

          Only orders in NEEDS_STOCK (gem_order_service: steps before
          "Dispatched", plus On Hold and Dispute / Issue) need or hold
          stock. Moving an order out of those releases its reservations.

          Reserving is per order and done by staff (Purchase area): it
          takes what is free, and the rest is a shortfall. Stock that
          arrives later is never handed out automatically.

          Every reserve and release records a GemOrderActivity row
          ('stock') in the same transaction. Quantities only: no purchase
          cost is read or shown here.

Author  : Srikar
=========================================================
"""

import logging
from collections import defaultdict
from typing import Any

from database.db import fetch_all, transaction
from services.product_service import catalog_reference

logger = logging.getLogger(__name__)


class StockError(ValueError):
    """A reservation request that cannot be carried out; the message is for the user."""


def _orders():
    # Imported here: gem_order_service imports this module.
    from services import gem_order_service
    return gem_order_service


def _placeholders(values) -> str:
    return ", ".join(["%s"] * len(values))


def _rows(cursor) -> list[dict[str, Any]]:
    rows = cursor.fetchall()
    if rows and not isinstance(rows[0], dict):
        names = [column[0] for column in cursor.description]
        rows = [dict(zip(names, row)) for row in rows]
    return rows


def _needed_by_product(cursor, order_id: int) -> dict[int, int]:
    cursor.execute("""
        SELECT ProductID, SUM(Quantity) AS Needed FROM GemOrderItems
        WHERE GemOrderID = %s AND ProductID IS NOT NULL GROUP BY ProductID;
    """, (order_id,))
    return {row["ProductID"]: int(row["Needed"]) for row in _rows(cursor)}


def _held_by_order(cursor, order_id: int) -> dict[int, int]:
    cursor.execute("SELECT ProductID, Quantity FROM GemStockReservations WHERE GemOrderID = %s;", (order_id,))
    return {row["ProductID"]: row["Quantity"] for row in _rows(cursor)}


def _product_names(cursor, product_ids) -> dict[int, str]:
    if not product_ids:
        return {}
    cursor.execute(f"SELECT id, product_name FROM Catalog WHERE id IN ({_placeholders(product_ids)});",
                   tuple(product_ids))
    return {row["id"]: row["product_name"] or f"Product #{row['id']}" for row in _rows(cursor)}


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------

def reserve_order(order_id: int, user_id: int, ip: str | None) -> list[str]:
    """
    Reserve free stock for every linked product on an order, up to what the
    order needs. A hold the order already has counts as available to it, so
    pressing Reserve again only tops up. If stock has since fallen below
    what is held, the hold is lowered to what is really there.

    Returns one line per product whose hold changed (also written to the
    order's history). Raises StockError when the order cannot hold stock
    or nothing changed.
    """

    orders = _orders()
    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT Status FROM GemOrders WHERE GemOrderID = %s FOR UPDATE;", (order_id,))
            order = cursor.fetchone()
            if order is None:
                raise StockError("That order no longer exists.")
            if order["Status"] not in orders.NEEDS_STOCK:
                raise StockError(f'Stock cannot be reserved for an order that is "{order["Status"]}".')

            needed = _needed_by_product(cursor, order_id)
            held = _held_by_order(cursor, order_id)
            if not needed and not held:
                raise StockError("None of this order's products is linked to a Sridevi product. "
                                 "Edit the order and pick the product on each line first.")

            product_ids = sorted(set(needed) | set(held))
            # Lock the products (in id order, so two reservations never
            # deadlock): every reservation of a product waits here, so free
            # stock cannot be handed out twice.
            cursor.execute(f"""
                SELECT id, product_name, stock_quantity, IsActive FROM Catalog
                WHERE id IN ({_placeholders(product_ids)}) ORDER BY id FOR UPDATE;
            """, tuple(product_ids))
            products = {row["id"]: row for row in cursor.fetchall()}
            cursor.execute(f"""
                SELECT ProductID, SUM(Quantity) AS Held FROM GemStockReservations
                WHERE ProductID IN ({_placeholders(product_ids)}) AND GemOrderID <> %s GROUP BY ProductID;
            """, (*product_ids, order_id))
            others = {row["ProductID"]: int(row["Held"]) for row in cursor.fetchall()}

            changes, skipped = [], []
            for product_id in product_ids:
                product = products[product_id]
                name = product["product_name"] or f"Product #{product_id}"
                want = needed.get(product_id, 0)
                old = held.get(product_id, 0)
                if want and not product["IsActive"]:
                    new = 0
                    skipped.append(f"{name} is deactivated, so no stock was reserved for it.")
                else:
                    free = max((product["stock_quantity"] or 0) - others.get(product_id, 0), 0)
                    new = min(want, free)
                if new == old:
                    continue
                if new:
                    cursor.execute("""
                        INSERT INTO GemStockReservations (GemOrderID, ProductID, Quantity, ReservedBy, ReservedAt)
                        VALUES (%s, %s, %s, %s, UTC_TIMESTAMP())
                        ON DUPLICATE KEY UPDATE Quantity = VALUES(Quantity), ReservedBy = VALUES(ReservedBy),
                                                ReservedAt = VALUES(ReservedAt);
                    """, (order_id, product_id, new, user_id))
                else:
                    cursor.execute("DELETE FROM GemStockReservations WHERE GemOrderID = %s AND ProductID = %s;",
                                   (order_id, product_id))
                short = f", {want - new} short" if new < want else ""
                changes.append(f"{name}: reserved {old} → {new} of {want}{short}")

            if not changes:
                short = [products[pid]["product_name"] for pid in needed if held.get(pid, 0) < needed[pid]]
                if skipped:
                    raise StockError(" ".join(skipped))
                if short:
                    raise StockError("There is no free stock to reserve. Add the missing stock with a vendor "
                                     "bill (see GeM stock needed), then reserve again.")
                raise StockError("Everything this order needs is already reserved.")
            orders._log(cursor, order_id, "stock", user_id, ip, detail="\n".join(changes + skipped))
            return changes + skipped
        finally:
            cursor.close()


def release_order(order_id: int, user_id: int, ip: str | None, why: str = "", cursor=None) -> list[str]:
    """
    Give back everything an order holds. With `cursor`, runs inside the
    caller's transaction (status changes); the caller has the order locked.
    Returns the released lines (empty when nothing was held).
    """

    if cursor is None:
        with transaction() as conn:
            own = conn.cursor(dictionary=True)
            try:
                own.execute("SELECT GemOrderID FROM GemOrders WHERE GemOrderID = %s FOR UPDATE;", (order_id,))
                if own.fetchone() is None:
                    raise StockError("That order no longer exists.")
                released = release_order(order_id, user_id, ip, why, cursor=own)
                if not released:
                    raise StockError("This order has no reserved stock.")
                return released
            finally:
                own.close()

    held = _held_by_order(cursor, order_id)
    if not held:
        return []
    names = _product_names(cursor, list(held))
    cursor.execute("DELETE FROM GemStockReservations WHERE GemOrderID = %s;", (order_id,))
    lines = [f"{names.get(pid, f'Product #{pid}')}: released {quantity}" for pid, quantity in sorted(held.items())]
    detail = "\n".join(([why] if why else []) + lines)
    _orders()._log(cursor, order_id, "stock", user_id, ip, detail=detail)
    return lines


def trim_after_edit(cursor, order_id: int) -> list[str]:
    """
    After an order's lines were replaced: lower holds to what the order now
    needs, and drop holds on products no longer on it. Returns lines for
    the edit's history entry (the caller logs them).
    """

    held = _held_by_order(cursor, order_id)
    if not held:
        return []
    needed = _needed_by_product(cursor, order_id)
    names = _product_names(cursor, list(held))
    changes = []
    for product_id, quantity in sorted(held.items()):
        want = needed.get(product_id, 0)
        if quantity <= want:
            continue
        if want:
            cursor.execute("UPDATE GemStockReservations SET Quantity = %s WHERE GemOrderID = %s AND ProductID = %s;",
                           (want, order_id, product_id))
        else:
            cursor.execute("DELETE FROM GemStockReservations WHERE GemOrderID = %s AND ProductID = %s;",
                           (order_id, product_id))
        changes.append(f"Reserved stock of {names.get(product_id, f'Product #{product_id}')}: {quantity} → {want}")
    return changes


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

def reserved_totals(product_ids=None) -> dict[int, int]:
    """Units held by GeM orders, per product (all products, or the ones given)."""

    if product_ids is not None:
        product_ids = list(product_ids)
        if not product_ids:
            return {}
        rows = fetch_all(f"""
            SELECT ProductID, SUM(Quantity) AS Held FROM GemStockReservations
            WHERE ProductID IN ({_placeholders(product_ids)}) GROUP BY ProductID;
        """, tuple(product_ids))
    else:
        rows = fetch_all("SELECT ProductID, SUM(Quantity) AS Held FROM GemStockReservations GROUP BY ProductID;")
    return {row["ProductID"]: int(row["Held"]) for row in rows}


def over_reserved(product_ids) -> list[dict[str, Any]]:
    """Products among these whose stock is now below what GeM orders hold."""

    totals = reserved_totals(product_ids)
    if not totals:
        return []
    rows = fetch_all(f"SELECT id, product_name, stock_quantity FROM Catalog WHERE id IN ({_placeholders(totals)});",
                     tuple(totals))
    return [{"id": row["id"], "name": row["product_name"], "stock": row["stock_quantity"] or 0,
             "reserved": totals[row["id"]]}
            for row in rows if (row["stock_quantity"] or 0) < totals[row["id"]]]


def stock_warning(product_ids) -> str | None:
    """The 'dips into GeM reservations' warning for a stock screen, or None."""

    problems = over_reserved(product_ids)
    if not problems:
        return None
    parts = [f"{row['name']}: {row['stock']} in stock, {row['reserved']} reserved" for row in problems]
    return ("Stock is now below what GeM orders have reserved (" + "; ".join(parts) +
            "). Those orders will show a shortfall; see GeM stock needed.")


def order_stock(order: dict[str, Any]) -> dict[str, Any]:
    """
    The stock picture for one order (get_order() output): per product the
    quantity needed, held, in stock and free; and on each item its share of
    the hold ('reserved') and what is still missing ('short'). Lines are
    filled in position order.
    """

    orders = _orders()
    needs_stock = order["Status"] in orders.NEEDS_STOCK
    held = {row["ProductID"]: row for row in fetch_all("""
        SELECT r.ProductID, r.Quantity, r.ReservedAt, {person} AS PersonName
        FROM GemStockReservations r WHERE r.GemOrderID = %s;
    """.format(person=orders._PERSON.format("r.ReservedBy")), (order["GemOrderID"],))}

    needed: dict[int, int] = defaultdict(int)
    for item in order["items"]:
        if item["ProductID"]:
            needed[item["ProductID"]] += item["Quantity"]
    product_ids = sorted(set(needed) | set(held))
    catalog = {}
    if product_ids:
        catalog = {row["id"]: row for row in fetch_all(f"""
            SELECT id, product_name, brand, model, stock_quantity, IsActive FROM Catalog
            WHERE id IN ({_placeholders(product_ids)});
        """, tuple(product_ids))}
    totals = reserved_totals(product_ids)

    left = {pid: held[pid]["Quantity"] for pid in held}
    for item in order["items"]:
        if not item["ProductID"]:
            item["reserved"], item["short"] = 0, 0
            continue
        share = min(item["Quantity"], left.get(item["ProductID"], 0))
        left[item["ProductID"]] = left.get(item["ProductID"], 0) - share
        item["reserved"], item["short"] = share, item["Quantity"] - share

    products = []
    for product_id in product_ids:
        row = catalog.get(product_id, {})
        stock = row.get("stock_quantity") or 0
        hold = held[product_id]["Quantity"] if product_id in held else 0
        free = max(stock - totals.get(product_id, 0), 0)
        want = needed.get(product_id, 0)
        products.append({
            "id": product_id, "name": row.get("product_name") or f"Product #{product_id}",
            "brand": row.get("brand"), "model": row.get("model"), "active": bool(row.get("IsActive")),
            "needed": want, "reserved": hold, "short": max(want - hold, 0), "stock": stock, "free": free,
            "can_take": min(max(want - hold, 0), free) if row.get("IsActive") else 0,
            "reserved_by": held[product_id]["PersonName"] if product_id in held else None,
            "reserved_at": held[product_id]["ReservedAt"] if product_id in held else None,
        })
    return {
        "needs_stock": needs_stock,
        "products": products,
        "unlinked": [item for item in order["items"] if not item["ProductID"]],
        "held": sum(p["reserved"] for p in products),
        "short": sum(p["short"] for p in products),
        "can_reserve": needs_stock and any(p["can_take"] for p in products),
        "can_release": bool(held),
    }


def get_stock_needed(show: str = "short") -> dict[str, Any]:
    """
    The 'GeM stock needed' list: every Sridevi product on an open order
    that needs stock (NEEDS_STOCK), with needed / in stock / reserved /
    free and how many to buy (needed beyond what is in stock), plus the
    orders behind each. `show` = 'short' (to buy, or free stock waiting to
    be reserved) or 'all'. Also lists order lines not linked to a product,
    which cannot be counted.
    """

    orders = _orders()
    statuses = tuple(orders.NEEDS_STOCK)
    lines = fetch_all(f"""
        SELECT i.ProductID, i.Quantity, i.ProductName, i.GemCatalogueID, o.GemOrderID, o.OrderNumber,
               o.Status, o.DeliveryDueDate
        FROM GemOrderItems i JOIN GemOrders o ON o.GemOrderID = i.GemOrderID
        WHERE o.Status IN ({_placeholders(statuses)})
        ORDER BY o.DeliveryDueDate IS NULL, o.DeliveryDueDate, o.OrderNumber, i.Position;
    """, statuses)
    holds = fetch_all(f"""
        SELECT r.GemOrderID, r.ProductID, r.Quantity FROM GemStockReservations r
        JOIN GemOrders o ON o.GemOrderID = r.GemOrderID WHERE o.Status IN ({_placeholders(statuses)});
    """, statuses)
    held = {(row["GemOrderID"], row["ProductID"]): row["Quantity"] for row in holds}

    by_product: dict[int, dict[str, Any]] = {}
    unlinked = []
    for line in lines:
        if not line["ProductID"]:
            unlinked.append(line)
            continue
        entry = by_product.setdefault(line["ProductID"], {"needed": 0, "orders": {}})
        entry["needed"] += line["Quantity"]
        order = entry["orders"].setdefault(line["GemOrderID"], {
            "id": line["GemOrderID"], "number": line["OrderNumber"], "status": line["Status"],
            "due": line["DeliveryDueDate"], "needed": 0,
            "reserved": held.get((line["GemOrderID"], line["ProductID"]), 0),
        })
        order["needed"] += line["Quantity"]

    catalog = {}
    if by_product:
        catalog = {row["id"]: row for row in fetch_all(f"""
            SELECT id, product_name, brand, model, gst_percent, stock_quantity, IsActive FROM Catalog
            WHERE id IN ({_placeholders(by_product)});
        """, tuple(by_product))}
    totals = reserved_totals(by_product)

    products = []
    for product_id, entry in by_product.items():
        row = catalog.get(product_id, {})
        stock = row.get("stock_quantity") or 0
        reserved = sum(order["reserved"] for order in entry["orders"].values())
        free = max(stock - totals.get(product_id, 0), 0)
        unreserved = entry["needed"] - reserved
        product = {
            "id": product_id, "name": row.get("product_name") or f"Product #{product_id}",
            "brand": row.get("brand"), "model": row.get("model"), "active": bool(row.get("IsActive")),
            "gst_percent": row.get("gst_percent"), "needed": entry["needed"], "stock": stock,
            "reserved": reserved, "free": free, "to_buy": max(entry["needed"] - stock, 0),
            "to_reserve": min(unreserved, free),
            "orders": [dict(order, short=order["needed"] - order["reserved"]) for order in entry["orders"].values()],
        }
        product["reference"] = catalog_reference({"id": product_id, "product_name": product["name"],
                                                  "brand": product["brand"], "model": product["model"]})
        products.append(product)

    products.sort(key=lambda p: (-p["to_buy"], -p["to_reserve"], p["name"].lower()))
    summary = {
        "products": len(products),
        "to_buy_products": sum(1 for p in products if p["to_buy"]),
        "to_buy_units": sum(p["to_buy"] for p in products),
        "to_reserve_products": sum(1 for p in products if p["to_reserve"]),
        "unlinked": len(unlinked),
        "orders": len({line["GemOrderID"] for line in lines}),
    }
    if show != "all":
        products = [p for p in products if p["to_buy"] or p["to_reserve"]]
    return {"products": products, "unlinked": unlinked, "summary": summary}


def bill_items_to_buy() -> list[dict[str, str]]:
    """Vendor bill form rows for every active product GeM orders are short of (Admin: prices left empty)."""

    rows = []
    for product in get_stock_needed()["products"]:
        if not product["to_buy"] or not product["active"]:
            continue
        gst = product["gst_percent"]
        rows.append({
            "kind": "product",
            "catalog": product["reference"],
            "description": "",
            "hsn": "",
            "quantity": str(product["to_buy"]),
            "unit_price": "",
            "gst_percent": _orders().format_percent(gst) if gst is not None else "",
        })
    return rows
