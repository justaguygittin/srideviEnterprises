"""
=========================================================
Project : Sridevi Enterprises
File    : test_vendors.py
Purpose : Tests for the vendor list, its Admin-only payment details and
          the Excel import.

          SAFETY: refuses to run unless DB_HOST is a local address. Creates
          only vendtest_ accounts and vendors created by them, deletes them
          afterwards, and asserts every existing vendor is unchanged.
          Bank, UPI and GSTIN values here are made up.

Run     : python -m unittest tests.test_vendors -v

Author  : Srikar
=========================================================
"""

import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import Workbook, load_workbook  # noqa: E402

from config import Config  # noqa: E402

if Config.DB_HOST not in ("127.0.0.1", "localhost", "::1"):
    raise SystemExit("Refusing to run: these tests only run against a local development database.")

from app import app  # noqa: E402
from database.db import execute, fetch_all, fetch_one  # noqa: E402
from services.vendor_service import DuplicateVendorError, create_vendors, validate_vendor  # noqa: E402

PREFIX = "vendtest_"
GSTIN = "37ABCDE1234F1Z5"
ACCOUNT = "000123456789"
IFSC = "TEST0001234"
BANK = "Vendtest Co-operative Bank"
UPI = "vendtest@examplebank"


def _cleanup():
    for user in fetch_all("SELECT UserID FROM Users WHERE Username LIKE %s;", (PREFIX + "%",)):
        execute("DELETE FROM Vendors WHERE CreatedBy = %s;", (user["UserID"],))
        execute("DELETE FROM Users WHERE UserID = %s;", (user["UserID"],))


def _workbook(*rows) -> bytes:
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


class VendorTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        app.config["SESSION_COOKIE_SECURE"] = False
        if fetch_one("SHOW TABLES LIKE 'Vendors';") is None:
            raise unittest.SkipTest("Migration 021 is not applied to the local database.")
        _cleanup()
        cls.existing = fetch_all("SELECT * FROM Vendors ORDER BY VendorID;")
        cls.user_ids = {}
        for role in ("Admin", "Employee"):
            # The password is never used: sessions are set directly.
            execute("INSERT INTO Users (Username, Password, Role) VALUES (%s, %s, %s);", (PREFIX + role, "!", role))
            cls.user_ids[role] = fetch_one("SELECT UserID FROM Users WHERE Username = %s;", (PREFIX + role,))["UserID"]

    @classmethod
    def tearDownClass(cls):
        _cleanup()
        assert fetch_all("SELECT * FROM Vendors ORDER BY VendorID;") == cls.existing, "Existing vendors were modified!"

    def setUp(self):
        for user_id in self.user_ids.values():
            execute("DELETE FROM Vendors WHERE CreatedBy = %s;", (user_id,))
        self.admin = self._client("Admin")
        self.employee = self._client("Employee")

    def _client(self, role):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess.update(_csrf_token="test-csrf", UserID=self.user_ids[role], Role=role,
                        Username=PREFIX + role, SessionEpoch=0)
        return client

    def _add(self, client, name="Vendtest Traders", phone="9876543210", **extra):
        response = client.post("/employee/vendors/add", data={
            "csrf_token": "test-csrf", "vendor_name": name, "phone": phone, **extra,
        })
        with client.session_transaction() as sess:
            sess.pop("_flashes", None)  # "... was saved" would show up in later page checks
        return response

    def _row(self, name="Vendtest Traders"):
        return fetch_one("SELECT * FROM Vendors WHERE VendorName = %s;", (name,))

    def _import(self, content, client=None, filename="vendors.xlsx"):
        return (client or self.admin).post("/employee/vendors/import", data={
            "csrf_token": "test-csrf", "file": (io.BytesIO(content), filename),
        }, content_type="multipart/form-data")

    def _full(self, **changes):
        return {"alt_phone": "9876500000", "contact_person": "A Person", "email": "a@example.test",
                "gstin": GSTIN, "address": "1 Test Street", "supplies": "Fans", "bank_name": BANK, "bank_account": ACCOUNT,
                "bank_ifsc": IFSC, "upi_id": UPI, **changes}

    # -- access ----------------------------------------------------------

    def test_anonymous_is_sent_to_login_everywhere(self):
        client = app.test_client()
        for path in ("", "/1", "/add", "/1/edit", "/import", "/import/template"):
            response = client.get("/employee/vendors" + path)
            self.assertEqual(response.status_code, 302, path)
            self.assertIn("/employee/login", response.location)

    def test_employee_cannot_import(self):
        self.assertEqual(self.employee.get("/employee/vendors/import").status_code, 403)
        self.assertEqual(self.employee.get("/employee/vendors/import/template").status_code, 403)
        content = _workbook(["Vendor name", "Phone"], ["Vendtest Traders", "9876543210"])
        self.assertEqual(self._import(content, self.employee).status_code, 403)
        self.assertIsNone(self._row())

    def test_post_without_csrf_saves_nothing(self):
        self.admin.post("/employee/vendors/add", data={"vendor_name": "Vendtest Traders", "phone": "9876543210"})
        self.assertIsNone(self._row())

    def test_unknown_vendor_is_404(self):
        self.assertEqual(self.admin.get("/employee/vendors/999999999").status_code, 404)
        self.assertEqual(self.admin.get("/employee/vendors/999999999/edit").status_code, 404)

    # -- payment details -------------------------------------------------

    def test_employee_never_sees_or_changes_payment_details(self):
        self._add(self.admin, **self._full())
        before = self._row()
        self.assertEqual(before["BankAccountNumber"], ACCOUNT)
        base = f"/employee/vendors/{before['VendorID']}"

        for path in ("/employee/vendors", base, base + "/edit"):
            html = self.employee.get(path).get_data(as_text=True)
            for secret in (ACCOUNT, IFSC, UPI, BANK, "bank_account", "bank_name", "State Bank of India", "Payment details"):
                self.assertNotIn(secret, html, path)

        response = self.employee.post(base + "/edit", data={
            "csrf_token": "test-csrf", "vendor_name": "Vendtest Renamed", "phone": "9876543211",
            "bank_name": "Evil Bank", "bank_account": "999999999999", "bank_ifsc": "EVIL0000000", "upi_id": "",
        })
        self.assertEqual(response.status_code, 302)
        after = self._row("Vendtest Renamed")
        self.assertEqual(after["UpdatedBy"], self.user_ids["Employee"])
        for column in ("BankName", "BankAccountNumber", "BankIFSC", "UPIID"):
            self.assertEqual(after[column], before[column])

    def test_employee_add_ignores_payment_fields(self):
        self._add(self.employee, bank_name=BANK, bank_account=ACCOUNT, bank_ifsc=IFSC, upi_id=UPI)
        row = self._row()
        self.assertIsNone(row["BankName"])
        self.assertIsNone(row["BankAccountNumber"])
        self.assertIsNone(row["BankIFSC"])
        self.assertIsNone(row["UPIID"])

    def test_admin_sees_payment_details(self):
        self._add(self.admin, **self._full())
        html = self.admin.get(f"/employee/vendors/{self._row()['VendorID']}").get_data(as_text=True)
        self.assertIn(ACCOUNT, html)
        self.assertIn(UPI, html)
        self.assertIn(BANK, html)

    def test_bank_name_is_suggested_and_optional(self):
        html = self.admin.get("/employee/vendors/add").get_data(as_text=True)
        self.assertIn('list="bank_name-list"', html)
        self.assertIn('<option value="State Bank of India">', html)
        self._add(self.admin, **self._full(bank_name=""))
        vendor_id = self._row()["VendorID"]
        self.assertIn("Still missing", self.admin.get(f"/employee/vendors/{vendor_id}").get_data(as_text=True))
        self.assertNotIn("Still missing", self.employee.get(f"/employee/vendors/{vendor_id}").get_data(as_text=True))
        _, errors = validate_vendor({"vendor_name": "A", "phone": "9876543210", "bank_name": "B" * 101}, True)
        self.assertEqual(set(errors), {"bank_name"})

    # -- form ------------------------------------------------------------

    def test_only_name_and_phone_are_required(self):
        self.assertEqual(self._add(self.employee).status_code, 302)
        self.assertEqual(self._add(self.employee, name="", phone="").status_code, 200)
        _, errors = validate_vendor({}, include_payment=True)
        self.assertEqual(set(errors), {"vendor_name", "phone"})

    def test_values_are_cleaned_and_checked(self):
        data, errors = validate_vendor({
            "vendor_name": " A ", "phone": "+91 98765-43210", "gstin": GSTIN.lower(), "bank_ifsc": IFSC.lower(),
        }, include_payment=True)
        self.assertEqual(errors, {})
        self.assertEqual((data["vendor_name"], data["phone"], data["gstin"], data["bank_ifsc"]),
                         ("A", "9876543210", GSTIN, IFSC))

        _, errors = validate_vendor({
            "vendor_name": "A" * 151, "phone": "12", "alt_phone": "abc", "email": "x", "gstin": "37",
            "address": "a" * 501, "bank_account": "12", "bank_ifsc": "X", "upi_id": "x",
        }, include_payment=True)
        self.assertEqual(set(errors), {"vendor_name", "phone", "alt_phone", "email", "gstin", "address",
                                       "bank_account", "bank_ifsc", "upi_id"})

    def test_no_gstin_tick_clears_gstin_and_counts_as_complete(self):
        self._add(self.admin, **self._full(has_no_gstin="1"))
        row = self._row()
        self.assertIsNone(row["GSTIN"])
        self.assertEqual(row["HasNoGSTIN"], 1)
        html = self.admin.get(f"/employee/vendors/{row['VendorID']}").get_data(as_text=True)
        self.assertNotIn("Still missing", html)

    def test_duplicates_are_refused_but_a_vendor_can_be_resaved(self):
        self._add(self.admin, gstin=GSTIN)
        self.assertEqual(self._add(self.admin, phone="9876543210").status_code, 200)
        self.assertEqual(self._add(self.admin, name="Vendtest Other", phone="9000000000", gstin=GSTIN).status_code, 200)
        self.assertIsNone(self._row("Vendtest Other"))
        response = self.admin.post(f"/employee/vendors/{self._row()['VendorID']}/edit", data={
            "csrf_token": "test-csrf", "vendor_name": "Vendtest Traders", "phone": "9876543210", "gstin": GSTIN,
        })
        self.assertEqual(response.status_code, 302)

    # -- list ------------------------------------------------------------

    def test_search_filter_and_escaping(self):
        self._add(self.admin, name="Vendtest Alpha", supplies="Ceiling fans zqx")
        self._add(self.admin, name="Vendtest Beta", phone="9000000001", **self._full(supplies="100% cotton zqx"))
        page = self.admin.get("/employee/vendors?search=ceiling+fans+zqx").get_data(as_text=True)
        self.assertIn("Vendtest Alpha", page)
        self.assertNotIn("Vendtest Beta", page)
        page = self.admin.get("/employee/vendors?search=100%25+cotton+zqx").get_data(as_text=True)
        self.assertIn("Vendtest Beta", page)
        page = self.admin.get("/employee/vendors?search=%25zqx").get_data(as_text=True)
        self.assertIn("No vendors match", page)
        page = self.admin.get("/employee/vendors?search=zqx&show=incomplete").get_data(as_text=True)
        self.assertIn("Vendtest Alpha", page)
        self.assertNotIn("Vendtest Beta", page)

    def test_missing_payment_details_are_flagged_to_admin_only(self):
        self._add(self.admin, **self._full(upi_id="", supplies="zqx"))
        url = "/employee/vendors?search=zqx&show=incomplete"
        self.assertIn("Vendtest Traders", self.admin.get(url).get_data(as_text=True))
        self.assertIn("No vendors match", self.employee.get(url).get_data(as_text=True))

    def test_list_is_paged(self):
        rows = [validate_vendor({"vendor_name": f"Vendtest {n:03}", "phone": "9876543210"}, True)[0] for n in range(25)]
        create_vendors(rows, self.user_ids["Admin"])
        first = self.admin.get("/employee/vendors?search=Vendtest").get_data(as_text=True)
        second = self.admin.get("/employee/vendors?search=Vendtest&page=2").get_data(as_text=True)
        self.assertIn("Vendtest 019", first)
        self.assertNotIn("Vendtest 020", first)
        self.assertIn("Vendtest 024", second)

    def test_values_are_escaped_in_html(self):
        self._add(self.admin, name="Vendtest Traders", notes="<script>alert(1)</script>")
        html = self.admin.get(f"/employee/vendors/{self._row()['VendorID']}").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)", html)

    # -- import ----------------------------------------------------------

    def test_import_adds_good_rows_and_reports_the_rest(self):
        content = _workbook(
            ["My vendor sheet"],
            ["Supplier Name", "Mobile No.", "GST No", "Account Number", "IFSC Code", "Name of Bank"],
            ["Vendtest One", 9876543210, GSTIN, 123456789012.0, IFSC, BANK],
            ["Vendtest Two", "+91 90000 00002", "No GSTIN", None, None],
            [None, None, None, None, None],
            ["Vendtest Bad", "12", None, None, None],
            ["Vendtest One", "9876543210", None, None, None],
            ["Vendtest Long", "9000000003", None, 1234567890123456, None],
        )
        html = self._import(content).get_data(as_text=True)
        self.assertIn("2 vendors added", html)
        self.assertIn("3 rows skipped", html)
        for row_number in (6, 7, 8):
            self.assertIn(f"<td>{row_number}</td>", html)
        one, two = self._row("Vendtest One"), self._row("Vendtest Two")
        self.assertEqual((one["Phone"], one["GSTIN"], one["BankAccountNumber"]), ("9876543210", GSTIN, "123456789012"))
        self.assertEqual(one["BankName"], BANK)
        self.assertEqual((two["Phone"], two["HasNoGSTIN"]), ("9000000002", 1))
        self.assertIsNone(self._row("Vendtest Long"))

        self.assertIn("0 vendors added", self._import(content).get_data(as_text=True))
        self.assertEqual(self._row("Vendtest One"), one)

    def test_import_refuses_unusable_files(self):
        cases = [
            (b"not a spreadsheet", "vendors.xlsx", "could not be read"),
            (b"a,b", "vendors.csv", "Only .xlsx"),
            (_workbook(["Colour", "Size"], ["Red", "L"]), "v.xlsx", "No headings found"),
            (_workbook(["Vendor name", "Phone"]), "v.xlsx", "no vendors under them"),
            (b"0" * (2 * 1024 * 1024 + 1), "v.xlsx", "larger than 2 MB"),
        ]
        for content, filename, message in cases:
            self.assertIn(message, self._import(content, filename=filename).get_data(as_text=True), message)

    def test_failed_import_saves_nothing(self):
        rows = [validate_vendor({"vendor_name": name, "phone": "9876543210", "gstin": GSTIN}, True)[0]
                for name in ("Vendtest One", "Vendtest Two")]
        with self.assertRaises(DuplicateVendorError):
            create_vendors(rows, self.user_ids["Admin"])
        self.assertIsNone(self._row("Vendtest One"))

    def test_template_round_trips(self):
        response = self.admin.get("/employee/vendors/import/template")
        workbook = load_workbook(io.BytesIO(response.data))
        sheet = workbook.active
        for column, value in enumerate(["Vendtest One", "9876543210", "", "", "", "", "Yes"], start=1):
            sheet.cell(row=2, column=column, value=value)
        output = io.BytesIO()
        workbook.save(output)
        self.assertIn("1 vendor added", self._import(output.getvalue()).get_data(as_text=True))
        self.assertEqual(self._row("Vendtest One")["HasNoGSTIN"], 1)


if __name__ == "__main__":
    unittest.main()
