"""
Showroom map on the Contact and home pages. Renders both with patched
configuration; never writes to the database.

Run: venv/Scripts/python.exe -m unittest tests.test_showroom_map
"""

import unittest
from unittest import mock
from urllib.parse import quote_plus

import config
from app import app
from config import Config


def _urls(query):
    q = config._map_query(query)
    if not q:
        return "", ""
    return (
        "https://www.google.com/maps?q=" + quote_plus(q) + "&output=embed",
        "https://www.google.com/maps/dir/?api=1&destination=" + quote_plus(q),
    )


class ShowroomMapTests(unittest.TestCase):

    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

    def _get_contact(self, query, address="1 Test Road, Testville", path="/contact"):
        embed, directions = _urls(query)
        with mock.patch.object(Config, "SHOWROOM_MAP_EMBED_URL", embed), \
             mock.patch.object(Config, "SHOWROOM_DIRECTIONS_URL", directions), \
             mock.patch.object(Config, "BUSINESS_ADDRESS", address):
            response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_map_and_directions_render_when_configured(self):
        html = self._get_contact("Sridevi Enterprises, Testville")
        self.assertIn('id="map-title"', html)
        self.assertIn("https://www.google.com/maps?q=Sridevi+Enterprises%2C+Testville&amp;output=embed", html)
        self.assertIn("https://www.google.com/maps/dir/?api=1&amp;destination=Sridevi+Enterprises%2C+Testville", html)
        self.assertIn('loading="lazy"', html)
        self.assertIn('rel="noopener noreferrer"', html)
        self.assertNotIn("map coming soon", html)

    def test_map_hidden_when_not_configured(self):
        html = self._get_contact("", address="")
        self.assertNotIn('id="map-title"', html)
        self.assertNotIn("google.com/maps", html)

    def test_home_page_map(self):
        html = self._get_contact("Sridevi Enterprises, Testville", path="/")
        self.assertIn("https://www.google.com/maps?q=Sridevi+Enterprises%2C+Testville&amp;output=embed", html)
        self.assertIn("Get Directions", html)
        self.assertNotIn("map coming soon", html)

        html = self._get_contact("", address="", path="/")
        self.assertNotIn("google.com/maps", html)
        self.assertNotIn("map coming soon", html)

    def test_query_is_url_encoded(self):
        html = self._get_contact('Shop "A" & <b>Co</b>')
        self.assertNotIn("<b>Co</b>", html)
        self.assertIn("q=Shop+%22A%22+%26+%3Cb%3ECo%3C%2Fb%3E", html)

    def test_map_query_normalisation(self):
        self.assertEqual(config._map_query("  12 Main St,\n  Town  "), "12 Main St, Town")
        self.assertEqual(config._map_query(""), "")
        self.assertEqual(config._map_query(None), "")
        self.assertEqual(len(config._map_query("x" * 500)), 200)


if __name__ == "__main__":
    unittest.main()
