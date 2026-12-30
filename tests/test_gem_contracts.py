"""
=========================================================
Project : Sridevi Enterprises
File    : test_gem_contracts.py
Purpose : Tests for reading GeM contract PDFs into GeM orders: the parser,
          upload -> review -> save, the kept PDF, remembered product links,
          and who may see what.

          Uses SYNTHETIC contracts (tests/gem_contract_fixture.py). To also
          check real contracts without committing them, put the PDFs in a
          local folder and set GEM_SAMPLE_DIR to it.

          SAFETY: refuses to run unless DB_HOST is a local address. Creates
          only gemctest_ accounts, a gemctest_ product and GEMC-51168770000…
          orders, removes them and the files it uploaded afterwards, and
          asserts existing GeM orders are unchanged.

Run     : python -m unittest tests.test_gem_contracts -v
          GEM_SAMPLE_DIR=C:/path/to/contracts python -m unittest tests.test_gem_contracts -v

Author  : Srikar
=========================================================
"""

import copy
import io
import os
import re
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import Config  # noqa: E402

if Config.DB_HOST not in ("127.0.0.1", "localhost", "::1"):
    raise SystemExit("Refusing to run: these tests only run against a local development database.")

from app import app  # noqa: E402
from database.db import execute, fetch_all, fetch_one  # noqa: E402
from services import gem_contract_service  # noqa: E402
from services.gem_contract_parser import ContractReadError, parse_contract  # noqa: E402
from services.product_service import catalog_reference  # noqa: E402
from tests.gem_contract_fixture import build_contract_pdf, default_contract  # noqa: E402

PREFIX = "gemctest_"
NUMBER = "GEMC-5116877000000"
GEM_IDS = ("p-5116877-11111111111", "p-5116877-22222222222")
CSRF = "test-csrf"
DOCUMENTS = os.path.join(app.instance_path, "gem_documents")


def _files() -> set[str]:
    return set(os.listdir(DOCUMENTS)) if os.path.isdir(DOCUMENTS) else set()


def _delete_orders():
    for order in fetch_all("SELECT GemOrderID FROM GemOrders WHERE OrderNumber LIKE %s;", (NUMBER + "%",)):
        for table in ("GemOrderDocuments", "GemOrderNotes", "GemOrderActivity", "GemOrderItems",
                      "GemOrderConsignees", "GemOrders"):
            execute(f"DELETE FROM {table} WHERE GemOrderID = %s;", (order["GemOrderID"],))
    for gem_id in GEM_IDS:
        execute("DELETE FROM GemProductLinks WHERE GemCatalogueID = %s;", (gem_id,))
    _delete_buyers()


def _delete_buyers():
    """Buyers created by this file's test accounts (after their orders are gone)."""

    for user in fetch_all("SELECT UserID FROM Users WHERE Username LIKE %s;", (PREFIX + "%",)):
        execute("DELETE e FROM GemBuyerEmails e JOIN GemBuyers b ON b.BuyerID = e.BuyerID WHERE b.CreatedBy = %s;",
                (user["UserID"],))
        execute("DELETE FROM GemBuyers WHERE CreatedBy = %s;", (user["UserID"],))


def _cleanup():
    _delete_orders()
    execute("DELETE FROM Catalog WHERE product_name LIKE %s;", (PREFIX + "%",))
    users = fetch_all("SELECT UserID FROM Users WHERE Username LIKE %s;", (PREFIX + "%",))
    for user in users:
        execute("DELETE FROM GemAccess WHERE UserID = %s;", (user["UserID"],))
    for user in users:
        execute("DELETE FROM Users WHERE UserID = %s;", (user["UserID"],))


def _form_fields(form: dict) -> dict:
    """The review form's values as the browser would post them."""

    fields = {"csrf_token": CSRF}
    for name, value in form.items():
        if name in ("consignees", "items"):
            continue
        fields[name] = "" if value is None else str(value)
    for number, row in enumerate(form["consignees"], start=1):
        for name, value in row.items():
            fields[f"consignee-{number}-{name}"] = value or ""
    for number, row in enumerate(form["items"], start=1):
        for name, value in row.items():
            if name == "installation_required":
                if value:
                    fields[f"item-{number}-{name}"] = "1"
            else:
                fields[f"item-{number}-{name}"] = "" if value is None else str(value)
    return fields


