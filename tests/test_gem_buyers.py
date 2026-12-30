"""
=========================================================
Project : Sridevi Enterprises
File    : test_gem_buyers.py
Purpose : Tests for the GeM buyers register: matching orders to buyers by
          email / GSTIN, picking a buyer on the order form, the register
          pages, editing, forgetting emails and Admin merges.

          SAFETY: refuses to run unless DB_HOST is a local address. Creates
          only gembuyertest_ accounts, orders numbered GEMBUYTEST-... and
          the buyers those accounts create; deletes them afterwards and
          asserts every existing GeM order and buyer is unchanged. All
          buyer details are made up (example.test addresses).

Run     : python -m unittest tests.test_gem_buyers -v

Author  : Srikar
=========================================================
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import Config  # noqa: E402

if Config.DB_HOST not in ("127.0.0.1", "localhost", "::1"):
    raise SystemExit("Refusing to run: these tests only run against a local development database.")

from app import app  # noqa: E402
from database.db import execute, fetch_all, fetch_one  # noqa: E402
from services import gem_buyer_service  # noqa: E402

PREFIX = "gembuyertest_"
ORDER = "GEMBUYTEST-"
CSRF = "test-csrf"
GSTIN = "36AAAGT1234B1Z5"


def _delete_orders():
    for order in fetch_all("SELECT GemOrderID FROM GemOrders WHERE OrderNumber LIKE %s;", (ORDER + "%",)):
        for table in ("GemOrderNotes", "GemOrderActivity", "GemOrderItems", "GemOrderConsignees", "GemOrders"):
            execute(f"DELETE FROM {table} WHERE GemOrderID = %s;", (order["GemOrderID"],))
    for user in fetch_all("SELECT UserID FROM Users WHERE Username LIKE %s;", (PREFIX + "%",)):
        execute("DELETE e FROM GemBuyerEmails e JOIN GemBuyers b ON b.BuyerID = e.BuyerID WHERE b.CreatedBy = %s;",
                (user["UserID"],))
        execute("DELETE FROM GemBuyers WHERE CreatedBy = %s;", (user["UserID"],))


def _cleanup():
    _delete_orders()
    users = fetch_all("SELECT UserID FROM Users WHERE Username LIKE %s;", (PREFIX + "%",))
    for user in users:
        execute("DELETE FROM GemAccess WHERE UserID = %s;", (user["UserID"],))
    for user in users:
        execute("DELETE FROM Users WHERE UserID = %s;", (user["UserID"],))


def _snapshot():
    return (fetch_all("SELECT * FROM GemOrders ORDER BY GemOrderID;"),
            fetch_all("SELECT * FROM GemBuyers ORDER BY BuyerID;"),
            fetch_all("SELECT * FROM GemBuyerEmails ORDER BY EmailKey;"))


class GemBuyerTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        app.config["SESSION_COOKIE_SECURE"] = False
        if fetch_one("SHOW TABLES LIKE 'GemBuyers';") is None:
            raise unittest.SkipTest("Migration 027 is not applied to the local database.")
        _cleanup()
        cls.existing = _snapshot()
        cls.user_ids = {}
        for name, role in (("Admin", "Admin"), ("Staff", "Employee"), ("Outsider", "Employee")):
            execute("INSERT INTO Users (Username, Password, Role) VALUES (%s, %s, %s);", (PREFIX + name, "!", role))
            cls.user_ids[name] = fetch_one("SELECT UserID FROM Users WHERE Username = %s;", (PREFIX + name,))["UserID"]
        execute("INSERT INTO GemAccess (UserID, UpdatedBy, UpdatedAt) VALUES (%s, %s, UTC_TIMESTAMP());",
                (cls.user_ids["Staff"], cls.user_ids["Admin"]))

    @classmethod
    def tearDownClass(cls):
        _cleanup()
        assert _snapshot() == cls.existing, "Existing GeM orders or buyers were modified!"

    def setUp(self):
        _delete_orders()
        self.admin = self._client("Admin", "Admin")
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

    def _order_form(self, number, **changes):
        form = {
            "csrf_token": CSRF, "order_number": ORDER + number, "order_date": "2026-12-01",
            "buyer_name": "SSPOs Testpur", "buyer_designation": "SSPOs", "buyer_organisation": "Test Posts",
            "buyer_office_zone": "Testpur Division", "buyer_email": "sspo.testpur@example.test",
            "buyer_address": "Head Post Office, Testpur, TELANGANA-500001, India",
            "consignee-1-name": "Testpur HO", "consignee-1-address": "1 Test Road", "consignee-1-city": "Testpur",
            "consignee-1-state": "36", "consignee-1-pin": "500001",
            "item-1-product_name": "Steel almirah", "item-1-quantity": "3", "item-1-unit_price": "11800",
            "item-1-gst_percent": "18", "item-1-consignee": "1",
        }
        form.update(changes)
        return {key: value for key, value in form.items() if value is not None}

    def _add_order(self, number, client=None, **changes):
        client = client or self.staff
        response = client.post("/employee/gem/orders/add", data=self._order_form(number, **changes))
        self._flashes(client)
        return response

    def _order(self, number):
        return fetch_one("SELECT * FROM GemOrders WHERE OrderNumber = %s;", (ORDER + number,))

    def _buyer(self, buyer_id):
        return fetch_one("SELECT * FROM GemBuyers WHERE BuyerID = %s;", (buyer_id,))

    def _emails(self, buyer_id):
        return [row["EmailKey"] for row in
                fetch_all("SELECT EmailKey FROM GemBuyerEmails WHERE BuyerID = %s ORDER BY EmailKey;", (buyer_id,))]

    def _reference(self, buyer_id):
        return gem_buyer_service.buyer_reference(self._buyer(buyer_id))

    # -- access --------------------------------------------------------------

    def test_access(self):
        self._add_order("001")
        buyer_id = self._order("001")["BuyerID"]
        pages = ["/employee/gem/buyers", f"/employee/gem/buyers/{buyer_id}", "/employee/gem/buyers/add",
                 f"/employee/gem/buyers/{buyer_id}/edit"]
        anonymous = app.test_client()
        for page in pages:
            self.assertIn("/employee/login", anonymous.get(page).headers.get("Location", ""), page)
            self.assertEqual(self.outsider.get(page).status_code, 403, page)
            self.assertEqual(self.staff.get(page).status_code, 200, page)
        for page in (f"/employee/gem/buyers/{buyer_id}/emails/forget", f"/employee/gem/buyers/{buyer_id}/merge"):
            self.assertEqual(self.outsider.post(page, data={"csrf_token": CSRF}).status_code, 403, page)
        self.assertEqual(self.staff.post(f"/employee/gem/buyers/{buyer_id}/merge",
                                         data={"csrf_token": CSRF, "other": "x [#1]"}).status_code, 403)
        menu = self.staff.get("/employee/gem").get_data(as_text=True)
        self.assertIn("GeM buyers", menu)

    def test_csrf_is_required(self):
        response = self.staff.post("/employee/gem/buyers/add", data={"name": "No token"})
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(fetch_one("SELECT BuyerID FROM GemBuyers WHERE BuyerName = 'No token';"))

    # -- matching ------------------------------------------------------------

    def test_new_order_creates_buyer_from_its_details(self):
        self._add_order("001")
        order = self._order("001")
        buyer = self._buyer(order["BuyerID"])
        self.assertEqual(buyer["BuyerName"], "SSPOs Testpur")
        self.assertEqual(buyer["Designation"], "SSPOs")
        self.assertEqual(buyer["OfficeZone"], "Testpur Division")
        self.assertEqual(buyer["Email"], "sspo.testpur@example.test")
        self.assertEqual(buyer["BuyerState"], "36", "state read from the address")
        self.assertEqual(self._emails(buyer["BuyerID"]), ["sspo.testpur@example.test"])

    def test_same_email_links_to_the_same_buyer_whatever_the_case(self):
        self._add_order("001")
        self._add_order("002", buyer_email="  SSPO.Testpur@Example.TEST ", buyer_name="Someone else")
        first, second = self._order("001"), self._order("002")
        self.assertEqual(first["BuyerID"], second["BuyerID"])
        self.assertEqual(self._buyer(first["BuyerID"])["BuyerName"], "SSPOs Testpur", "name is not overwritten")
        self.assertEqual(second["BuyerName"], "Someone else", "the order keeps what its contract said")

    def test_gstin_matches_when_there_is_no_email(self):
        self._add_order("001", buyer_email="", buyer_gstin=GSTIN)
        self._add_order("002", buyer_email="", buyer_gstin=GSTIN, buyer_name="Collector")
        self.assertEqual(self._order("001")["BuyerID"], self._order("002")["BuyerID"])

    def test_known_email_beats_gstin(self):
        self._add_order("001", buyer_email="", buyer_gstin=GSTIN)
        self._add_order("002", buyer_email="other@example.test", buyer_name="Other office")
        self._add_order("003", buyer_email="other@example.test", buyer_gstin=GSTIN)
        self.assertEqual(self._order("003")["BuyerID"], self._order("002")["BuyerID"])
        self.assertNotEqual(self._order("003")["BuyerID"], self._order("001")["BuyerID"])

    def test_unknown_email_falls_back_to_gstin(self):
        self._add_order("001", buyer_email="", buyer_gstin=GSTIN)
        self._add_order("002", buyer_email="new.officer@example.test", buyer_gstin=GSTIN)
        buyer_id = self._order("001")["BuyerID"]
        self.assertEqual(self._order("002")["BuyerID"], buyer_id)
        self.assertEqual(self._emails(buyer_id), ["new.officer@example.test"])

    def test_gstin_shared_by_two_buyers_does_not_match(self):
        self._add_order("001", buyer_email="", buyer_gstin=GSTIN)
        self.staff.post("/employee/gem/buyers/add", data={"csrf_token": CSRF, "name": "Second office", "gstin": GSTIN})
        self._add_order("002", buyer_email="", buyer_gstin=GSTIN)
        ids = {self._order(n)["BuyerID"] for n in ("001", "002")}
        self.assertEqual(len(ids), 2, "two buyers share the GSTIN, so the order gets its own buyer")
        self.assertEqual(fetch_one("SELECT COUNT(*) AS n FROM GemBuyers WHERE GSTIN = %s;", (GSTIN,))["n"], 3)

    def test_picked_buyer_wins_and_learns_the_new_email(self):
        self._add_order("001", buyer_phone="")
        buyer_id = self._order("001")["BuyerID"]
        self._add_order("002", buyer_ref=self._reference(buyer_id), buyer_email="new.officer@example.test",
                        buyer_phone="9876543210", buyer_name="New officer")
        self.assertEqual(self._order("002")["BuyerID"], buyer_id)
        self.assertEqual(self._emails(buyer_id), ["new.officer@example.test", "sspo.testpur@example.test"])
        buyer = self._buyer(buyer_id)
        self.assertEqual(buyer["Phone"], "9876543210", "empty fields are filled")
        self.assertEqual(buyer["Email"], "sspo.testpur@example.test", "filled fields are kept")
        self._add_order("003", buyer_email="NEW.officer@example.test")
        self.assertEqual(self._order("003")["BuyerID"], buyer_id, "the learned email now matches")

    def test_unknown_buyer_reference_is_refused(self):
        response = self._add_order("001", buyer_ref="Nobody [#999999999]")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Pick a buyer from the list", response.get_data(as_text=True))
        self.assertIsNone(self._order("001"))
        response = self._add_order("001", buyer_ref="typed text")
        self.assertIsNone(self._order("001"))

    def test_edit_can_move_an_order_to_another_buyer(self):
        self._add_order("001")
        self._add_order("002", buyer_email="b@example.test", buyer_name="Buyer B")
        order = self._order("001")
        other_id = self._order("002")["BuyerID"]
        form = self._order_form("001", buyer_ref=self._reference(other_id), updated_at=str(order["UpdatedAt"]))
        self.staff.post(f"/employee/gem/orders/{order['GemOrderID']}/edit", data=form)
        self.assertEqual(self._order("001")["BuyerID"], other_id)
        detail = fetch_one("SELECT Detail FROM GemOrderActivity WHERE GemOrderID = %s AND ActivityType = 'edited';",
                           (order["GemOrderID"],))["Detail"]
        self.assertIn("Buyer: SSPOs Testpur → Buyer B", detail)

    def test_edit_without_changes_keeps_the_buyer(self):
        self._add_order("001")
        order = self._order("001")
        form = self._order_form("001", buyer_ref=self._reference(order["BuyerID"]),
                                updated_at=str(order["UpdatedAt"]))
        self.staff.post(f"/employee/gem/orders/{order['GemOrderID']}/edit", data=form)
        self.assertIn("Nothing was changed.", self._flashes(self.staff))
        self.assertEqual(self._order("001")["BuyerID"], order["BuyerID"])

    def test_order_pages_show_the_buyer(self):
        self._add_order("001")
        order = self._order("001")
        page = self.staff.get(f"/employee/gem/orders/{order['GemOrderID']}").get_data(as_text=True)
        self.assertIn(f"/employee/gem/buyers/{order['BuyerID']}", page)
        form = self.staff.get(f"/employee/gem/orders/{order['GemOrderID']}/edit").get_data(as_text=True)
        self.assertIn(f"[#{order['BuyerID']}]", form)

    def test_find_match_reports_how(self):
        self._add_order("001", buyer_gstin=GSTIN)
        buyer_id = self._order("001")["BuyerID"]
        buyer, how = gem_buyer_service.find_match("SSPO.TESTPUR@example.test", None)
        self.assertEqual((buyer["BuyerID"], how), (buyer_id, "email"))
        buyer, how = gem_buyer_service.find_match("unknown@example.test", GSTIN)
        self.assertEqual((buyer["BuyerID"], how), (buyer_id, "GSTIN"))
        self.assertEqual(gem_buyer_service.find_match("unknown@example.test", None), (None, ""))

    # -- register pages ------------------------------------------------------

    def test_list_shows_totals_and_searches(self):
        self._add_order("001")
        self._add_order("002", **{"item-1-quantity": "1"})
        self._add_order("003", buyer_email="other@example.test", buyer_name="Collector Otherpur")
        execute("UPDATE GemOrders SET Status = 'Cancelled' WHERE OrderNumber = %s;", (ORDER + "002",))
        page = self.staff.get("/employee/gem/buyers?search=sspo.testpur").get_data(as_text=True)
        self.assertIn("SSPOs Testpur", page)
        self.assertNotIn("Collector Otherpur", page)
        self.assertIn("₹35,400.00", page, "3 x 11,800; the cancelled order is not counted")
        page = self.staff.get(f"/employee/gem/buyers?search={ORDER}003").get_data(as_text=True)
        self.assertIn("Collector Otherpur", page)
        self.assertNotIn("SSPOs Testpur", page)
        page = self.staff.get("/employee/gem/buyers?search=gembuytest-nothing").get_data(as_text=True)
        self.assertIn("No buyers match", page)

    def test_details_show_orders_products_and_delivery_points(self):
        self._add_order("001")
        self._add_order("002", **{"item-1-quantity": "2"})
        buyer_id = self._order("001")["BuyerID"]
        page = self.staff.get(f"/employee/gem/buyers/{buyer_id}").get_data(as_text=True)
        self.assertIn(ORDER + "001", page)
        self.assertIn(ORDER + "002", page)
        self.assertIn("Steel almirah", page)
        self.assertIn("Testpur HO", page)
        self.assertIn("₹59,000.00", page, "5 x 11,800")
        self.assertNotIn("Merge another buyer", page, "merge is Admin only")
        self.assertIn("Merge another buyer", self.admin.get(f"/employee/gem/buyers/{buyer_id}").get_data(as_text=True))
        self.assertEqual(self.staff.get("/employee/gem/buyers/999999999").status_code, 404)

    def test_add_and_edit_buyer(self):
        response = self.staff.post("/employee/gem/buyers/add", data={
            "csrf_token": CSRF, "name": "Prospect Office", "email": "Prospect@Example.test", "gstin": "",
            "state": "36", "notes": "Met at the expo"})
        buyer = fetch_one("SELECT * FROM GemBuyers WHERE BuyerName = 'Prospect Office';")
        self.assertIsNotNone(buyer, response.get_data(as_text=True)[:500])
        self.assertEqual(self._emails(buyer["BuyerID"]), ["prospect@example.test"])

        self._add_order("001", buyer_email="prospect@example.test")
        self.assertEqual(self._order("001")["BuyerID"], buyer["BuyerID"], "a hand-added buyer is matched too")

        edit = {"csrf_token": CSRF, "name": "Prospect Office, Testpur", "email": "prospect@example.test",
                "updated_at": str(self._buyer(buyer["BuyerID"])["UpdatedAt"])}
        self.staff.post(f"/employee/gem/buyers/{buyer['BuyerID']}/edit", data=edit)
        self.assertEqual(self._buyer(buyer["BuyerID"])["BuyerName"], "Prospect Office, Testpur")

        stale = dict(edit, name="Stale", updated_at="2000-01-01 00:00:00")
        page = self.staff.post(f"/employee/gem/buyers/{buyer['BuyerID']}/edit", data=stale).get_data(as_text=True)
        self.assertIn("Someone else changed this buyer", page)
        self.assertEqual(self._buyer(buyer["BuyerID"])["BuyerName"], "Prospect Office, Testpur")

    def test_buyer_form_checks_fields_and_email_owner(self):
        self._add_order("001")
        self._add_order("002", buyer_email="b@example.test", buyer_name="Buyer B")
        other = self._buyer(self._order("002")["BuyerID"])
        page = self.staff.post(f"/employee/gem/buyers/{other['BuyerID']}/edit", data={
            "csrf_token": CSRF, "name": "", "email": "not-an-email", "phone": "12", "gstin": "BAD",
            "updated_at": str(other["UpdatedAt"])}).get_data(as_text=True)
        for message in ("Enter the buyer", "valid email", "valid phone", "valid 15-character GSTIN"):
            self.assertIn(message, page)
        page = self.staff.post(f"/employee/gem/buyers/{other['BuyerID']}/edit", data={
            "csrf_token": CSRF, "name": "Buyer B", "email": "SSPO.testpur@example.test",
            "updated_at": str(other["UpdatedAt"])}).get_data(as_text=True)
        self.assertIn("belongs to the buyer SSPOs Testpur", page)
        self.assertEqual(self._buyer(other["BuyerID"])["Email"], "b@example.test")

    def test_forget_an_old_email(self):
        self._add_order("001")
        buyer_id = self._order("001")["BuyerID"]
        self._add_order("002", buyer_ref=self._reference(buyer_id), buyer_email="old@example.test")
        url = f"/employee/gem/buyers/{buyer_id}/emails/forget"
        self.staff.post(url, data={"csrf_token": CSRF, "email_key": "sspo.testpur@example.test"})
        self.assertIn("current email", " ".join(self._flashes(self.staff)))
        self.staff.post(url, data={"csrf_token": CSRF, "email_key": "old@example.test"})
        self.assertEqual(self._emails(buyer_id), ["sspo.testpur@example.test"])
        self._add_order("003", buyer_email="old@example.test")
        self.assertNotEqual(self._order("003")["BuyerID"], buyer_id)

    def test_admin_merges_two_buyers(self):
        self._add_order("001")
        self._add_order("002", buyer_email="dup@example.test", buyer_name="SSPOs Testpur (dup)", buyer_phone="9876543210")
        keep_id, other_id = self._order("001")["BuyerID"], self._order("002")["BuyerID"]
        execute("UPDATE GemBuyers SET Notes = 'Keep note' WHERE BuyerID = %s;", (keep_id,))
        execute("UPDATE GemBuyers SET Notes = 'Other note' WHERE BuyerID = %s;", (other_id,))

        self.admin.post(f"/employee/gem/buyers/{keep_id}/merge",
                        data={"csrf_token": CSRF, "other": self._reference(keep_id)})
        self.assertIn("Pick a different buyer to merge.", self._flashes(self.admin))

        self.admin.post(f"/employee/gem/buyers/{keep_id}/merge",
                        data={"csrf_token": CSRF, "other": self._reference(other_id)})
        self.assertIn("Buyers merged. 1 order was moved to this buyer.", self._flashes(self.admin))
        self.assertIsNone(self._buyer(other_id))
        self.assertEqual(self._order("002")["BuyerID"], keep_id)
        keep = self._buyer(keep_id)
        self.assertEqual(keep["Notes"], "Keep note\n\nOther note")
        self.assertEqual(keep["Phone"], "9876543210")
        self.assertEqual(self._emails(keep_id), ["dup@example.test", "sspo.testpur@example.test"])
        detail = fetch_one("SELECT Detail FROM GemOrderActivity WHERE GemOrderID = %s ORDER BY ActivityID DESC LIMIT 1;",
                           (self._order("002")["GemOrderID"],))["Detail"]
        self.assertIn("buyers merged", detail)
        self._add_order("003", buyer_email="dup@example.test")
        self.assertEqual(self._order("003")["BuyerID"], keep_id, "the merged buyer's email now finds the kept one")


if __name__ == "__main__":
    unittest.main()
