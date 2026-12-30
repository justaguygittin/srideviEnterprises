"""
=========================================================
Project : Sridevi Enterprises
File    : gem_contract_fixture.py
Purpose : Build a SYNTHETIC GeM contract PDF for tests, laid out like the
          real ones (bilingual "xx|English :" labels, side-by-side boxes
          with centred labels, ruled product / consignee / specification
          tables, a "View Product" link carrying the GeM product id).

          Every name, number and address here is made up. Real contracts
          hold buyers' personal details and must never be committed: the
          repository is public. To check real contracts, see
          tests/test_gem_contracts.py (GEM_SAMPLE_DIR).

Author  : Srikar
=========================================================
"""

from html import escape

from playwright.sync_api import sync_playwright

PRODUCT_LINK = "https://mkp.gem.gov.in/test-category/test-model/{}-cat.html"


def default_contract(seller_gstin: str) -> dict:
    return {
        "number": "GEMC-511687700000001",
        "date": "28-Nov-2026",
        "mode": "Direct Purchase(DP)",
        "organisation": {"Type": "Central Government", "Ministry": "Ministry of Testing",
                         "Department": "Department of Samples", "Organisation Name": "Test Circle Department of Samples",
                         "Office Zone": "Test Zone"},
        "buyer": {"Designation": "SSPOs", "Contact No.": "08500-111222-", "Email ID": "buyer@example.com",
                  "GSTIN": "37AAAAA0000A1Z5", "Address": ["O/o Test Division Office,",
                                                          "TESTDISTRICT, ANDHRA PRADESH-523001, India"]},
        "paying": {"Role": "PAO", "Payment Mode": "Offline", "Designation": "POSTMASTER, TEST HO",
                   "Email ID": "pao@example.com", "GSTIN": "N",
                   "Address": ["O/o Test Paying Office,", "TESTTOWN, ANDHRA PRADESH-524001, India"]},
        "seller": {"GeM Seller ID": "TESTSELLER0001", "Company Name": "TEST SELLER", "GSTIN": f"{seller_gstin} (R)"},
        "products": [
            {"name": "TESTBRAND Desktop Currency Counting Machine having counting speed Upto 1000 notes per minute",
             "gem_id": "p-5116877-11111111111", "brand": "TESTBRAND", "model": "CC-100 COUNTER",
             "quantity": 3, "unit": "pieces", "mrp": "8,995", "price": "7,650", "tax": "NA", "total": "22,950",
             "warranty": "1 year from the date of satisfactory commissioning", "installation": "Yes"},
            {"name": "OTHERBRAND Paper Shredder Machine", "gem_id": "p-5116877-22222222222", "brand": "OTHERBRAND",
             "model": "PS-20", "quantity": 4, "unit": "pieces", "mrp": "", "price": "12,000.50", "tax": "NA",
             "total": "48,002", "warranty": "2 years", "installation": "No"},
        ],
        "total": "70,952",
        "consignees": [
            # (product index, consignee key, quantity, start, end)
            (0, "a", 1, "28-Nov-2026", "13-Dec-2026"),
            (0, "b", 2, "28-Nov-2026", "20-Dec-2026"),
            (1, "b", 4, "01-Dec-2026", "27-Dec-2026"),
        ],
        "consignee_details": {
            "a": {"Designation": "SSPOs", "Email ID": "buyer@example.com", "Contact": "08500-111222-",
                  "GSTIN": "37AAAAA0000A1Z5", "Address": ["O/o Test Division Office,",
                                                          "TESTDISTRICT, ANDHRA PRADESH-523001, India"]},
            "b": {"Designation": "Postmaster", "Email ID": "branch@example.com", "Contact": "0861-2200000",
                  "GSTIN": "", "Address": ["Head Post Office, Main Road,", "OTHERTOWN, TELANGANA-500001, India"]},
        },
    }


def _value(value) -> str:
    if isinstance(value, list):
        return "<br>".join(escape(part) for part in value)
    return escape(value)


def _box(heading: str, fields: dict) -> str:
    rows = "".join(f'<tr><td class="label">xx|{escape(label)} :</td><td>{_value(value)}</td></tr>'
                   for label, value in fields.items())
    return f'<div class="box"><h3>xx|{heading}</h3><table class="kv">{rows}</table></div>'


def _labelled(fields: dict) -> str:
    lines = []
    for label, value in fields.items():
        if isinstance(value, list):
            lines.append(f"xx|{escape(label)} : " + "<br>".join(escape(part) for part in value))
        else:
            lines.append(f"xx|{escape(label)} : {escape(value)}")
    return "<br>".join(lines)


