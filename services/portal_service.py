"""
=========================================================
Project : Sridevi Enterprises
File    : portal_service.py
Purpose : Data shared by every portal page (the navigation counts).

Author  : Srikar
=========================================================
"""

import logging

import mysql.connector

from database.db import fetch_one

logger = logging.getLogger(__name__)


def get_nav_counts() -> dict[str, int]:
    """
    Return the record counts shown beside the portal menu's links.

    One query, because this runs on every portal page. The numbers match
    the totals on the pages they link to (a customer is one distinct
    enquiry email's latest enquiry - see enquiry_service.get_customers()).
    A failure here returns {} so the menu still renders without counts.
    """

    try:
        return fetch_one("""
            SELECT
                (SELECT COUNT(*) FROM Invoices) AS invoices,
                (SELECT COUNT(*) FROM Enquiries) AS enquiries,
                (SELECT COUNT(*) FROM Catalog) AS products,
                (SELECT COUNT(*)
                 FROM Enquiries e
                 JOIN (SELECT Email, MAX(EnquiryDate) AS LastEnquiryDate
                       FROM Enquiries GROUP BY Email) latest
                   ON latest.Email = e.Email AND latest.LastEnquiryDate = e.EnquiryDate) AS customers;
        """) or {}
    except mysql.connector.Error:
        logger.exception("Portal navigation counts could not be loaded")
        return {}
