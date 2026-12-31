"""
=========================================================
Project : Sridevi Enterprises
File    : test_gem_stock.py
Purpose : Tests for stock on GeM orders: reserving free stock per order
          (a hold - the stock count never changes), shortfalls, releasing
          on dispatch / cancel / by hand, trimming on edit, the GeM stock
          needed page, the prefilled vendor bill and the stock-out warning.

          SAFETY: refuses to run unless DB_HOST is a local address. Creates
          only gemstocktest_ accounts and products, orders numbered
          GEMSTOCKTEST-... and the buyers those accounts create; deletes
          them afterwards and asserts existing orders, reservations and
          stock are unchanged. All details are made up.

Run     : python -m unittest tests.test_gem_stock -v

Author  : Srikar
=========================================================
"""

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import Config  # noqa: E402

if Config.DB_HOST not in ("127.0.0.1", "localhost", "::1"):
    raise SystemExit("Refusing to run: these tests only run against a local development database.")

from app import app  # noqa: E402
from database.db import execute, fetch_all, fetch_one  # noqa: E402
from services import gem_stock_service  # noqa: E402
from services.product_service import catalog_reference  # noqa: E402

PREFIX = "gemstocktest_"
ORDER = "GEMSTOCKTEST-"
CSRF = "test-csrf"


def _test_products():
    return fetch_all("SELECT id FROM Catalog WHERE product_name LIKE %s;", (PREFIX + "%",))


def _delete_orders():
    for order in fetch_all("SELECT GemOrderID FROM GemOrders WHERE OrderNumber LIKE %s;", (ORDER + "%",)):
        for table in ("GemStockReservations", "GemOrderNotes", "GemOrderActivity", "GemOrderItems",
                      "GemOrderConsignees", "GemOrders"):
            execute(f"DELETE FROM {table} WHERE GemOrderID = %s;", (order["GemOrderID"],))
    for user in fetch_all("SELECT UserID FROM Users WHERE Username LIKE %s;", (PREFIX + "%",)):
        execute("DELETE e FROM GemBuyerEmails e JOIN GemBuyers b ON b.BuyerID = e.BuyerID WHERE b.CreatedBy = %s;",
                (user["UserID"],))
        execute("DELETE FROM GemBuyers WHERE CreatedBy = %s;", (user["UserID"],))
        execute("DELETE FROM GemProductLinks WHERE UpdatedBy = %s;", (user["UserID"],))


def _cleanup():
    _delete_orders()
    for product in _test_products():
        execute("DELETE FROM StockHistory WHERE ProductID = %s;", (product["id"],))
        execute("DELETE FROM Catalog WHERE id = %s;", (product["id"],))
    users = fetch_all("SELECT UserID FROM Users WHERE Username LIKE %s;", (PREFIX + "%",))
    for user in users:
        execute("DELETE FROM GemAccess WHERE UserID = %s;", (user["UserID"],))
        execute("DELETE FROM Employees WHERE UserID = %s;", (user["UserID"],))
    for user in users:
        execute("DELETE FROM Users WHERE UserID = %s;", (user["UserID"],))


def _snapshot():
    return (fetch_all("SELECT GemOrderID, Status, UpdatedAt FROM GemOrders ORDER BY GemOrderID;"),
            fetch_all("SELECT * FROM GemStockReservations ORDER BY GemOrderID, ProductID;"),
            fetch_all("SELECT id, stock_quantity FROM Catalog WHERE product_name NOT LIKE %s OR product_name IS NULL "
                      "ORDER BY id;", (PREFIX + "%",)),
            fetch_one("SELECT COUNT(*) AS total FROM StockHistory;")["total"])


class GemStockTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        app.config["SESSION_COOKIE_SECURE"] = False
        if fetch_one("SHOW TABLES LIKE 'GemStockReservations';") is None:
            raise unittest.SkipTest("Migration 028 is not applied to the local database.")
        _cleanup()
        cls.existing = _snapshot()
        cls.user_ids = {}
        for name, role in (("Admin", "Admin"), ("Buyer", "Employee"), ("Staff", "Employee"),
                           ("Outsider", "Employee")):
            execute("INSERT INTO Users (Username, Password, Role) VALUES (%s, %s, %s);", (PREFIX + name, "!", role))
            cls.user_ids[name] = fetch_one("SELECT UserID FROM Users WHERE Username = %s;", (PREFIX + name,))["UserID"]
        execute("INSERT INTO Employees (UserID, Name) VALUES (%s, %s);", (cls.user_ids["Admin"], PREFIX + "Admin"))
        execute("INSERT INTO GemAccess (UserID, Purchase, UpdatedBy, UpdatedAt) VALUES (%s, 1, %s, UTC_TIMESTAMP());",
                (cls.user_ids["Buyer"], cls.user_ids["Admin"]))
        execute("INSERT INTO GemAccess (UserID, Logistics, UpdatedBy, UpdatedAt) VALUES (%s, 1, %s, UTC_TIMESTAMP());",
                (cls.user_ids["Staff"], cls.user_ids["Admin"]))

    @classmethod
    def tearDownClass(cls):
        _cleanup()
        assert _snapshot() == cls.existing, "Existing GeM orders, reservations or stock were modified!"

    def setUp(self):
        _delete_orders()
        for product in _test_products():
            execute("DELETE FROM StockHistory WHERE ProductID = %s;", (product["id"],))
            execute("DELETE FROM Catalog WHERE id = %s;", (product["id"],))
        self.products = {}
        for key, stock in (("fan", 5), ("light", 0), ("pump", 2)):
            execute("INSERT INTO Catalog (product_name, brand, model, gst_percent, stock_quantity, IsActive) "
                    "VALUES (%s, 'Testbrand', 'T1', 18.00, %s, 1);", (PREFIX + key, stock))
            self.products[key] = fetch_one("SELECT id, product_name, brand, model FROM Catalog "
                                           "WHERE product_name = %s;", (PREFIX + key,))
        self.admin = self._client("Admin", "Admin")
        self.buyer = self._client("Buyer", "Employee")
        self.staff = self._client("Staff", "Employee")
        self.outsider = self._client("Outsider", "Employee")

    # -- helpers -------------------------------------------------------------

    def _client(self, name, role):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.update(_csrf_token=CSRF, UserID=self.user_ids[name], Role=role, Username=PREFIX + name,
                        SessionEpoch=0)
        return client

    @staticmethod
    def _flashes(client):
        with client.session_transaction() as sess:
            return [message for _, message in sess.pop("_flashes", [])]

    def _ref(self, key):
        return catalog_reference(self.products[key])

    def _order_form(self, number, lines, **changes):
        """lines: [(product key or None, quantity), ...]"""

        form = {
            "csrf_token": CSRF, "order_number": ORDER + number, "order_date": "2026-12-01",
            "delivery_due_date": "2027-01-15",
            "buyer_name": "Stores Officer", "buyer_organisation": "Test Office",
            "buyer_email": f"stores.{number.lower()}@example.test",
            "consignee-1-name": "Test Office", "consignee-1-address": "1 Test Road", "consignee-1-city": "Testpur",
            "consignee-1-state": "36", "consignee-1-pin": "500001",
        }
        for position, (key, quantity) in enumerate(lines, start=1):
            form.update({
                f"item-{position}-product_name": f"GeM item {position}",
                f"item-{position}-catalog": self._ref(key) if key else "",
                f"item-{position}-quantity": str(quantity), f"item-{position}-unit_price": "1180",
                f"item-{position}-gst_percent": "18", f"item-{position}-consignee": "1",
            })
        form.update(changes)
        return form

    def _add_order(self, number, lines):
        response = self.buyer.post("/employee/gem/orders/add", data=self._order_form(number, lines))
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:2000])
        self._flashes(self.buyer)
        return fetch_one("SELECT * FROM GemOrders WHERE OrderNumber = %s;", (ORDER + number,))["GemOrderID"]

    def _reserve(self, order_id, client=None):
        client = client or self.buyer
        response = client.post(f"/employee/gem/orders/{order_id}/stock/reserve", data={"csrf_token": CSRF})
        return response, self._flashes(client)

    def _held(self, order_id):
        return {row["ProductID"]: row["Quantity"] for row in
                fetch_all("SELECT ProductID, Quantity FROM GemStockReservations WHERE GemOrderID = %s;", (order_id,))}

    def _stock(self, key):
        return fetch_one("SELECT stock_quantity FROM Catalog WHERE id = %s;", (self.products[key]["id"],))["stock_quantity"]

    def _set_stock(self, key, quantity):
        execute("UPDATE Catalog SET stock_quantity = %s WHERE id = %s;", (quantity, self.products[key]["id"]))

    def _status(self, order_id, status, client=None, reason="test"):
        client = client or self.admin
        current = fetch_one("SELECT Status FROM GemOrders WHERE GemOrderID = %s;", (order_id,))["Status"]
        client.post(f"/employee/gem/orders/{order_id}/status",
                    data={"csrf_token": CSRF, "current_status": current, "status": status, "reason": reason})
        return self._flashes(client)

    # -- access --------------------------------------------------------------

    def test_access(self):
        order_id = self._add_order("ACC", [("fan", 1)])
        self.assertEqual(self.outsider.get("/employee/gem/stock").status_code, 403)
        self.assertEqual(self.staff.get("/employee/gem/stock").status_code, 200)
        self.assertEqual(self._reserve(order_id, self.outsider)[0].status_code, 403)
        self.assertEqual(self._reserve(order_id, self.staff)[0].status_code, 403, "Reserving needs Purchase access")
        self.assertEqual(self.staff.post(f"/employee/gem/orders/{order_id}/stock/release",
                                         data={"csrf_token": CSRF}).status_code, 403)
        self.assertEqual(self._held(order_id), {})
        response = self.buyer.post(f"/employee/gem/orders/{order_id}/stock/reserve", data={"csrf_token": "wrong"})
        self.assertEqual(self._held(order_id), {}, "A bad CSRF token must not reserve")
        self.assertIn(response.status_code, (302, 400, 403))

    # -- reserving -----------------------------------------------------------

    def test_reserve_holds_free_stock_without_moving_it(self):
        history = fetch_one("SELECT COUNT(*) AS total FROM StockHistory;")["total"]
        first = self._add_order("A", [("fan", 3)])
        second = self._add_order("B", [("fan", 4), ("light", 2)])

        response, flashes = self._reserve(first)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._held(first), {self.products["fan"]["id"]: 3})
        self.assertIn("reserved 0 → 3 of 3", flashes[0])

        _, flashes = self._reserve(second)
        self.assertEqual(self._held(second), {self.products["fan"]["id"]: 2}, "Only the 2 free units are left")
        self.assertIn("2 short", flashes[0])

        self.assertEqual(self._stock("fan"), 5, "A reservation is a hold: the stock count does not change")
        self.assertEqual(fetch_one("SELECT COUNT(*) AS total FROM StockHistory;")["total"], history,
                         "Reserving writes no stock history")
        activity = fetch_all("SELECT * FROM GemOrderActivity WHERE GemOrderID = %s AND ActivityType = 'stock';",
                             (second,))
        self.assertEqual(len(activity), 1)
        self.assertIn(PREFIX + "fan", activity[0]["Detail"])

        page = self.buyer.get(f"/employee/gem/orders/{second}").get_data(as_text=True)
        self.assertIn("Stock reservation", page)
        self.assertIn("2 of 4 reserved", page)
        self.assertIn("No stock reserved", page, "The light line has nothing reserved")

    def test_new_stock_is_not_handed_out_automatically(self):
        first = self._add_order("A", [("pump", 4)])
        self._reserve(first)
        self.assertEqual(self._held(first), {self.products["pump"]["id"]: 2})
        self._set_stock("pump", 10)
        self.assertEqual(self._held(first), {self.products["pump"]["id"]: 2}, "Nothing changes until staff reserve")
        _, flashes = self._reserve(first)
        self.assertEqual(self._held(first), {self.products["pump"]["id"]: 4}, "Reserving again tops up")
        self.assertIn("reserved 2 → 4 of 4", flashes[0])
        _, flashes = self._reserve(first)
        self.assertIn("already reserved", flashes[0])

    def test_hold_is_lowered_when_stock_fell(self):
        order_id = self._add_order("A", [("fan", 5)])
        self._reserve(order_id)
        self._set_stock("fan", 3)
        self._reserve(order_id)
        self.assertEqual(self._held(order_id), {self.products["fan"]["id"]: 3})

    def test_nothing_to_reserve_messages(self):
        unlinked = self._add_order("U", [(None, 2)])
        _, flashes = self._reserve(unlinked)
        self.assertIn("linked to a Sridevi product", flashes[0])
        empty = self._add_order("E", [("light", 2)])
        _, flashes = self._reserve(empty)
        self.assertIn("no free stock", flashes[0])
        self.assertEqual(self._held(empty), {})

    def test_deactivated_product_is_not_reserved(self):
        order_id = self._add_order("D", [("fan", 2)])
        execute("UPDATE Catalog SET IsActive = 0 WHERE id = %s;", (self.products["fan"]["id"],))
        _, flashes = self._reserve(order_id)
        self.assertIn("deactivated", flashes[0])
        self.assertEqual(self._held(order_id), {})

    def test_only_orders_that_need_stock_can_reserve(self):
        order_id = self._add_order("S", [("fan", 1)])
        self._status(order_id, "Dispatched")
        _, flashes = self._reserve(order_id)
        self.assertIn('"Dispatched"', flashes[0])
        self.assertEqual(self._held(order_id), {})

    # -- releasing -----------------------------------------------------------

    def test_status_changes_release_or_keep(self):
        order_id = self._add_order("R", [("fan", 2)])
        self._reserve(order_id)
        self._status(order_id, "Procurement Pending")
        self.assertEqual(self._held(order_id), {self.products["fan"]["id"]: 2}, "Still before dispatch: kept")
        self._status(order_id, "On Hold")
        self.assertEqual(self._held(order_id), {self.products["fan"]["id"]: 2}, "On Hold keeps the stock")
        flashes = self._status(order_id, "Dispatched")
        self.assertEqual(self._held(order_id), {})
        self.assertTrue(any("released" in message for message in flashes))
        self.assertEqual(self._stock("fan"), 5, "Releasing does not move stock either")
        activity = fetch_one("SELECT Detail FROM GemOrderActivity WHERE GemOrderID = %s AND ActivityType = 'stock' "
                             "ORDER BY ActivityID DESC LIMIT 1;", (order_id,))
        self.assertIn('moved to "Dispatched"', activity["Detail"])

    def test_cancel_releases(self):
        order_id = self._add_order("C", [("fan", 2)])
        self._reserve(order_id)
        self._status(order_id, "Cancelled")
        self.assertEqual(self._held(order_id), {})

    def test_release_by_hand(self):
        order_id = self._add_order("H", [("fan", 2)])
        self._reserve(order_id)
        self.buyer.post(f"/employee/gem/orders/{order_id}/stock/release", data={"csrf_token": CSRF})
        self.assertIn("released", self._flashes(self.buyer)[0])
        self.assertEqual(self._held(order_id), {})
        self.buyer.post(f"/employee/gem/orders/{order_id}/stock/release", data={"csrf_token": CSRF})
        self.assertIn("no reserved stock", self._flashes(self.buyer)[0])

    # -- editing -------------------------------------------------------------

    def test_edit_trims_holds(self):
        order_id = self._add_order("T", [("fan", 3), ("pump", 2)])
        self._reserve(order_id)
        self.assertEqual(self._held(order_id), {self.products["fan"]["id"]: 3, self.products["pump"]["id"]: 2})
        updated = str(fetch_one("SELECT UpdatedAt FROM GemOrders WHERE GemOrderID = %s;", (order_id,))["UpdatedAt"])
        form = self._order_form("T", [("fan", 1)], updated_at=updated)
        response = self.buyer.post(f"/employee/gem/orders/{order_id}/edit", data=form)
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:2000])
        self.assertEqual(self._held(order_id), {self.products["fan"]["id"]: 1})
        detail = fetch_one("SELECT Detail FROM GemOrderActivity WHERE GemOrderID = %s AND ActivityType = 'edited';",
                           (order_id,))["Detail"]
        self.assertIn(f"Reserved stock of {PREFIX}fan: 3 → 1", detail)
        self.assertIn(f"Reserved stock of {PREFIX}pump: 2 → 0", detail)

    # -- stock needed page and vendor bill -----------------------------------

    def test_stock_needed(self):
        first = self._add_order("A", [("fan", 4), ("light", 3), (None, 1)])
        self._add_order("B", [("fan", 3), ("pump", 1)])
        self._reserve(first)

        needed = gem_stock_service.get_stock_needed("all")
        mine = {p["id"]: p for p in needed["products"] if p["name"].startswith(PREFIX)}
        fan, light, pump = (mine[self.products[key]["id"]] for key in ("fan", "light", "pump"))
        self.assertEqual((fan["needed"], fan["stock"], fan["reserved"], fan["free"], fan["to_buy"], fan["to_reserve"]),
                         (7, 5, 4, 1, 2, 1))
        self.assertEqual((light["to_buy"], light["to_reserve"]), (3, 0))
        self.assertEqual((pump["to_buy"], pump["to_reserve"]), (0, 1))
        self.assertEqual([o["number"] for o in fan["orders"]], [ORDER + "A", ORDER + "B"])
        self.assertTrue(any(line["OrderNumber"] == ORDER + "A" for line in needed["unlinked"]))

        page = self.staff.get("/employee/gem/stock").get_data(as_text=True)
        self.assertIn(PREFIX + "light", page)
        self.assertIn("Lines not linked", page)
        self.assertNotIn("New vendor bill", page, "Vendor bills are Admin only")
        self.assertIn("New vendor bill", self.admin.get("/employee/gem/stock").get_data(as_text=True))

        self._set_stock("pump", 0)
        self._reserve(first)  # nothing changes for A; pump is B's
        short_only = {p["id"] for p in gem_stock_service.get_stock_needed()["products"]}
        self.assertIn(self.products["pump"]["id"], short_only)

    def test_prefilled_vendor_bill(self):
        self._add_order("A", [("fan", 7), ("light", 3)])
        page = self.admin.get("/employee/vendor-bills/add?gem_shortfall=1").get_data(as_text=True)
        self.assertIn("GeM stock needed", page)
        self.assertIn(self._ref("fan"), page)
        self.assertIn(self._ref("light"), page)
        self.assertEqual(self.staff.get("/employee/vendor-bills/add?gem_shortfall=1").status_code, 403)
        rows = {row["catalog"]: row for row in gem_stock_service.bill_items_to_buy()}
        self.assertEqual(rows[self._ref("fan")]["quantity"], "2")
        self.assertEqual(rows[self._ref("light")]["quantity"], "3")
        self.assertEqual(rows[self._ref("fan")]["unit_price"], "", "Rates are left for the Admin")

    # -- stock out warning ---------------------------------------------------

    def test_stock_out_below_reserved_warns(self):
        order_id = self._add_order("W", [("fan", 4)])
        self._reserve(order_id)
        page = self.admin.get("/employee/inventory/transaction").get_data(as_text=True)
        products = json.loads(re.search(r"var products = (\[.*?\]);\n", page, re.S).group(1))
        fan = next(p for p in products if p["id"] == self.products["fan"]["id"])
        self.assertEqual(fan["gem_reserved"], 4)
        response = self.admin.post("/employee/inventory/transaction", data={
            "csrf_token": CSRF, "product_id": str(self.products["fan"]["id"]), "transaction_type": "stock_out",
            "quantity_input": "3", "reason": "Test sale",
        })
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:2000])
        flashes = self._flashes(self.admin)
        self.assertTrue(any("below what GeM orders have reserved" in message for message in flashes), flashes)
        self.assertEqual(self._stock("fan"), 2, "Warn only: the stock out still happens")
        self.assertEqual(self._held(order_id), {self.products["fan"]["id"]: 4})


if __name__ == "__main__":
    unittest.main()