def contract_html(data: dict) -> str:
    product_rows = ""
    for index, product in enumerate(data["products"], start=1):
        description = (
            f"xx|Product Name : {escape(product['name'])}<br>"
            f'xx|View Product : <a href="{PRODUCT_LINK.format(product["gem_id"])}">Click Here</a><br>'
            f"xx|Brand : {escape(product['brand'])}<br>xx|Brand Type : Registered Brand<br>"
            f"xx|Model: {escape(product['model'])}<br>xx|HSN Code: HSN not specified by seller"
        )
        product_rows += (f"<tr><td>{index}</td><td class='desc'>{description}</td><td>{product['quantity']}</td>"
                         f"<td>{product['unit']}</td><td>{product['mrp']}</td><td>{product['price']}</td>"
                         f"<td>{product['tax']}</td><td>{product['total']}</td></tr>")

    consignee_rows = ""
    for number, (product_index, key, quantity, start, end) in enumerate(data["consignees"], start=1):
        details = {name: value for name, value in data["consignee_details"][key].items() if value}
        consignee_rows += (f"<tr><td>{number}</td><td class='desc'>{_labelled(details)}</td>"
                           f"<td>{escape(data['products'][product_index]['name'])}</td><td>-</td>"
                           f"<td>{quantity}</td><td>{start}</td><td>{end}</td></tr>")

    specs = ""
    for product in data["products"]:
        specs += (f'<table class="grid"><tr><th colspan="3">Product Specification for {escape(product["name"])}</th></tr>'
                  f"<tr><th>xx|Specification</th><th>xx|Sub-Spec</th><th>xx|Value</th></tr>"
                  f"<tr><td>Display</td><td>Display</td><td>LCD</td></tr>"
                  f"<tr><td>Service, Warranty</td><td>Comprehensive warranty for complete unit</td>"
                  f"<td>{escape(product['warranty'])}</td></tr>"
                  f"<tr><td></td><td>Installation and Commissioning inclusive in the scope of supply</td>"
                  f"<td>{product['installation']}</td></tr></table>")

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
        body {{ font: 9px Arial, sans-serif; margin: 20px; }}
        .head {{ text-align: right; margin-bottom: 8px; }}
        .two {{ display: flex; gap: 0; border: 1px solid #000; }}
        .two > .box {{ flex: 1; padding: 4px; }}
        .two > .box + .box {{ border-left: 1px solid #000; }}
        .box h3 {{ font-size: 11px; margin: 2px 0 4px; }}
        table.kv td {{ vertical-align: middle; padding: 1px 4px; }}
        table.kv td.label {{ width: 150px; }}
        table.grid {{ border-collapse: collapse; width: 100%; margin-top: 8px; }}
        table.grid td, table.grid th {{ border: 1px solid #000; padding: 3px; vertical-align: top; }}
        .desc {{ width: 45%; }}
    </style></head><body>
    <div class="head">xx|Contract No: {data['number']}<br>xx|Generated Date : {data['date']}<br>
        xx|Procurement Mode: {escape(data['mode'])}</div>
    <div class="two">{_box('Organisation Details', data['organisation'])}{_box('Buyer Details', data['buyer'])}</div>
    <div class="two">{_box('Financial Approval Detail', {'IFD Concurrence': 'No'})}{_box('Paying Authority Details', data['paying'])}</div>
    <div class="two">{_box('Seller Details', data['seller'])}</div>
    <h3>xx|Product Details</h3>
    <table class="grid">
        <tr><th>#</th><th>xx|Item Description</th><th>Ordered Quantity</th><th>Unit</th><th>MRP</th>
            <th>Offer Price</th><th>Tax Bifurcation</th><th>Price</th></tr>
        {product_rows}
        <tr><td colspan="7">xx|Total Order Value (in INR)</td><td>{data['total']}</td></tr>
    </table>
    <h3>xx|Consignee Detail</h3>
    <table class="grid">
        <tr><th>S.No</th><th>Consignee</th><th>Item</th><th>Lot No.</th><th>Quantity</th>
            <th>Delivery Start After</th><th>Delivery To Be Completed By</th></tr>
        {consignee_rows}
    </table>
    {specs}
    </body></html>"""


def build_contract_pdf(data: dict) -> bytes:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page()
            page.set_content(contract_html(data))
            return page.pdf(format="A4", print_background=True)
        finally:
            browser.close()
