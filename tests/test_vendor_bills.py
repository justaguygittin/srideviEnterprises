"""
=========================================================
Project : Sridevi Enterprises
File    : test_vendor_bills.py
Purpose : Tests for vendor bills (Vendor Management stage 2): Admin-only
          access, validation, amounts, stock in on save, and cancelling.

          SAFETY: refuses to run unless DB_HOST is a local address. Creates
          only billtest_ accounts, a billtest_ vendor and billtest_ Catalog
          products (so no real product's stock changes), deletes them
          afterwards, and asserts existing bills and every other product's
          stock are unchanged.

Run     : python -m unittest tests.test_vendor_bills -v

Author  : Srikar
=========================================================
"""

import os
import sys
import unittest
from datetime import date, timedelta
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import Config  # noqa: E402

if Config.DB_HOST not in ("127.0.0.1", "localhost", "::1"):
    raise SystemExit("Refusing to run: these tests only run against a local development database.")

from app import app  # noqa: E402
from database.db import execute, fetch_all, fetch_one  # noqa: E402
from services import vendor_bill_service  # noqa: E402
from services.product_service import catalog_reference  # noqa: E402

PREFIX = "billtest_"
CSRF = "test-csrf"


def _test_products():
    return fetch_all("SELECT id FROM Catalog WHERE product_name LIKE %s;", (PREFIX + "%",))


def _cleanup():
    vendors = fetch_all("SELECT VendorID FROM Vendors WHERE VendorName LIKE %s;", (PREFIX + "%",))
    for vendor in vendors:
        for bill in fetch_all("SELECT BillID FROM VendorBills WHERE VendorID = %s;", (vendor["VendorID"],)):
            execute("DELETE FROM VendorBillItems WHERE BillID = %s;", (bill["BillID"],))
        execute("DELETE FROM VendorBills WHERE VendorID = %s;", (vendor["VendorID"],))
    for product in _test_products():
        execute("DELETE FROM StockHistory WHERE ProductID = %s;", (product["id"],))
        execute("DELETE FROM Catalog WHERE id = %s;", (product["id"],))
    for vendor in vendors:
        execute("DELETE FROM Vendors WHERE VendorID = %s;", (vendor["VendorID"],))
    for user in fetch_all("SELECT UserID FROM Users WHERE Username LIKE %s;", (PREFIX + "%",)):
        execute("DELETE FROM Employees WHERE UserID = %s;", (user["UserID"],))
        execute("DELETE FROM Users WHERE UserID = %s;", (user["UserID"],))


def _snapshot():
    return (
        fetch_all("SELECT * FROM VendorBills ORDER BY BillID;"),
        fetch_all("SELECT id, stock_quantity FROM Catalog WHERE product_name NOT LIKE %s OR product_name IS NULL "
                  "ORDER BY id;", (PREFIX + "%",)),
        fetch_one("SELECT COUNT(*) AS total FROM StockHistory;")["total"],
    )


class VendorBillTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        app.config["SESSION_COOKIE_SECURE"] = False
        if fetch_one("SHOW TABLES LIKE 'VendorBills';") is None:
            raise unittest.SkipTest("Migration 025 is not applied to the local database.")
        _cleanup()
        cls.existing = _snapshot()

        cls.user_ids = {}
        # Passwords are never used: sessions are set directly.
        for name, role in (("Admin", "Admin"), ("Unlinked", "Admin"), ("Staff", "Employee")):
            execute("INSERT INTO Users (Username, Password, Role) VALUES (%s, %s, %s);", (PREFIX + name, "!", role))
            cls.user_ids[name] = fetch_one("SELECT UserID FROM Users WHERE Username = %s;", (PREFIX + name,))["UserID"]
        # StockHistory needs an Employees row; "Unlinked" deliberately has none.
        for name in ("Admin", "Staff"):
            execute("INSERT INTO Employees (UserID, Name) VALUES (%s, %s);", (cls.user_ids[name], PREFIX + name))

        admin = cls.user_ids["Admin"]
        for name, gstin in (("Vendor", "37ABCDE1234F1Z5"), ("Other", None)):
            execute("""
                INSERT INTO Vendors (VendorName, Phone, GSTIN, HasNoGSTIN, CreatedBy, CreatedAt, UpdatedBy, UpdatedAt)
                VALUES (%s, '9000000001', %s, %s, %s, UTC_TIMESTAMP(), %s, UTC_TIMESTAMP());
            """, (PREFIX + name, gstin, 0 if gstin else 1, admin, admin))
        cls.vendor = vendor_bill_service.get_vendor_choice(
            fetch_one("SELECT VendorID FROM Vendors WHERE VendorName = %s;", (PREFIX + "Vendor",))["VendorID"])
        cls.other_vendor = vendor_bill_service.get_vendor_choice(
            fetch_one("SELECT VendorID FROM Vendors WHERE VendorName = %s;", (PREFIX + "Other",))["VendorID"])

    @classmethod
    def tearDownClass(cls):
        _cleanup()
        assert _snapshot() == cls.existing, "Existing bills, stock or stock history were modified!"

    def setUp(self):
        # Fresh products and no bills for every test.
        for product in _test_products():
            execute("DELETE FROM StockHistory WHERE ProductID = %s;", (product["id"],))
        for vendor in (self.vendor, self.other_vendor):
            for bill in fetch_all("SELECT BillID FROM VendorBills WHERE VendorID = %s;", (vendor["VendorID"],)):
                execute("DELETE FROM VendorBillItems WHERE BillID = %s;", (bill["BillID"],))
            execute("DELETE FROM VendorBills WHERE VendorID = %s;", (vendor["VendorID"],))
        for product in _test_products():
            execute("DELETE FROM Catalog WHERE id = %s;", (product["id"],))
        self.products = {}
        for key, active in (("fan", 1), ("light", 1), ("old", 0)):
            execute("INSERT INTO Catalog (product_name, brand, model, gst_percent, stock_quantity, IsActive) "
                    "VALUES (%s, 'Testbrand', 'T1', 18.00, 5, %s);", (PREFIX + key, active))
            self.products[key] = fetch_one("SELECT id, product_name, brand, model FROM Catalog "
                                           "WHERE product_name = %s;", (PREFIX + key,))
        self.admin = self._client("Admin")
        self.unlinked = self._client("Unlinked")
        self.staff = self._client("Staff", role="Employee")

    # -- helpers -------------------------------------------------------------

    def _client(self, name, role="Admin"):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.update(_csrf_token=CSRF, UserID=self.user_ids[name], Role=role, Username=PREFIX + name,
                        SessionEpoch=0)
        return client

    def _ref(self, key):
        return catalog_reference(self.products[key])

    def _stock(self, key):
        return fetch_one("SELECT stock_quantity FROM Catalog WHERE id = %s;", (self.products[key]["id"],))["stock_quantity"]

    def _form(self, lines=None, **changes):
        form = {"csrf_token": CSRF, "vendor": self.vendor["reference"], "bill_number": "INV/26/001",
                "bill_date": "2026-12-01", "tax_type": "CGST_SGST", "round_off": "", "notes": ""}
        if lines is None:
            lines = [
                {"kind": "product", "catalog": self._ref("fan"), "quantity": "3", "unit_price": "1000", "gst_percent": "18"},
                {"kind": "product", "catalog": self._ref("light"), "quantity": "2", "unit_price": "250.50",
                 "gst_percent": "12", "hsn": "9405"},
                {"kind": "product", "catalog": self._ref("fan"), "quantity": "1", "unit_price": "1000", "gst_percent": "18"},
                {"kind": "charge", "description": "Freight", "unit_price": "100", "gst_percent": "18"},
            ]
        for number, line in enumerate(lines, start=1):
            for field, value in line.items():
                form[f"item-{number}-{field}"] = value
        form.update(changes)
        return form

    def _bills(self):
        return fetch_all("SELECT * FROM VendorBills WHERE VendorID IN (%s, %s) ORDER BY BillID;",
                         (self.vendor["VendorID"], self.other_vendor["VendorID"]))

    def _history(self):
        return fetch_all("SELECT * FROM StockHistory WHERE ProductID IN (%s, %s, %s) ORDER BY HistoryID;",
                         tuple(product["id"] for product in self.products.values()))

    def _add(self, client=None, **kwargs):
        return (client or self.admin).post("/employee/vendor-bills/add", data=self._form(**kwargs))

    # -- access --------------------------------------------------------------

    def test_employees_cannot_reach_bills(self):
        self._add()
        bill = self._bills()[0]["BillID"]
        for path in ("/employee/vendor-bills", "/employee/vendor-bills/add", f"/employee/vendor-bills/{bill}"):
            self.assertEqual(self.staff.get(path).status_code, 403, path)
        self.assertEqual(self.staff.post("/employee/vendor-bills/add", data=self._form(bill_number="X")).status_code, 403)
        self.assertEqual(self.staff.post(f"/employee/vendor-bills/{bill}/cancel",
                                         data={"csrf_token": CSRF, "reason": "x"}).status_code, 403)
        self.assertEqual(len(self._bills()), 1)
        self.assertEqual(self._bills()[0]["Status"], "Posted")

        anonymous = app.test_client().get("/employee/vendor-bills")
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn("/employee/login", anonymous.headers["Location"])

        # The vendor page and the menu show nothing about bills to an Employee.
        page = self.staff.get(f"/employee/vendors/{self.vendor['VendorID']}").get_data(as_text=True)
        self.assertNotIn("INV/26/001", page)
        self.assertNotIn("vendor-bills", page)
        admin_page = self.admin.get(f"/employee/vendors/{self.vendor['VendorID']}").get_data(as_text=True)
        self.assertIn("INV/26/001", admin_page)
        self.assertIn("Vendor bills", admin_page)

    def test_csrf_is_required(self):
        form = self._form()
        del form["csrf_token"]
        self.admin.post("/employee/vendor-bills/add", data=form)
        self.assertEqual(self._bills(), [])
        self.assertEqual(self._stock("fan"), 5)

    # -- saving --------------------------------------------------------------

    def test_saving_adds_stock_and_works_out_totals(self):
        response = self._add()
        self.assertEqual(response.status_code, 302)
        bill = self._bills()[0]
        self.assertIn(f"/employee/vendor-bills/{bill['BillID']}", response.headers["Location"])
        self.assertEqual((bill["Status"], bill["BillNumber"], bill["TaxType"]), ("Posted", "INV/26/001", "CGST_SGST"))

        self.assertEqual(self._stock("fan"), 9)     # 5 + 3 + 1
        self.assertEqual(self._stock("light"), 7)   # 5 + 2
        history = self._history()
        self.assertEqual(len(history), 2, "One StockHistory row per product, not per line")
        fan = next(row for row in history if row["ProductID"] == self.products["fan"]["id"])
        self.assertEqual((fan["TransactionType"], fan["OldStock"], fan["NewStock"], fan["QuantityChanged"]),
                         ("STOCK_IN", 5, 9, 4))
        self.assertEqual((fan["ReferenceType"], fan["ReferenceID"]), ("VENDOR_BILL", bill["BillID"]))
        self.assertIn("INV/26/001", fan["Reason"])
        self.assertNotIn("1000", fan["Reason"], "Stock history is visible to Employees: no prices in it")

        details = vendor_bill_service.get_bill(bill["BillID"])
        totals = details["totals"]
        # Taxable: 3000 + 501 + 1000 + 100 = 4601. GST: 540 + 60.12 + 180 + 18 = 798.12
        self.assertEqual(totals["taxable"], Decimal("4601.00"))
        self.assertEqual(totals["gst"], Decimal("798.12"))
        self.assertEqual(totals["cgst"] + totals["sgst"], totals["gst"])
        self.assertEqual(totals["igst"], Decimal("0"))
        self.assertEqual(totals["grand_total"], Decimal("5399.12"))
        listed = vendor_bill_service.get_bills({"vendor_id": self.vendor["VendorID"]}, 1, 10)[0]
        self.assertEqual(Decimal(listed["BillTotal"]), totals["grand_total"])
        self.assertEqual([line["LineType"] for line in details["lines"]], ["Product", "Product", "Product", "Charge"])
        self.assertEqual(details["lines"][3]["Quantity"], 1, "A charge with no quantity counts once")
        self.assertEqual(details["lines"][0]["Description"], "billtest_fan · Testbrand · T1")

        page = self.admin.get(f"/employee/vendor-bills/{bill['BillID']}").get_data(as_text=True)
        self.assertIn("₹5,399.12", page)
        self.assertIn("5 → 9", page)
        listing = self.admin.get("/employee/vendor-bills?search=freight").get_data(as_text=True)
        self.assertIn("INV/26/001", listing)

    def test_rounding_and_round_off(self):
        lines = [{"kind": "product", "catalog": self._ref("fan"), "quantity": "1", "unit_price": "0.25",
                  "gst_percent": "18"},
                 {"kind": "product", "catalog": self._ref("light"), "quantity": "1", "unit_price": "10.05",
                  "gst_percent": "5"}]
        self._add(lines=lines, tax_type="CGST_SGST", round_off="-0.40")
        bill = self._bills()[0]
        totals = vendor_bill_service.get_bill(bill["BillID"])["totals"]
        # GST 0.045 -> 0.05 and 0.5025 -> 0.50; CGST/SGST halves add back to the GST exactly.
        self.assertEqual(totals["gst"], Decimal("0.55"))
        self.assertEqual(totals["cgst"] + totals["sgst"], Decimal("0.55"))
        self.assertEqual(totals["grand_total"], Decimal("10.30") + Decimal("0.55") - Decimal("0.40"))
        listed = vendor_bill_service.get_bills({"vendor_id": self.vendor["VendorID"]}, 1, 10)[0]
        self.assertEqual(Decimal(listed["BillTotal"]), totals["grand_total"])

    def test_no_gst_bill_ignores_rates(self):
        self._add(vendor=self.other_vendor["reference"], tax_type="NONE",
                  lines=[{"kind": "product", "catalog": self._ref("fan"), "quantity": "2", "unit_price": "100",
                          "gst_percent": "abc"}])
        bill = self._bills()[0]
        details = vendor_bill_service.get_bill(bill["BillID"])
        self.assertEqual(details["lines"][0]["GSTPercent"], Decimal("0"))
        self.assertEqual(details["totals"]["grand_total"], Decimal("200.00"))
        self.assertEqual(self._stock("fan"), 7)

    def test_igst_bill(self):
        self._add(tax_type="IGST", lines=[{"kind": "product", "catalog": self._ref("fan"), "quantity": "1",
                                           "unit_price": "1000", "gst_percent": "18"}])
        totals = vendor_bill_service.get_bill(self._bills()[0]["BillID"])["totals"]
        self.assertEqual((totals["igst"], totals["cgst"], totals["sgst"]), (Decimal("180.00"), 0, 0))

    def test_invalid_bills_save_nothing(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        cases = {
            "vendor": self._form(vendor="Somebody [#999999999]"),
            "bill_number": self._form(bill_number="  "),
            "bill_date": self._form(bill_date=tomorrow),
            "tax_type": self._form(tax_type="VAT"),
            "round_off": self._form(round_off="25"),
            "item-1-catalog": self._form(lines=[{"kind": "product", "catalog": "Mystery fan [#999999999]",
                                                 "quantity": "1", "unit_price": "1", "gst_percent": "18"}]),
            "item-1-catalog ": self._form(lines=[{"kind": "product", "catalog": self._ref("old"), "quantity": "1",
                                                  "unit_price": "1", "gst_percent": "18"}]),
            "item-1-description": self._form(lines=[{"kind": "charge", "unit_price": "50", "gst_percent": "18"}]),
            "item-1-quantity": self._form(lines=[{"kind": "product", "catalog": self._ref("fan"), "quantity": "0",
                                                  "unit_price": "1", "gst_percent": "18"}]),
            "item-1-unit_price": self._form(lines=[{"kind": "product", "catalog": self._ref("fan"), "quantity": "1",
                                                    "unit_price": "-5", "gst_percent": "18"}]),
            "item-1-gst_percent": self._form(lines=[{"kind": "product", "catalog": self._ref("fan"), "quantity": "1",
                                                     "unit_price": "5", "gst_percent": ""}]),
            "item-1-hsn": self._form(lines=[{"kind": "product", "catalog": self._ref("fan"), "quantity": "1",
                                             "unit_price": "5", "gst_percent": "18", "hsn": "12"}]),
            "items": self._form(lines=[]),
        }
        for key, form in cases.items():
            with self.subTest(key):
                response = self.admin.post("/employee/vendor-bills/add", data=form)
                self.assertEqual(response.status_code, 200)
                self.assertIn("Not saved yet", response.get_data(as_text=True))
                data, errors = vendor_bill_service.validate_bill(form)
                self.assertIn(key.strip(), errors)
        self.assertEqual(self._bills(), [])
        self.assertEqual(self._history(), [])
        self.assertEqual(self._stock("fan"), 5)

    def test_duplicate_bill_number_is_refused_per_vendor(self):
        self._add()
        response = self._add()
        self.assertIn("already has a bill with this number", response.get_data(as_text=True))
        self.assertEqual(len(self._bills()), 1)
        self.assertEqual(self._stock("fan"), 9)
        # The same number from a different vendor is a different bill.
        self.assertEqual(self._add(vendor=self.other_vendor["reference"], tax_type="NONE").status_code, 302)
        self.assertEqual(len(self._bills()), 2)

    def test_database_refuses_duplicate_even_without_the_check(self):
        data, errors = vendor_bill_service.validate_bill(self._form())
        self.assertEqual(errors, {})
        employee = fetch_one("SELECT EmployeeID FROM Employees WHERE UserID = %s;", (self.user_ids["Admin"],))["EmployeeID"]
        vendor_bill_service.create_bill(data, self.user_ids["Admin"], employee)
        with self.assertRaises(vendor_bill_service.DuplicateBillError):
            vendor_bill_service.create_bill(data, self.user_ids["Admin"], employee)
        self.assertEqual(len(self._bills()), 1)
        self.assertEqual(self._stock("fan"), 9, "The refused bill must not add stock")

    def test_product_deactivated_after_checking_saves_nothing(self):
        data, errors = vendor_bill_service.validate_bill(self._form())
        self.assertEqual(errors, {})
        execute("UPDATE Catalog SET IsActive = 0 WHERE id = %s;", (self.products["light"]["id"],))
        employee = fetch_one("SELECT EmployeeID FROM Employees WHERE UserID = %s;", (self.user_ids["Admin"],))["EmployeeID"]
        with self.assertRaises(vendor_bill_service.BillError):
            vendor_bill_service.create_bill(data, self.user_ids["Admin"], employee)
        self.assertEqual(self._bills(), [])
        self.assertEqual(self._history(), [])
        self.assertEqual((self._stock("fan"), self._stock("light")), (5, 5))

    def test_admin_without_employee_record_saves_nothing(self):
        response = self._add(client=self.unlinked)
        self.assertIn("not linked to an employee record", response.get_data(as_text=True))
        self.assertEqual(self._bills(), [])
        self.assertEqual(self._stock("fan"), 5)

    def test_vendor_preselected_and_copy(self):
        page = self.admin.get(f"/employee/vendor-bills/add?vendor_id={self.vendor['VendorID']}").get_data(as_text=True)
        self.assertIn(f'value="{self.vendor["reference"]}"', page.replace("&#39;", "'"))
        self.assertIn('<option value="CGST_SGST" selected>', page, "Vendor GSTIN state 37 = seller state")
        self.assertEqual(self.admin.get("/employee/vendor-bills/add?vendor_id=999999999").status_code, 404)

        self._add()
        bill = self._bills()[0]["BillID"]
        page = self.admin.get(f"/employee/vendor-bills/add?copy={bill}").get_data(as_text=True)
        self.assertIn('value="INV/26/001"', page)
        self.assertIn('value="250.50"', page)
        self.assertIn('value="Freight"', page)

    # -- cancelling ----------------------------------------------------------

    def _cancel(self, bill_id, reason="Entered twice", client=None):
        return (client or self.admin).post(f"/employee/vendor-bills/{bill_id}/cancel",
                                           data={"csrf_token": CSRF, "reason": reason})

    def test_cancel_takes_stock_back_out(self):
        self._add()
        bill = self._bills()[0]["BillID"]

        response = self._cancel(bill, reason="  ")
        self.assertEqual(response.status_code, 400)
        self.assertIn("Give a reason", response.get_data(as_text=True))
        self.assertEqual(self._bills()[0]["Status"], "Posted")

        self.assertEqual(self._cancel(bill).status_code, 302)
        cancelled = self._bills()[0]
        self.assertEqual((cancelled["Status"], cancelled["CancelReason"], cancelled["CancelledBy"]),
                         ("Cancelled", "Entered twice", self.user_ids["Admin"]))
        self.assertIsNone(cancelled["ActiveBillNumber"])
        self.assertEqual((self._stock("fan"), self._stock("light")), (5, 5))
        outs = [row for row in self._history() if row["TransactionType"] == "STOCK_OUT"]
        self.assertEqual(len(outs), 2)
        self.assertTrue(all(row["ReferenceID"] == bill and "Entered twice" in row["Reason"] for row in outs))

        self.assertEqual(self._cancel(bill).status_code, 400, "Cannot cancel twice")
        self.assertEqual(self._stock("fan"), 5)

        # A cancelled bill's number can be entered again, corrected.
        self.assertEqual(self._add().status_code, 302)
        self.assertEqual([row["Status"] for row in self._bills()], ["Cancelled", "Posted"])
        self.assertEqual(self._stock("fan"), 9)
        page = self.admin.get(f"/employee/vendor-bills/{bill}").get_data(as_text=True)
        self.assertIn("Cancelled", page)
        self.assertNotIn('id="cancel"', page)

    def test_cancel_refused_when_stock_is_gone(self):
        self._add()
        bill = self._bills()[0]["BillID"]
        execute("UPDATE Catalog SET stock_quantity = 2 WHERE id = %s;", (self.products["fan"]["id"],))  # sold 7
        response = self._cancel(bill)
        self.assertEqual(response.status_code, 400)
        self.assertIn("already been sold or moved", response.get_data(as_text=True))
        self.assertEqual(self._bills()[0]["Status"], "Posted")
        self.assertEqual((self._stock("fan"), self._stock("light")), (2, 7), "Nothing taken out, not even light")
        self.assertEqual(len(self._history()), 2)

    def test_cancel_works_for_deactivated_product(self):
        self._add()
        bill = self._bills()[0]["BillID"]
        execute("UPDATE Catalog SET IsActive = 0 WHERE id = %s;", (self.products["light"]["id"],))
        self.assertEqual(self._cancel(bill).status_code, 302)
        self.assertEqual(self._stock("light"), 5)

    def test_cancel_needs_employee_record(self):
        self._add()
        bill = self._bills()[0]["BillID"]
        response = self._cancel(bill, client=self.unlinked)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._bills()[0]["Status"], "Posted")
        self.assertEqual(self._stock("fan"), 9)


if __name__ == "__main__":
    unittest.main()