@unittest.skipUnless(Config.SELLER_GSTIN, "SELLER_GSTIN is not set in the local .env.")
class GemContractTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        app.config["SESSION_COOKIE_SECURE"] = False
        if fetch_one("SHOW TABLES LIKE 'GemOrderDocuments';") is None:
            raise unittest.SkipTest("Migration 026 is not applied to the local database.")
        _cleanup()
        cls.existing = fetch_all("SELECT * FROM GemOrders ORDER BY GemOrderID;")
        cls.files_before = _files()

        cls.user_ids = {}
        for name, role in (("Admin", "Admin"), ("Staff", "Employee"), ("Outsider", "Employee")):
            execute("INSERT INTO Users (Username, Password, Role) VALUES (%s, %s, %s);", (PREFIX + name, "!", role))
            cls.user_ids[name] = fetch_one("SELECT UserID FROM Users WHERE Username = %s;", (PREFIX + name,))["UserID"]
        execute("INSERT INTO GemAccess (UserID, UpdatedBy, UpdatedAt) VALUES (%s, %s, UTC_TIMESTAMP());",
                (cls.user_ids["Staff"], cls.user_ids["Admin"]))
        execute("INSERT INTO Catalog (product_name, brand, model, gst_percent, stock_quantity, IsActive) "
                "VALUES (%s, 'Testbrand', 'CC-100', 12.00, 0, 1);", (PREFIX + "counter",))
        cls.product = fetch_one("SELECT id, product_name, brand, model FROM Catalog WHERE product_name = %s;",
                                (PREFIX + "counter",))

        cls.data = default_contract(Config.SELLER_GSTIN)
        cls.pdf = build_contract_pdf(cls.data)
        second = copy.deepcopy(cls.data)
        second["number"] = NUMBER + "02"
        cls.second_pdf = build_contract_pdf(second)
        stranger = copy.deepcopy(cls.data)
        stranger["number"] = NUMBER + "03"
        stranger["seller"]["GSTIN"] = "29ZZZZZ9999Z1Z5"
        stranger["seller"]["Company Name"] = "SOMEONE ELSE"
        cls.stranger_pdf = build_contract_pdf(stranger)
        cls.plain_pdf = build_contract_pdf_html("<p>Just a letter, not a contract.</p>")

    @classmethod
    def tearDownClass(cls):
        _cleanup()
        for name in _files() - cls.files_before:
            os.remove(os.path.join(DOCUMENTS, name))
        assert fetch_all("SELECT * FROM GemOrders ORDER BY GemOrderID;") == cls.existing, "Existing GeM orders were modified!"

    def setUp(self):
        _delete_orders()
        self.staff = self._client("Staff", "Employee")
        self.admin = self._client("Admin", "Admin")
        self.outsider = self._client("Outsider", "Employee")

    # -- helpers -------------------------------------------------------------

    def _client(self, name, role):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.update(_csrf_token=CSRF, UserID=self.user_ids[name], Role=role, Username=PREFIX + name,
                        SessionEpoch=0)
        return client

    def _upload(self, client, pdf, name="GEMC-test.pdf"):
        return client.post("/employee/gem/contracts/upload", data={"csrf_token": CSRF,
                                                                   "contract": (io.BytesIO(pdf), name)},
                           content_type="multipart/form-data")

    def _token(self, response) -> str:
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True)[:500])
        match = re.search(r"/employee/gem/contracts/([0-9a-f]{32})/review$", response.headers["Location"])
        self.assertIsNotNone(match)
        return match.group(1)

    def _review(self, client, token) -> dict:
        with client.session_transaction() as sess:
            pending = dict(sess)
        with app.test_request_context():
            from flask import session
            session.update(pending)
            return gem_contract_service.review(token)

    def _save(self, client, token, form, **changes):
        fields = _form_fields(form)
        fields["contract_token"] = token
        fields.update(changes)
        return client.post("/employee/gem/orders/add", data=fields)

    def _order(self, number=NUMBER + "01"):
        return fetch_one("SELECT * FROM GemOrders WHERE OrderNumber = %s;", (number,))

    # -- parser --------------------------------------------------------------

    def test_parser_reads_the_contract(self):
        result = parse_contract(self.pdf)
        self.assertEqual(result["contract_number"], NUMBER + "01")
        self.assertEqual(result["procurement_mode"], "Direct Purchase(DP)")
        self.assertEqual(result["organisation"]["ministry"], "Ministry of Testing")
        self.assertEqual(result["buyer"]["address"], "O/o Test Division Office, TESTDISTRICT, ANDHRA PRADESH-523001, India")
        self.assertEqual(result["paying"]["role"], "PAO")
        self.assertEqual(result["paying"]["designation"], "POSTMASTER, TEST HO")
        self.assertEqual([p["gem_product_id"] for p in result["products"]], list(GEM_IDS))
        first, second = result["products"]
        self.assertEqual((first["quantity"], first["unit_price"], first["mrp"]), (3, Decimal("7650"), Decimal("8995")))
        self.assertEqual((second["unit_price"], second["mrp"]), (Decimal("12000.50"), None))
        self.assertTrue(first["installation"])
        self.assertFalse(second["installation"])
        self.assertEqual(second["warranty"], "2 years")
        self.assertEqual(result["total"], Decimal("70952"))
        self.assertEqual([(row["quantity"], row["designation"]) for row in result["consignees"]],
                         [(1, "SSPOs"), (2, "Postmaster"), (4, "Postmaster")])
        self.assertEqual(str(result["consignees"][2]["delivery_by"]), "2026-12-27")

    def test_parser_refuses_other_files(self):
        with self.assertRaises(ContractReadError):
            parse_contract(b"hello, not a pdf")
        with self.assertRaises(ContractReadError):
            parse_contract(self.plain_pdf)
        with self.assertRaises(ContractReadError):
            parse_contract(b"%PDF-1.4 broken")

    # -- access --------------------------------------------------------------

    def test_only_gem_users_can_upload_or_see_contracts(self):
        self.assertEqual(self.outsider.get("/employee/gem/contracts/upload").status_code, 403)
        self.assertEqual(self._upload(self.outsider, self.pdf).status_code, 403)
        anonymous = app.test_client().get("/employee/gem/contracts/upload")
        self.assertEqual(anonymous.status_code, 302)

        token = self._token(self._upload(self.staff, self.pdf))
        self.assertEqual(self.staff.get(f"/employee/gem/contracts/{token}/file").status_code, 200)
        # Another GeM user (the Admin) did not upload it, so cannot open it before it is saved.
        self.assertEqual(self.admin.get(f"/employee/gem/contracts/{token}/file").status_code, 404)
        self.assertEqual(self.outsider.get(f"/employee/gem/contracts/{token}/file").status_code, 403)
        self.assertEqual(self.staff.get("/employee/gem/contracts/../../app.py/file").status_code, 404)

    # -- upload, review, save ------------------------------------------------

    def test_upload_review_and_save(self):
        token = self._token(self._upload(self.staff, self.pdf, name="GEMC-511687700000001.pdf"))
        page = self.staff.get(f"/employee/gem/contracts/{token}/review").get_data(as_text=True)
        self.assertIn('value="GEMC-511687700000001"', page)
        self.assertIn("Ministry of Testing", page)
        self.assertIn("Enter it for line 1", page)
        self.assertIn('name="contract_token"', page)

        review = self._review(self.staff, token)
        form = review["form"]
        self.assertEqual(form["bid_type"], "Direct Purchase")
        self.assertEqual(form["delivery_due_date"], "2026-12-27")
        self.assertEqual(form["buyer_phone"], "08500111222")
        self.assertEqual(form["paying_gstin"], "", "'N' is not a GSTIN")
        self.assertEqual(len(form["consignees"]), 2)
        self.assertEqual([c["state"] for c in form["consignees"]], ["37", "36"])
        self.assertEqual([c["pin"] for c in form["consignees"]], ["523001", "500001"])
        self.assertEqual([(i["quantity"], i["consignee"]) for i in form["items"]], [("1", 1), ("2", 2), ("4", 2)])
        self.assertEqual(form["items"][2]["unit_price"], "12000.50")

        # Without GST rates it is not saved, and the upload is kept for another try.
        response = self._save(self.staff, token, form)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self._order())

        for item in form["items"]:
            item["gst_percent"] = "18"
        form["items"][0]["catalog"] = catalog_reference(self.product)
        response = self._save(self.staff, token, form)
        self.assertEqual(response.status_code, 302)
        order = self._order()
        self.assertEqual((order["Source"], order["BuyerMinistry"], order["PayingRole"]),
                         ("Contract PDF", "Ministry of Testing", "PAO"))
        items = fetch_all("SELECT * FROM GemOrderItems WHERE GemOrderID = %s ORDER BY Position;", (order["GemOrderID"],))
        self.assertEqual([(i["Quantity"], i["Unit"], str(i["DeliveryBy"])) for i in items],
                         [(1, "pieces", "2026-12-13"), (2, "pieces", "2026-12-20"), (4, "pieces", "2026-12-27")])
        self.assertEqual(items[0]["MRP"], Decimal("8995.00"))

        document = fetch_one("SELECT * FROM GemOrderDocuments WHERE GemOrderID = %s;", (order["GemOrderID"],))
        self.assertEqual((document["DocType"], document["OriginalName"], document["StoredName"]),
                         ("Contract", "GEMC-511687700000001.pdf", token))
        self.assertTrue(os.path.exists(os.path.join(DOCUMENTS, token + ".pdf")))
        activity = fetch_one("SELECT Detail FROM GemOrderActivity WHERE GemOrderID = %s;", (order["GemOrderID"],))
        self.assertIn("GEMC-511687700000001.pdf", activity["Detail"])

        path = f"/employee/gem/orders/{order['GemOrderID']}/documents/{document['DocumentID']}"
        for client in (self.staff, self.admin):
            response = client.get(path)
            self.assertEqual((response.status_code, response.mimetype), (200, "application/pdf"))
            self.assertEqual(response.data, self.pdf)
        self.assertEqual(self.outsider.get(path).status_code, 403)
        details = self.admin.get(f"/employee/gem/orders/{order['GemOrderID']}").get_data(as_text=True)
        self.assertIn("Paying authority", details)
        self.assertIn("GEMC-511687700000001.pdf", details)

        # The upload is used up: the same token cannot attach the file to another order.
        again = self._save(self.staff, token, form, order_number=NUMBER + "09")
        self.assertIn("no longer available", again.get_data(as_text=True))
        self.assertIsNone(self._order(NUMBER + "09"))

    def test_product_link_is_remembered(self):
        token = self._token(self._upload(self.staff, self.pdf))
        form = self._review(self.staff, token)["form"]
        for item in form["items"]:
            item["gst_percent"] = "18"
        form["items"][0]["catalog"] = catalog_reference(self.product)
        self.assertEqual(self._save(self.staff, token, form).status_code, 302)
        link = fetch_one("SELECT ProductID FROM GemProductLinks WHERE GemCatalogueID = %s;", (GEM_IDS[0],))
        self.assertEqual(link["ProductID"], self.product["id"])

        token = self._token(self._upload(self.staff, self.second_pdf))
        review = self._review(self.staff, token)
        first, _, other = review["form"]["items"]
        self.assertEqual(first["catalog"], catalog_reference(self.product))
        self.assertEqual(first["gst_percent"], "12", "GST rate comes from the linked Sridevi product")
        self.assertEqual((other["catalog"], other["gst_percent"]), ("", ""))
        self.assertTrue(any("linked to gemctest_counter" in note for note in review["notes"]))

    def test_contract_for_another_seller_is_refused(self):
        before = _files()
        response = self._upload(self.staff, self.stranger_pdf)
        self.assertEqual(response.status_code, 400)
        self.assertIn("not for this business", response.get_data(as_text=True))
        self.assertEqual(_files(), before, "Nothing is kept")

    def test_other_files_are_refused(self):
        before = _files()
        for name, content in (("letter.pdf", self.plain_pdf), ("notes.txt", b"hello"),
                              ("big.pdf", b"%PDF-" + b"0" * (6 * 1024 * 1024))):
            response = self._upload(self.staff, content, name=name)
            self.assertEqual(response.status_code, 400, name)
        self.assertEqual(_files(), before)

    def test_contract_already_entered(self):
        token = self._token(self._upload(self.staff, self.pdf))
        form = self._review(self.staff, token)["form"]
        for item in form["items"]:
            item["gst_percent"] = "18"
        self._save(self.staff, token, form)
        order = self._order()

        token = self._token(self._upload(self.staff, self.pdf))
        page = self.staff.get(f"/employee/gem/contracts/{token}/review").get_data(as_text=True)
        self.assertIn("already in the system", page)
        response = self._save(self.staff, token, form)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(fetch_one("SELECT COUNT(*) AS n FROM GemOrders WHERE OrderNumber = %s;",
                                   (NUMBER + "01",))["n"], 1)
        self.assertEqual(fetch_one("SELECT COUNT(*) AS n FROM GemOrderDocuments WHERE GemOrderID = %s;",
                                   (order["GemOrderID"],))["n"], 1)

    def test_typed_orders_still_work(self):
        response = self.staff.post("/employee/gem/orders/add", data={
            "csrf_token": CSRF, "order_number": NUMBER + "05", "order_date": "2026-12-01", "buyer_name": "Typed",
            "consignee-1-name": "Office", "consignee-1-address": "Road", "consignee-1-state": "37",
            "item-1-product_name": "Thing", "item-1-quantity": "1", "item-1-unit_price": "100",
            "item-1-gst_percent": "18", "contract_token": "",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._order(NUMBER + "05")["Source"], "Manual")


def build_contract_pdf_html(body: str) -> bytes:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page()
            page.set_content(f"<html><body>{body}</body></html>")
            return page.pdf(format="A4")
        finally:
            browser.close()


@unittest.skipUnless(os.environ.get("GEM_SAMPLE_DIR"), "Set GEM_SAMPLE_DIR to a folder of real contract PDFs.")
class RealContractSamples(unittest.TestCase):
    """Reads every real contract in GEM_SAMPLE_DIR. Checks shape, never prints personal details."""

    def test_every_sample_reads(self):
        folder = os.environ["GEM_SAMPLE_DIR"]
        names = sorted(name for name in os.listdir(folder) if name.lower().endswith(".pdf"))
        self.assertTrue(names, "No PDFs in GEM_SAMPLE_DIR")
        for name in names:
            with self.subTest(name):
                with open(os.path.join(folder, name), "rb") as handle:
                    result = parse_contract(handle.read())
                self.assertRegex(result["contract_number"], r"^GEMC-\d+$")
                self.assertIsNotNone(result["generated_date"])
                for box in ("organisation", "buyer", "paying"):
                    for value in result[box].values():
                        self.assertNotRegex(value, r"Details|Authority|Approval", f"{box} picked up a heading")
                self.assertIn("@", result["buyer"].get("email", ""))
                self.assertTrue(result["products"], "no products")
                self.assertTrue(result["consignees"], "no consignees")
                for product in result["products"]:
                    self.assertTrue(product["product_name"])
                    self.assertIsNotNone(product["unit_price"])
                    self.assertIsNotNone(product["quantity"])
                    sent = sum(row["quantity"] or 0 for row in result["consignees"]
                               if product["product_name"].startswith(row["item"][:40]))
                    self.assertEqual(sent, product["quantity"], "consignee quantities do not add up")
                total = sum(p["unit_price"] * p["quantity"] for p in result["products"])
                if result["total"] is not None:
                    self.assertEqual(total, result["total"])


if __name__ == "__main__":
    unittest.main()
