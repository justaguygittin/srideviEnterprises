"""
=========================================================
Project : Sridevi Enterprises
File    : test_portal_layout.py
Purpose : Tests for the portal menu, the two dashboards and the
          Maintenance Mode control.

          SAFETY: refuses to run unless DB_HOST is a local address. Creates
          only portaltest_ accounts and deletes them. Maintenance Mode is
          mocked, never really switched.

Run     : python -m unittest tests.test_portal_layout -v

Author  : Srikar
=========================================================
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mysql.connector  # noqa: E402

from config import Config  # noqa: E402

if Config.DB_HOST not in ("127.0.0.1", "localhost", "::1"):
    raise SystemExit("Refusing to run: these tests only run against a local development database.")

from app import app  # noqa: E402
from database.db import execute, fetch_one  # noqa: E402
from services import portal_service  # noqa: E402
from services.enquiry_service import get_customer_count, get_enquiry_count  # noqa: E402
from services.invoice_service import get_invoice_count  # noqa: E402
from services.product_service import get_product_count  # noqa: E402

PREFIX = "portaltest_"
SIDEBAR = 'class="portal-sidebar"'
PUBLIC_NAVBAR = 'id="mainNavbar"'

SHARED_PAGES = (
    "/employee/dashboard", "/employee/products", "/employee/products/add", "/employee/inventory",
    "/employee/inventory/transaction", "/employee/departments", "/employee/enquiries", "/employee/customers",
    "/employee/invoices", "/employee/invoices/new", "/employee/account/password",
    "/employee/vendors", "/employee/vendors/add",
)
ADMIN_PAGES = ("/admin/employees", "/admin/employees/add", "/admin/invoice-numbering", "/employee/vendors/import")


class PortalLayoutTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        app.config["TESTING"] = True
        app.config["SESSION_COOKIE_SECURE"] = False
        execute("DELETE FROM Users WHERE Username LIKE %s;", (PREFIX + "%",))
        cls.clients = {}
        for role in ("Admin", "Employee"):
            execute("INSERT INTO Users (Username, Password, Role) VALUES (%s, %s, %s);", (PREFIX + role, "!", role))
            user = fetch_one("SELECT UserID FROM Users WHERE Username = %s;", (PREFIX + role,))
            client = app.test_client()
            with client.session_transaction() as sess:
                sess.update(_csrf_token="test-csrf", UserID=user["UserID"], Role=role,
                            Username=PREFIX + role, SessionEpoch=0)
            cls.clients[role] = client

    @classmethod
    def tearDownClass(cls):
        execute("DELETE FROM Users WHERE Username LIKE %s;", (PREFIX + "%",))

    def _html(self, role, path):
        response = self.clients[role].get(path)
        self.assertEqual(response.status_code, 200, f"{role} {path}")
        return response.get_data(as_text=True)

    def test_every_portal_page_has_the_sidebar_and_one_active_link(self):
        for role, pages in (("Admin", SHARED_PAGES + ADMIN_PAGES), ("Employee", SHARED_PAGES)):
            for path in pages:
                html = self._html(role, path)
                sidebar = html[html.index(SIDEBAR):html.index("</aside>")]
                self.assertNotIn(PUBLIC_NAVBAR, html, path)
                self.assertEqual(sidebar.count('aria-current="page"'), 1, path)
                self.assertEqual("Manage" in sidebar, role == "Admin", path)

    def test_admin_pages_are_refused_to_employees(self):
        for path in ADMIN_PAGES:
            self.assertEqual(self.clients["Employee"].get(path).status_code, 403, path)

    def test_customer_and_login_pages_keep_the_public_navbar(self):
        client = app.test_client()
        for path in ("/", "/products", "/contact", "/employee/login"):
            html = client.get(path).get_data(as_text=True)
            self.assertIn(PUBLIC_NAVBAR, html, path)
            self.assertNotIn(SIDEBAR, html, path)

    def test_dashboards_differ_by_role(self):
        admin = self._html("Admin", "/employee/dashboard")
        employee = self._html("Employee", "/employee/dashboard")
        for text in ("Recent enquiries", "System status", "/employee/maintenance", "Add employee"):
            self.assertIn(text, admin)
            self.assertNotIn(text, employee)
        for html in (admin, employee):
            for text in ("New invoice", "type=stock_in", "type=stock_out", "Add product", "Stock health"):
                self.assertIn(text, html)

    def test_nav_counts_match_their_pages(self):
        self.assertEqual(portal_service.get_nav_counts(), {
            "invoices": get_invoice_count({}), "enquiries": get_enquiry_count({}),
            "products": get_product_count({}), "customers": get_customer_count({}),
        })

    def test_pages_survive_a_nav_count_failure(self):
        with mock.patch.object(portal_service, "fetch_one", side_effect=mysql.connector.Error("down")):
            self.assertIn(SIDEBAR, self._html("Employee", "/employee/dashboard"))

    def test_maintenance_needs_admin_and_csrf(self):
        with mock.patch("routes.employee.set_maintenance_enabled") as switch:
            url = "/employee/maintenance"
            response = self.clients["Employee"].post(url, data={"state": "enable", "csrf_token": "test-csrf"})
            self.assertEqual(response.status_code, 403)
            response = self.clients["Admin"].post(url, data={"state": "enable"})
            self.assertEqual(response.status_code, 302)
            switch.assert_not_called()
            self.clients["Admin"].post(url, data={"state": "enable", "csrf_token": "test-csrf"})
            switch.assert_called_once()


if __name__ == "__main__":
    unittest.main()
