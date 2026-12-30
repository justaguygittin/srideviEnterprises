"""
=========================================================
Project : Sridevi Enterprises
File    : test_gem.py
Purpose : Tests for the GeM module stage 1: GeM access, orders,
          statuses, notes and history.

          SAFETY: refuses to run unless DB_HOST is a local address. Creates
          only gemtest_ accounts and orders numbered GEMTEST-..., deletes
          them afterwards, and asserts every existing GeM order and GeM
          access row is unchanged. Buyer details here are made up.

Run     : python -m unittest tests.test_gem -v

Author  : Srikar
=========================================================
"""

import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import Config  # noqa: E402

if Config.DB_HOST not in ("127.0.0.1", "localhost", "::1"):
    raise SystemExit("Refusing to run: these tests only run against a local development database.")

from app import app  # noqa: E402
from database.db import execute, fetch_all, fetch_one  # noqa: E402
from services import gem_order_service  # noqa: E402

PREFIX = "gemtest_"
ORDER = "GEMTEST-"
SELLER_STATE = (Config.SELLER_GSTIN or "")[:2]
# A state different from the seller's, for the IGST case.
OTHER_STATE = "29" if SELLER_STATE != "29" else "27"


def _delete_buyers():
    """Buyers created by this file's test accounts (after their orders are gone)."""

    for user in fetch_all("SELECT UserID FROM Users WHERE Username LIKE %s;", (PREFIX + "%",)):
        execute("DELETE e FROM GemBuyerEmails e JOIN GemBuyers b ON b.BuyerID = e.BuyerID WHERE b.CreatedBy = %s;",
                (user["UserID"],))
        execute("DELETE FROM GemBuyers WHERE CreatedBy = %s;", (user["UserID"],))


def _cleanup():
    for order in fetch_all("SELECT GemOrderID FROM GemOrders WHERE OrderNumber LIKE %s;", (ORDER + "%",)):
        for table in ("GemOrderNotes", "GemOrderActivity", "GemOrderItems", "GemOrderConsignees", "GemOrders"):
            execute(f"DELETE FROM {table} WHERE GemOrderID = %s;", (order["GemOrderID"],))
    _delete_buyers()
    users = fetch_all("SELECT UserID FROM Users WHERE Username LIKE %s;", (PREFIX + "%",))
    for user in users:
        execute("DELETE FROM GemAccess WHERE UserID = %s;", (user["UserID"],))
    for user in users:
        execute("DELETE FROM Users WHERE UserID = %s;", (user["UserID"],))


def _snapshot():
    return (fetch_all("SELECT * FROM GemOrders ORDER BY GemOrderID;"),
            fetch_all("SELECT * FROM GemAccess ORDER BY UserID;"),
            fetch_all("SELECT * FROM GemBuyers ORDER BY BuyerID;"))


class GemTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        app.config["SESSION_COOKIE_SECURE"] = False
        if fetch_one("SHOW TABLES LIKE 'GemOrders';") is None:
            raise unittest.SkipTest("Migrations 023 and 024 are not applied to the local database.")
        _cleanup()
        cls.existing = _snapshot()
        cls.user_ids = {}
        # name -> Users.Role. Passwords are never used: sessions are set directly.
        for name, role in (("Admin", "Admin"), ("Outsider", "Employee"), ("Orders", "Employee"),
                           ("Logistics", "Employee")):
            execute("INSERT INTO Users (Username, Password, Role) VALUES (%s, %s, %s);", (PREFIX + name, "!", role))
            cls.user_ids[name] = fetch_one("SELECT UserID FROM Users WHERE Username = %s;", (PREFIX + name,))["UserID"]
        cls.catalog_product = fetch_one(
            "SELECT id, product_name, brand, model FROM Catalog WHERE IsActive = 1 AND product_name <> '' LIMIT 1;"
        )
        cls.inactive_product = fetch_one(
            "SELECT id, product_name, brand, model FROM Catalog WHERE IsActive = 0 AND product_name <> '' LIMIT 1;"
        )

    @classmethod
    def tearDownClass(cls):
        _cleanup()
        assert _snapshot() == cls.existing, "Existing GeM orders or GeM access were modified!"

    def setUp(self):
        for order in fetch_all("SELECT GemOrderID FROM GemOrders WHERE OrderNumber LIKE %s;", (ORDER + "%",)):
            for table in ("GemOrderNotes", "GemOrderActivity", "GemOrderItems", "GemOrderConsignees", "GemOrders"):
                execute(f"DELETE FROM {table} WHERE GemOrderID = %s;", (order["GemOrderID"],))
        _delete_buyers()
        for name in ("Outsider", "Orders", "Logistics"):
            execute("DELETE FROM GemAccess WHERE UserID = %s;", (self.user_ids[name],))
        admin = self.user_ids["Admin"]
        execute("INSERT INTO GemAccess (UserID, UpdatedBy, UpdatedAt) VALUES (%s, %s, UTC_TIMESTAMP());",
                (self.user_ids["Orders"], admin))
        execute("INSERT INTO GemAccess (UserID, Logistics, UpdatedBy, UpdatedAt) VALUES (%s, 1, %s, UTC_TIMESTAMP());",
                (self.user_ids["Logistics"], admin))
        self.admin = self._client("Admin")
        self.outsider = self._client("Outsider")
        self.orders = self._client("Orders")
        self.logistics = self._client("Logistics")

    def _client(self, name):
        client = app.test_client()
        role = "Admin" if name == "Admin" else "Employee"
        with client.session_transaction() as sess:
            sess.update(_csrf_token="test-csrf", UserID=self.user_ids[name], Role=role,
                        Username=PREFIX + name, SessionEpoch=0)
        return client

    @staticmethod
    def _clear_flashes(client):
        with client.session_transaction() as sess:
            return [message for _, message in sess.pop("_flashes", [])]

    def _form(self, number="001", **changes):
        form = {
            "csrf_token": "test-csrf", "order_number": ORDER + number, "contract_number": "C-1",
            "bid_number": "GEM/2026/B/1", "bid_type": "Bid", "order_date": "2026-12-01",
            "delivery_due_date": "2026-12-31", "buyer_name": "Test Buyer", "buyer_organisation": "Test Dept",
            "buyer_phone": "+91 98765 43210", "buyer_email": "buyer@example.test",
            "consignee-1-name": "Office A", "consignee-1-address": "1 Test Road", "consignee-1-state": OTHER_STATE,
            "consignee-1-pin": "500001",
            "consignee-4-name": "Office B", "consignee-4-address": "2 Test Road",
            "consignee-4-state": SELLER_STATE or "36",
            "item-1-product_name": "Air conditioner", "item-1-quantity": "2", "item-1-unit_price": "1,180",
            "item-1-gst_percent": "18", "item-1-consignee": "1", "item-1-installation_required": "1",
            "item-7-product_name": "Fan", "item-7-quantity": "1", "item-7-unit_price": "590",
            "item-7-gst_percent": "18", "item-7-consignee": "4",
        }
        form.update(changes)
        return {key: value for key, value in form.items() if value is not None}

    def _add(self, client=None, number="001", **changes):
        response = (client or self.orders).post("/employee/gem/orders/add", data=self._form(number, **changes))
        self._clear_flashes(client or self.orders)
        return response

    def _order(self, number="001"):
        return fetch_one("SELECT * FROM GemOrders WHERE OrderNumber = %s;", (ORDER + number,))

    def _status(self, client, order, new, reason="", current=None):
        response = client.post(f"/employee/gem/orders/{order['GemOrderID']}/status", data={
            "csrf_token": "test-csrf", "current_status": current or self._order_by_id(order)["Status"],
            "status": new, "reason": reason,
        })
        return response, self._clear_flashes(client)

    def _order_by_id(self, order):
        return fetch_one("SELECT * FROM GemOrders WHERE GemOrderID = %s;", (order["GemOrderID"],))

    # -- access ----------------------------------------------------------

    def test_anonymous_is_sent_to_login_everywhere(self):
        client = app.test_client()
        for method, path in (("get", "/employee/gem"), ("get", "/employee/gem/orders/add"),
                             ("get", "/employee/gem/orders/1"), ("get", "/employee/gem/orders/1/edit"),
                             ("post", "/employee/gem/orders/1/status"), ("post", "/employee/gem/orders/1/reopen"),
                             ("post", "/employee/gem/orders/1/notes"), ("get", "/admin/gem-access")):
            response = getattr(client, method)(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertIn("/employee/login", response.headers["Location"], path)

    def test_employee_without_gem_access_is_refused_everywhere(self):
        self._add()
        order_id = self._order()["GemOrderID"]
        for method, path in (("get", "/employee/gem"), ("get", "/employee/gem/orders/add"),
                             ("post", "/employee/gem/orders/add"), ("get", f"/employee/gem/orders/{order_id}"),
                             ("get", f"/employee/gem/orders/{order_id}/edit"),
                             ("post", f"/employee/gem/orders/{order_id}/status"),
                             ("post", f"/employee/gem/orders/{order_id}/notes"), ("get", "/admin/gem-access")):
            self.assertEqual(getattr(self.outsider, method)(path).status_code, 403, path)

    def test_menu_shows_gem_only_with_access(self):
        self.assertNotIn(b"GeM orders", self.outsider.get("/employee/dashboard").data)
        page = self.orders.get("/employee/dashboard").data
        self.assertIn(b"GeM orders", page)
        self.assertNotIn(b"GeM access", page)
        self.assertIn(b"GeM access", self.admin.get("/employee/dashboard").data)

    def test_only_admins_manage_access(self):
        self.assertEqual(self.orders.get("/admin/gem-access").status_code, 403)
        self.assertEqual(self.orders.post("/admin/gem-access", data={
            "csrf_token": "test-csrf", "user_id": self.user_ids["Outsider"], "enabled": "1"}).status_code, 403)
        page = self.admin.get("/admin/gem-access")
        self.assertEqual(page.status_code, 200)
        self.assertIn((PREFIX + "Outsider").encode(), page.data)
        self.assertNotIn((PREFIX + "Admin").encode(), page.data)

    def test_admin_grants_and_removes_access_immediately(self):
        outsider = self.user_ids["Outsider"]
        self.admin.post("/admin/gem-access", data={"csrf_token": "test-csrf", "user_id": outsider,
                                                    "enabled": "1", "accounts": "1", "service": "1"})
        row = fetch_one("SELECT * FROM GemAccess WHERE UserID = %s;", (outsider,))
        self.assertEqual((row["Accounts"], row["Service"], row["Purchase"], row["Logistics"]), (1, 1, 0, 0))
        self.assertEqual(row["UpdatedBy"], self.user_ids["Admin"])
        self.assertEqual(self.outsider.get("/employee/gem").status_code, 200)

        self.admin.post("/admin/gem-access", data={"csrf_token": "test-csrf", "user_id": outsider, "accounts": "1"})
        self.assertIsNone(fetch_one("SELECT * FROM GemAccess WHERE UserID = %s;", (outsider,)))
        self.assertEqual(self.outsider.get("/employee/gem").status_code, 403)

    def test_access_cannot_be_given_to_an_admin_account(self):
        self.admin.post("/admin/gem-access", data={"csrf_token": "test-csrf", "user_id": self.user_ids["Admin"],
                                                    "enabled": "1"})
        self.assertIn("only be set for employee accounts", " ".join(self._clear_flashes(self.admin)))
        self.assertIsNone(fetch_one("SELECT * FROM GemAccess WHERE UserID = %s;", (self.user_ids["Admin"],)))

    # -- adding orders -----------------------------------------------------

    def test_add_order_saves_consignees_items_and_history(self):
        response = self._add()
        order = self._order()
        self.assertEqual(response.status_code, 302)
        self.assertIn(f"/employee/gem/orders/{order['GemOrderID']}", response.headers["Location"])
        self.assertEqual(order["Status"], "New Order")
        self.assertEqual(order["Source"], "Manual")
        self.assertEqual(order["BuyerPhone"], "9876543210")
        self.assertEqual(order["CreatedBy"], self.user_ids["Orders"])

        consignees = fetch_all("SELECT * FROM GemOrderConsignees WHERE GemOrderID = %s ORDER BY Position;",
                               (order["GemOrderID"],))
        self.assertEqual([(c["Position"], c["ConsigneeName"]) for c in consignees], [(1, "Office A"), (2, "Office B")])
        items = fetch_all("""
            SELECT i.*, c.ConsigneeName FROM GemOrderItems i JOIN GemOrderConsignees c ON c.ConsigneeID = i.ConsigneeID
            WHERE i.GemOrderID = %s ORDER BY i.Position;
        """, (order["GemOrderID"],))
        self.assertEqual([(i["Position"], i["ProductName"], i["ConsigneeName"]) for i in items],
                         [(1, "Air conditioner", "Office A"), (2, "Fan", "Office B")])
        self.assertEqual(str(items[0]["UnitPrice"]), "1180.00")
        self.assertEqual(items[0]["InstallationRequired"], 1)

        activity = fetch_all("SELECT * FROM GemOrderActivity WHERE GemOrderID = %s;", (order["GemOrderID"],))
        self.assertEqual([(a["ActivityType"], a["NewStatus"]) for a in activity], [("created", "New Order")])

    def test_order_details_show_gst_inclusive_totals(self):
        self._add()
        order = gem_order_service.get_order(self._order()["GemOrderID"])
        self.assertEqual(str(order["totals"]["grand_total"]), "2950.00")
        self.assertEqual(str(order["totals"]["taxable_total"]), "2500.00")
        self.assertEqual(str(order["totals"]["total_tax"]), "450.00")
        if SELLER_STATE:
            self.assertEqual(order["items"][0]["tax_type"], "IGST")
            self.assertEqual(order["items"][1]["tax_type"], "CGST_SGST")
        page = self.orders.get(f"/employee/gem/orders/{order['GemOrderID']}").data.decode()
        self.assertIn("₹2,950.00", page)
        self.assertIn("Office B", page)

    def test_required_fields_and_formats_are_checked(self):
        response = self.orders.post("/employee/gem/orders/add", data=self._form(
            order_number="", buyer_name="", order_date="", buyer_gstin="NOTAGSTIN", buyer_email="nope",
            **{"consignee-1-state": "", "item-1-quantity": "0", "item-7-unit_price": "abc",
               "item-7-gst_percent": "", "consignee-4-pin": "12"},
        ))
        page = response.data.decode()
        self.assertEqual(response.status_code, 200)
        for message in ("Enter the GeM order number.", "Enter the buyer&#39;s name.", "Enter the order date.",
                        "valid 15-character GSTIN", "valid email address", "Choose the state.",
                        "whole number of units", "Price must be a number", "Please enter the GST rate",
                        "6-digit PIN code"):
            self.assertIn(message, page)
        self.assertIsNone(fetch_one("SELECT * FROM GemOrders WHERE OrderNumber LIKE %s;", (ORDER + "%",)))

    def test_due_date_cannot_be_before_order_date(self):
        page = self.orders.post("/employee/gem/orders/add", data=self._form(delivery_due_date="2026-11-01")).data
        self.assertIn(b"cannot be before the order date", page)

    def test_order_needs_a_consignee_and_a_product(self):
        form = {key: value for key, value in self._form().items() if not key.startswith(("item-", "consignee-"))}
        page = self.orders.post("/employee/gem/orders/add", data=form).data.decode()
        self.assertIn("Add at least one consignee", page)
        self.assertIn("Add at least one product", page)

    def test_item_must_name_a_consignee_when_there_are_several(self):
        page = self.orders.post("/employee/gem/orders/add", data=self._form(**{"item-7-consignee": "9"})).data
        self.assertIn(b"Choose where this product goes.", page)

    def test_duplicate_order_number_is_refused(self):
        self._add()
        page = self.orders.post("/employee/gem/orders/add", data=self._form(order_number=" gemtest-001 ")).data
        self.assertIn(b"is already in the system", page)
        self.assertEqual(fetch_one("SELECT COUNT(*) AS n FROM GemOrders WHERE OrderNumber = %s;",
                                   (ORDER + "001",))["n"], 1)

    def test_line_can_link_to_an_active_catalog_product(self):
        if self.catalog_product is None:
            self.skipTest("No active Catalog product in the local database.")
        reference = gem_order_service.catalog_reference(self.catalog_product)
        self._add(**{"item-1-catalog": reference})
        item = fetch_one("SELECT ProductID FROM GemOrderItems WHERE GemOrderID = %s AND Position = 1;",
                         (self._order()["GemOrderID"],))
        self.assertEqual(item["ProductID"], self.catalog_product["id"])

    def test_inactive_or_unknown_catalog_products_are_refused(self):
        references = ["Something else [#999999999]", "free text"]
        if self.inactive_product:
            references.append(gem_order_service.catalog_reference(self.inactive_product))
        for reference in references:
            page = self.orders.post("/employee/gem/orders/add", data=self._form(**{"item-1-catalog": reference})).data
            self.assertIn(b"Pick a product from the list", page, reference)
        self.assertIsNone(self._order())

    def test_assigned_person_must_have_gem_access(self):
        page = self.orders.post("/employee/gem/orders/add",
                                data=self._form(assigned_to=str(self.user_ids["Outsider"]))).data
        self.assertIn(b"Choose someone who has GeM access.", page)
        self._add(assigned_to=str(self.user_ids["Logistics"]))
        self.assertEqual(self._order()["AssignedTo"], self.user_ids["Logistics"])

    # -- editing -----------------------------------------------------------

    def _edit(self, client, order, **changes):
        form = self._form(updated_at=str(self._order_by_id(order)["UpdatedAt"]), **changes)
        response = client.post(f"/employee/gem/orders/{order['GemOrderID']}/edit", data=form)
        return response, self._clear_flashes(client)

    def test_edit_records_what_changed(self):
        self._add()
        order = self._order()
        response, _ = self._edit(self.orders, order, buyer_name="New Buyer", **{"item-7-quantity": "3"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._order()["BuyerName"], "New Buyer")
        edit = fetch_one("SELECT * FROM GemOrderActivity WHERE GemOrderID = %s AND ActivityType = 'edited';",
                         (order["GemOrderID"],))
        self.assertIn("Buyer name: Test Buyer → New Buyer", edit["Detail"])
        self.assertIn("Products updated", edit["Detail"])
        self.assertNotIn("Consignees updated", edit["Detail"])
        self.assertEqual(fetch_one("SELECT Quantity FROM GemOrderItems WHERE GemOrderID = %s AND Position = 2;",
                                   (order["GemOrderID"],))["Quantity"], 3)

    def test_saving_without_changes_records_nothing(self):
        self._add()
        order = self._order()
        _, messages = self._edit(self.orders, order)
        self.assertIn("Nothing was changed.", messages)
        self.assertEqual(fetch_one("SELECT COUNT(*) AS n FROM GemOrderActivity WHERE GemOrderID = %s;",
                                   (order["GemOrderID"],))["n"], 1)

    def test_edit_from_a_stale_page_is_refused(self):
        self._add()
        order = self._order()
        form = self._form(updated_at="2000-01-01 00:00:00", buyer_name="Lost Edit")
        page = self.orders.post(f"/employee/gem/orders/{order['GemOrderID']}/edit", data=form).data
        self.assertIn(b"Someone else changed this order", page)
        self.assertEqual(self._order()["BuyerName"], "Test Buyer")

    def test_edit_form_shows_existing_values(self):
        self._add(**{"item-1-gst_percent": "12.5"})
        page = self.orders.get(f"/employee/gem/orders/{self._order()['GemOrderID']}/edit").data.decode()
        self.assertIn('value="Office B"', page)
        self.assertIn('value="12.5"', page)
        self.assertIn('value="1180.00"', page)

    # -- statuses ------------------------------------------------------------

    def test_status_change_is_recorded_with_who_and_when(self):
        self._add()
        order = self._order()
        _, messages = self._status(self.orders, order, "Under Verification", "Checked PO")
        self.assertIn('Status changed to "Under Verification".', messages)
        row = fetch_one("SELECT * FROM GemOrderActivity WHERE GemOrderID = %s AND ActivityType = 'status';",
                        (order["GemOrderID"],))
        self.assertEqual((row["OldStatus"], row["NewStatus"], row["Reason"], row["UserID"]),
                         ("New Order", "Under Verification", "Checked PO", self.user_ids["Orders"]))
        self.assertIsNotNone(row["IPAddress"])

    def test_statuses_need_the_matching_area(self):
        self._add()
        order = self._order()
        _, messages = self._status(self.orders, order, "Dispatched")
        self.assertIn("people with Logistics access", " ".join(messages))
        self.assertEqual(self._order()["Status"], "New Order")
        self._status(self.logistics, order, "Dispatched")
        self.assertEqual(self._order()["Status"], "Dispatched")

    def test_only_admins_complete_or_cancel(self):
        self._add()
        order = self._order()
        for status in ("Completed / Closed", "Cancelled"):
            _, messages = self._status(self.orders, order, status, "reason")
            self.assertIn("Only admins", " ".join(messages))
        self.assertEqual(self._order()["Status"], "New Order")
        self._status(self.admin, order, "Cancelled", "Buyer cancelled on GeM")
        self.assertEqual(self._order()["Status"], "Cancelled")

    def test_going_back_or_off_the_normal_path_needs_a_reason(self):
        self._add()
        order = self._order()
        self._status(self.orders, order, "Order Confirmed")
        _, messages = self._status(self.orders, order, "Under Verification")
        self.assertIn("Give a reason", " ".join(messages))
        _, messages = self._status(self.orders, order, "On Hold")
        self.assertIn("Give a reason", " ".join(messages))
        self.assertEqual(self._order()["Status"], "Order Confirmed")
        self._status(self.orders, order, "Under Verification", "Quantity mismatch")
        self.assertEqual(self._order()["Status"], "Under Verification")

    def test_status_change_from_a_stale_page_is_refused(self):
        self._add()
        order = self._order()
        self._status(self.orders, order, "Under Verification")
        _, messages = self._status(self.orders, order, "Order Confirmed", current="New Order")
        self.assertIn("Someone else just changed this order", " ".join(messages))
        self.assertEqual(self._order()["Status"], "Under Verification")

    def test_unknown_status_is_refused(self):
        self._add()
        order = self._order()
        _, messages = self._status(self.admin, order, "Shipped to Mars")
        self.assertIn("Choose a status from the list.", messages)

    # -- closed orders -----------------------------------------------------

    def test_completed_order_is_read_only_until_an_admin_reopens_it(self):
        self._add()
        order = self._order()
        self._status(self.admin, order, "Completed / Closed")

        response = self.orders.get(f"/employee/gem/orders/{order['GemOrderID']}/edit")
        self.assertEqual(response.status_code, 302)
        self.assertIn("must reopen it", " ".join(self._clear_flashes(self.orders)))
        _, messages = self._status(self.admin, order, "Payment Received")
        self.assertIn("An admin must reopen it first.", " ".join(messages))

        reopen = f"/employee/gem/orders/{order['GemOrderID']}/reopen"
        self.assertEqual(self.orders.post(reopen, data={"csrf_token": "test-csrf", "status": "Invoice Pending",
                                                        "reason": "x"}).status_code, 403)
        self.admin.post(reopen, data={"csrf_token": "test-csrf", "status": "Invoice Pending", "reason": ""})
        self.assertIn("Give a reason for reopening", " ".join(self._clear_flashes(self.admin)))
        self.assertEqual(self._order()["Status"], "Completed / Closed")

        self.admin.post(reopen, data={"csrf_token": "test-csrf", "status": "Invoice Pending",
                                      "reason": "Invoice rejected by buyer"})
        self.assertEqual(self._order()["Status"], "Invoice Pending")
        row = fetch_one("SELECT * FROM GemOrderActivity WHERE GemOrderID = %s AND ActivityType = 'reopened';",
                        (order["GemOrderID"],))
        self.assertEqual((row["OldStatus"], row["NewStatus"]), ("Completed / Closed", "Invoice Pending"))

    def test_open_orders_cannot_be_reopened(self):
        self._add()
        order = self._order()
        self.admin.post(f"/employee/gem/orders/{order['GemOrderID']}/reopen",
                        data={"csrf_token": "test-csrf", "status": "New Order", "reason": "x"})
        self.assertIn("Only completed or cancelled orders", " ".join(self._clear_flashes(self.admin)))

    # -- notes -------------------------------------------------------------

    def test_notes_are_added_even_to_closed_orders(self):
        self._add()
        order = self._order()
        path = f"/employee/gem/orders/{order['GemOrderID']}/notes"
        self.orders.post(path, data={"csrf_token": "test-csrf", "body": "   "})
        self.assertIn("Write a note first.", self._clear_flashes(self.orders))
        self._status(self.admin, order, "Cancelled", "Duplicate")
        self.orders.post(path, data={"csrf_token": "test-csrf", "body": "Called the buyer"})
        note = fetch_one("SELECT * FROM GemOrderNotes WHERE GemOrderID = %s;", (order["GemOrderID"],))
        self.assertEqual((note["Body"], note["UserID"]), ("Called the buyer", self.user_ids["Orders"]))
        self.assertIn(b"Called the buyer", self.orders.get(f"/employee/gem/orders/{order['GemOrderID']}").data)

    def test_csrf_is_required(self):
        self._add()
        order = self._order()
        self.orders.post(f"/employee/gem/orders/{order['GemOrderID']}/status",
                         data={"current_status": "New Order", "status": "Under Verification"})
        self.assertEqual(self._order()["Status"], "New Order")

    # -- list ----------------------------------------------------------------

    def test_list_search_and_filters(self):
        today = date.today()
        self._add(number="001", delivery_due_date=(today - timedelta(days=1)).isoformat(), order_date="2026-01-01",
                  assigned_to=str(self.user_ids["Orders"]))
        self._add(number="002", delivery_due_date=(today - timedelta(days=1)).isoformat(), order_date="2026-01-01",
                  buyer_name="Other Buyer")
        self._status(self.logistics, self._order("002"), "Delivered")

        def numbers(client, **query):
            page = client.get("/employee/gem", query_string=query).data.decode()
            return {number for number in ("001", "002") if ORDER + number in page}

        self.assertEqual(numbers(self.orders, search="GEMTEST"), {"001", "002"})
        self.assertEqual(numbers(self.orders, search="Other Buyer"), {"002"})
        self.assertEqual(numbers(self.orders, search="Office B"), {"001", "002"})
        self.assertEqual(numbers(self.orders, search="GEMTEST", overdue="1"), {"001"})
        self.assertEqual(numbers(self.orders, search="GEMTEST", assigned="me"), {"001"})
        self.assertEqual(numbers(self.orders, search="GEMTEST", status="Delivered"), {"002"})

    def test_closed_orders_leave_the_default_list(self):
        self._add()
        self._status(self.admin, self._order(), "Cancelled", "Duplicate")
        self.assertNotIn(ORDER.encode(), self.orders.get("/employee/gem", query_string={"search": "GEMTEST"}).data)
        self.assertIn(ORDER.encode(), self.orders.get("/employee/gem",
                                                      query_string={"search": "GEMTEST", "status": "all"}).data)

    def test_missing_order_is_404(self):
        self.assertEqual(self.orders.get("/employee/gem/orders/999999999").status_code, 404)


if __name__ == "__main__":
    unittest.main()
