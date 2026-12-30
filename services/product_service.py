"""
=========================================================
Project : Sridevi Enterprises
File    : product_service.py
Purpose : Product catalog retrieval and filtering services.

Author  : Srikar
=========================================================
"""

import re
from decimal import Decimal
from typing import Any

from database.db import execute, fetch_all, fetch_one, transaction
from services.image_service import delete_image_file, delete_product_folder, save_product_images


# Prices are stored in DECIMAL(10, 2) columns (Catalog.offer_price,
# InvoiceItems.UnitPrice), so a valid price is at most 8 whole digits and 2
# decimal places. More decimals are rejected rather than silently rounded -
# an employee should see exactly the amount that will be saved or billed.
_PRICE_PATTERN = re.compile(r"^\d{1,8}(\.\d{1,2})?$")


def parse_price(raw: str, allow_zero: bool) -> tuple[Decimal | None, str | None]:
    """
    Parse a submitted rupee price into a Decimal, or return a user-facing error.

    Shared by the Add/Edit Product form (allow_zero=False - a catalog price
    of 0 is exactly the "new product bills at ₹0" problem this field exists
    to prevent) and the Invoice Generator's per-row price override
    (allow_zero=True - the Invoice Generator has always accepted a ₹0 line,
    and that existing behaviour is preserved). Commas and surrounding spaces
    are tolerated ("1,25,000.50"); negatives, letters, and a third decimal
    place are not.
    """

    value = (raw or "").strip().replace(",", "")
    if not value:
        return None, "Please enter a price."
    if not _PRICE_PATTERN.match(value):
        return None, "Price must be a number with at most 2 decimal places (no negative values)."

    price = Decimal(value)
    if price == 0 and not allow_zero:
        return None, "Price must be greater than ₹0."
    return price, None


# Catalog.gst_percent is DECIMAL(5, 2): a rate from 0 to 100 with at most 2
# decimal places. No list of "allowed" slabs is enforced - GST slabs are set
# by the GST Council and change over time, so the rate is whatever the
# employee enters for this model, within the column's range.
_GST_PERCENT_PATTERN = re.compile(r"^\d{1,3}(\.\d{1,2})?$")


def parse_gst_percent(raw: str) -> tuple[Decimal | None, str | None]:
    """
    Parse a submitted GST rate (e.g. "18" or "18.00") into a Decimal, or
    return a user-facing error. Required, with no default: a missing rate is
    what made portal-created products bill at 0% GST. 0 is valid (GST-exempt
    goods) but has to be entered deliberately. A trailing "%" is tolerated.
    """

    value = (raw or "").strip().rstrip("%").strip()
    if not value:
        return None, "Please enter the GST rate (%). Enter 0 for GST-exempt items."
    if not _GST_PERCENT_PATTERN.match(value):
        return None, "GST rate must be a number with at most 2 decimal places (no negative values)."

    gst_percent = Decimal(value)
    if gst_percent > 100:
        return None, "GST rate cannot be more than 100%."
    return gst_percent, None


# A product picked from a portal product box (GeM order lines, vendor bill
# lines) ends in "[#<Catalog.id>]"; the server reads the id from there and
# re-checks the product is active.
CATALOG_REF = re.compile(r"\[#(\d+)\]\s*$")


def catalog_reference(product: dict[str, Any]) -> str:
    """The text shown in a product box for one product; ends in [#id]."""

    parts = [product.get("product_name") or "", product.get("brand") or "", product.get("model") or ""]
    return " · ".join(part for part in parts if part) + f" [#{product['id']}]"


def get_catalog_choices() -> list[dict[str, Any]]:
    """Active products for a portal product box, each with its reference text."""

    products = fetch_all("""
        SELECT id, product_name, brand, model, gst_percent, stock_quantity
        FROM Catalog
        WHERE IsActive = 1 AND product_name IS NOT NULL AND product_name <> ''
        ORDER BY product_name, brand, model, id;
    """)
    for product in products:
        product["reference"] = catalog_reference(product)
    return products


_PLACEHOLDER_IMAGE = "images/placeholder.png"
_SORT_OPTIONS = {
    "newest": "id DESC",
    "name": "product_name ASC",
    "brand": "brand ASC",
}

# v1.0 Sprint 1 (Inventory Dashboard Foundation): temporary global threshold
# used to classify every product's inventory status. A later sprint will
# replace this with a per-product `MinimumStock` column on Catalog - do not
# treat this as permanent. Private: nothing outside get_low_stock_threshold()
# below should reference this constant directly.
_LOW_STOCK_THRESHOLD = 5


def get_low_stock_threshold() -> int:
    """
    Single source of truth for the "low stock" cutoff used by every inventory
    query and by the Inventory Summary page's threshold note.

    v1.0 Sprint 1/2: returns the temporary global _LOW_STOCK_THRESHOLD constant
    above - the same number applies to every product regardless of department,
    category, or typical turnover.

    Future sprint (MinimumStock column): once Catalog gains a per-product
    `MinimumStock` column, this is the ONLY function that needs to change.
    It would stop returning a single int and the call sites below would move
    from a literal `stock_quantity <= %s` comparison to a per-row column
    comparison (e.g. `stock_quantity <= COALESCE(MinimumStock, <fallback>)`).
    No other function in this file, and nothing in routes/employee.py or the
    templates, would need to change.
    """

    return _LOW_STOCK_THRESHOLD


def get_products(filters: dict[str, Any], page: int, per_page: int):
    """Return one paginated page of catalog products matching the supplied filters."""

    where_clause, params = _build_product_filters(filters)

    order_by = _SORT_OPTIONS.get(filters.get("sort"), _SORT_OPTIONS["newest"])
    products = fetch_all(f"""
        SELECT
            id, product_name, NULLIF(TRIM(brand), '') AS brand, Department,
            category, IsActive,
            CASE WHEN stock_quantity > 0 THEN 'In stock' ELSE 'Available on request' END AS availability
        FROM Catalog
        WHERE {where_clause}
        ORDER BY {order_by}
        LIMIT %s OFFSET %s;
    """, tuple(params + [per_page, (page - 1) * per_page]))

    for product in products:
        product["IsActive"] = bool(product["IsActive"])

    add_primary_images(products)
    return products


def get_product_count(filters: dict[str, Any]) -> int:
    """Return the number of catalog products matching the supplied filters."""

    where_clause, params = _build_product_filters(filters)
    result = fetch_one(f"SELECT COUNT(*) AS total FROM Catalog WHERE {where_clause};", tuple(params))
    return result["total"]


def _escape_like(value: str) -> str:
    """
    Escape LIKE wildcard characters (%, _) and the backslash escape character
    itself in user-supplied search text, so a literal % or _ typed into a
    search box is matched as literal text instead of acting as a SQL
    wildcard (which would otherwise silently match every row).
    """

    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _build_product_filters(filters: dict[str, Any]) -> tuple[str, list[Any]]:
    """
    Build the reusable SQL WHERE clause for product listing and count queries.

    v1.0 Sprint 7 (Product Lifecycle Management): `filters["status"]` is
    optional and defaults to no filtering at all (every existing caller
    that doesn't set it - the Employee Products page's default view, the
    Dashboard's catalog count, etc. - keeps seeing every product,
    active and inactive, exactly as before this sprint). Only a caller
    that explicitly asks for "active" or "inactive" gets narrowed.
    Customer-facing routes (services/customer_service.py,
    routes/customer.py) explicitly pass "active" - see AI_CONTEXT.md
    "Customer Site (IsActive Filtering)".
    """

    where_clauses = ["product_name IS NOT NULL", "TRIM(product_name) <> ''"]
    params: list[Any] = []

    status = filters.get("status")
    if status == "active":
        where_clauses.append("IsActive = 1")
    elif status == "inactive":
        where_clauses.append("IsActive = 0")

    search = filters.get("search", "").strip()
    if search:
        like_value = f"%{_escape_like(search)}%"
        where_clauses.append("""(
            product_name LIKE %s OR brand LIKE %s OR Department LIKE %s
            OR category LIKE %s OR model LIKE %s
        )""")
        params.extend([like_value] * 5)

    for field, column in (("department", "Department"), ("category", "category"), ("brand", "brand")):
        if filters.get(field):
            where_clauses.append(f"{column} = %s")
            params.append(filters[field])

    availability = filters.get("availability")
    if availability == "in_stock":
        where_clauses.append("stock_quantity > 0")
    elif availability == "on_request":
        where_clauses.append("stock_quantity <= 0")

    return " AND ".join(where_clauses), params


def get_product_filters():
    """Return database-driven values for product listing/form filters."""

    return {
        "departments": fetch_all("""
            SELECT DISTINCT Department AS value FROM Catalog
            WHERE Department IS NOT NULL AND TRIM(Department) <> '' ORDER BY Department;
        """),
        "categories": fetch_all("""
            SELECT DISTINCT category AS value FROM Catalog
            WHERE category IS NOT NULL AND TRIM(category) <> '' ORDER BY category;
        """),
        "brands": fetch_all("""
            SELECT DISTINCT TRIM(brand) AS value FROM Catalog
            WHERE brand IS NOT NULL AND TRIM(brand) NOT IN ('', 'NA') ORDER BY brand;
        """),
        "department_category_map": _get_department_category_map(),
    }


def _get_department_category_map() -> dict[str, list[str]]:
    """
    Group distinct categories by department, for the Add/Edit Product form's
    cascading Department -> Category searchable dropdown (v1.0 Sprint 4).

    Not used by the customer Products page filter, which keeps its own flat
    `categories` list above (unchanged) - this is an additive key only.
    """

    rows = fetch_all("""
        SELECT DISTINCT Department AS department, category
        FROM Catalog
        WHERE Department IS NOT NULL AND TRIM(Department) <> ''
              AND category IS NOT NULL AND TRIM(category) <> ''
        ORDER BY Department, category;
    """)

    department_category_map: dict[str, list[str]] = {}
    for row in rows:
        department_category_map.setdefault(row["department"], []).append(row["category"])
    return department_category_map


def get_inventory_summary() -> dict[str, int]:
    """
    Return catalog-wide inventory counts using the temporary low-stock threshold.

    Every SUM() is wrapped in COALESCE(..., 0). This is not cosmetic: an
    unfiltered aggregate over an empty table still returns exactly one row,
    with COUNT(*) = 0 but every bare SUM() = NULL - so on a brand-new
    installation with no products yet, the int() conversion below raised
    TypeError and took out both the Employee Dashboard and the Inventory
    Summary page with a 500. Found by the v1.0 Sprint 11 fresh-install
    simulation (see DEPLOYMENT.md "Database Migration Workflow"), which
    boots the app against a database built only from database/schema/.

    _get_inventory_group_summary() below does not need the same treatment:
    it is a GROUP BY, so a group can only exist if it has at least one row.
    """

    threshold = get_low_stock_threshold()
    result = fetch_one("""
        SELECT
            COUNT(*) AS total_products,
            COALESCE(SUM(stock_quantity), 0) AS total_stock_units,
            COALESCE(SUM(CASE WHEN stock_quantity > %s THEN 1 ELSE 0 END), 0) AS healthy_count,
            COALESCE(SUM(CASE WHEN stock_quantity BETWEEN 1 AND %s THEN 1 ELSE 0 END), 0) AS low_stock_count,
            COALESCE(
                SUM(CASE WHEN stock_quantity IS NULL OR stock_quantity = 0 THEN 1 ELSE 0 END), 0
            ) AS out_of_stock_count
        FROM Catalog
        WHERE product_name IS NOT NULL AND TRIM(product_name) <> '';
    """, (threshold, threshold))
    return {key: int(value) for key, value in result.items()}


def get_inventory_by_department():
    """Return per-department product counts, stock totals, and status breakdown."""

    return _get_inventory_group_summary("Department")


def get_inventory_by_category():
    """Return per-category product counts, stock totals, and status breakdown."""

    return _get_inventory_group_summary("category")


def _get_inventory_group_summary(column: str) -> list[dict[str, Any]]:
    """Shared aggregation query behind get_inventory_by_department/_category."""

    rows = fetch_all(f"""
        SELECT
            {column} AS name,
            COUNT(*) AS total_products,
            COALESCE(SUM(stock_quantity), 0) AS total_stock_units,
            SUM(CASE WHEN stock_quantity BETWEEN 1 AND %s THEN 1 ELSE 0 END) AS low_stock_count,
            SUM(CASE WHEN stock_quantity IS NULL OR stock_quantity = 0 THEN 1 ELSE 0 END) AS out_of_stock_count
        FROM Catalog
        WHERE product_name IS NOT NULL AND TRIM(product_name) <> ''
              AND {column} IS NOT NULL AND TRIM({column}) <> ''
        GROUP BY {column}
        ORDER BY {column};
    """, (get_low_stock_threshold(),))

    for row in rows:
        row["total_products"] = int(row["total_products"])
        row["total_stock_units"] = int(row["total_stock_units"])
        row["low_stock_count"] = int(row["low_stock_count"])
        row["out_of_stock_count"] = int(row["out_of_stock_count"])
    return rows


def _stock_status_filter(status: str) -> tuple[str, list[Any]]:
    """Return the WHERE fragment and params identifying one inventory status bucket."""

    if status == "out_of_stock":
        return "(stock_quantity IS NULL OR stock_quantity = 0)", []
    if status == "low_stock":
        return "stock_quantity BETWEEN 1 AND %s", [get_low_stock_threshold()]
    raise ValueError(f"Unknown stock status: {status}")


def get_stock_status_count(status: str) -> int:
    """Return how many catalog products fall into one inventory status bucket."""

    clause, params = _stock_status_filter(status)
    result = fetch_one(f"""
        SELECT COUNT(*) AS total FROM Catalog
        WHERE product_name IS NOT NULL AND TRIM(product_name) <> '' AND {clause};
    """, tuple(params))
    return result["total"]


def get_products_by_stock_status(status: str, page: int, per_page: int):
    """Return one paginated page of catalog products in one inventory status bucket."""

    clause, params = _stock_status_filter(status)
    products = fetch_all(f"""
        SELECT id, product_name, Department, category, NULLIF(TRIM(brand), '') AS brand, stock_quantity
        FROM Catalog
        WHERE product_name IS NOT NULL AND TRIM(product_name) <> '' AND {clause}
        ORDER BY stock_quantity ASC, product_name ASC
        LIMIT %s OFFSET %s;
    """, tuple(params + [per_page, (page - 1) * per_page]))

    for product in products:
        product["product_name"] = _normalise_catalog_text(product["product_name"])
        product["stock_quantity"] = product["stock_quantity"] or 0
    return products


def get_product(product_id: int, include_inactive: bool = False):
    """
    Return one catalog product and its related detail records.

    v1.0 Sprint 7 (Product Lifecycle Management): `include_inactive`
    defaults to False, so an inactive (soft-deleted) product is treated
    exactly like a non-existent one - customer routes (routes/customer.py)
    call this with no arguments and already `abort(404)` on None, so
    inactive products 404 automatically with zero changes there. Employee
    routes (routes/employee.py) pass include_inactive=True so staff can
    still view, edit, and restore a deactivated product.

    DeletedByName is resolved via a LEFT JOIN against Employees (not a
    second query) and is None for an active product or one deactivated
    before an EmployeeID could be resolved.
    """

    product = fetch_one("""
        SELECT
            Catalog.id, Catalog.product_name, NULLIF(TRIM(Catalog.brand), '') AS brand,
            Catalog.Department, Catalog.category, Catalog.model, Catalog.IsActive,
            Catalog.DeletedAt, Catalog.DeletedBy, Employees.Name AS DeletedByName,
            CASE WHEN Catalog.stock_quantity > 0 THEN 'In stock' ELSE 'Available on request' END AS availability
        FROM Catalog
        LEFT JOIN Employees ON Employees.EmployeeID = Catalog.DeletedBy
        WHERE Catalog.id = %s;
    """, (product_id,))

    if product is None:
        return None

    if not product["IsActive"] and not include_inactive:
        return None

    product["IsActive"] = bool(product["IsActive"])
    # TODO: Correct UTF-8 encoding in legacy imported catalog data if its source CSV is updated.
    product["product_name"] = _normalise_catalog_text(product["product_name"])
    product["images"] = get_product_images(product_id)
    product["specifications"] = _get_product_specifications(product_id)
    return product


def _get_product_specifications(product_id: int):
    """Return a product's specification rows, ordered as entered."""

    return fetch_all("""
        SELECT Property AS property, PropertyValue AS value
        FROM ProductDetails WHERE ProductID = %s ORDER BY DetailID;
    """, (product_id,))


def get_related_products(product: dict[str, Any], include_inactive: bool = False):
    """
    Return up to four products from the same department, preferring its category.

    v1.0 Sprint 7: include_inactive defaults to False so the customer-facing
    "Similar Products" section (routes/customer.py, which calls this with no
    extra argument) never surfaces a deactivated product - see AI_CONTEXT.md
    "Customer Site (IsActive Filtering)". Employee product_details keeps its
    pre-sprint behavior unchanged by explicitly passing include_inactive=True.
    """

    active_clause = "" if include_inactive else "AND IsActive = 1"
    related_products = fetch_all(f"""
        SELECT
            id, product_name, NULLIF(TRIM(brand), '') AS brand,
            CASE WHEN stock_quantity > 0 THEN 'In stock' ELSE 'Available on request' END AS availability
        FROM Catalog
        WHERE id <> %s AND Department = %s {active_clause}
        ORDER BY (category = %s) DESC, id DESC
        LIMIT 4;
    """, (product["id"], product["Department"], product["category"]))

    add_primary_images(related_products)
    return related_products


def add_primary_images(products: list[dict[str, Any]]) -> None:
    """Attach each product's first image path with a single gallery query."""

    if not products:
        return

    product_ids = [product["id"] for product in products]
    placeholders = ", ".join(["%s"] * len(product_ids))
    images = fetch_all(f"""
        SELECT product_image.ProductID, product_image.ImageURL
        FROM ProductImages AS product_image
        INNER JOIN (
            SELECT ProductID, MIN(ImageID) AS image_id
            FROM ProductImages
            WHERE ProductID IN ({placeholders}) AND TRIM(ImageURL) <> ''
            GROUP BY ProductID
        ) AS first_image ON first_image.image_id = product_image.ImageID;
    """, tuple(product_ids))
    image_paths = {image["ProductID"]: image["ImageURL"] for image in images}

    for product in products:
        product["image_path"] = image_paths.get(product["id"], _PLACEHOLDER_IMAGE)
        # TODO: Correct UTF-8 encoding in legacy imported catalog data if its source CSV is updated.
        product["product_name"] = _normalise_catalog_text(product["product_name"])


def _normalise_catalog_text(value: str) -> str:
    """Hide replacement characters present in legacy catalog imports."""

    return value.replace("\ufffd", "")


def get_primary_product_image(product_id: int) -> str:
    """Return the first uploaded product image or the shared fallback image."""

    image = fetch_one("""
        SELECT ImageURL FROM ProductImages
        WHERE ProductID = %s AND TRIM(ImageURL) <> ''
        ORDER BY ImageID LIMIT 1;
    """, (product_id,))
    return image["ImageURL"] if image else _PLACEHOLDER_IMAGE


def get_product_images(product_id: int):
    """Return uploaded product gallery images or one fallback image."""

    images = fetch_all("""
        SELECT ImageURL AS image_path FROM ProductImages
        WHERE ProductID = %s AND TRIM(ImageURL) <> '' ORDER BY ImageID;
    """, (product_id,))
    return images or [{"image_path": _PLACEHOLDER_IMAGE, "is_placeholder": True}]


def get_product_images_with_ids(product_id: int):
    """Return a product's images including ImageID, for image management on Edit Product."""

    return fetch_all("""
        SELECT ImageID AS id, ImageURL AS image_path FROM ProductImages
        WHERE ProductID = %s AND TRIM(ImageURL) <> '' ORDER BY ImageID;
    """, (product_id,))


def get_product_for_edit(product_id: int):
    """Return one catalog product's raw editable fields and specifications."""

    product = fetch_one("""
        SELECT id, product_name, Department AS department, category,
               NULLIF(TRIM(brand), '') AS brand, model, stock_quantity,
               offer_price AS price, gst_percent
        FROM Catalog
        WHERE id = %s;
    """, (product_id,))

    if product is None:
        return None

    product["product_name"] = _normalise_catalog_text(product["product_name"])
    product["specifications"] = _get_product_specifications(product_id)
    return product


def validate_product_form(form_data: dict[str, str]) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate and normalize Add/Edit Product form fields."""

    cleaned_data: dict[str, Any] = {
        "product_name": form_data.get("product_name", "").strip(),
        "department": form_data.get("department", "").strip(),
        "category": form_data.get("category", "").strip(),
        "brand": form_data.get("brand", "").strip() or None,
        "model": form_data.get("model", "").strip() or None,
        "stock_quantity": form_data.get("stock_quantity", "").strip(),
        "price": form_data.get("price", "").strip(),
        "gst_percent": form_data.get("gst_percent", "").strip(),
    }
    errors: dict[str, str] = {}

    if not cleaned_data["product_name"]:
        errors["product_name"] = "Please enter a product name."
    elif len(cleaned_data["product_name"]) > 255:
        errors["product_name"] = "Product name must be 255 characters or fewer."

    if not cleaned_data["department"]:
        errors["department"] = "Please enter a department."
    elif len(cleaned_data["department"]) > 100:
        errors["department"] = "Department must be 100 characters or fewer."

    if not cleaned_data["category"]:
        errors["category"] = "Please enter a category."
    elif len(cleaned_data["category"]) > 255:
        errors["category"] = "Category must be 255 characters or fewer."

    if cleaned_data["brand"] and len(cleaned_data["brand"]) > 255:
        errors["brand"] = "Brand must be 255 characters or fewer."

    if cleaned_data["model"] and len(cleaned_data["model"]) > 255:
        errors["model"] = "Model must be 255 characters or fewer."

    stock_quantity_raw = cleaned_data["stock_quantity"]
    if not stock_quantity_raw:
        cleaned_data["stock_quantity"] = 0
    elif not stock_quantity_raw.isdigit():
        errors["stock_quantity"] = "Stock quantity must be a non-negative whole number."
    else:
        cleaned_data["stock_quantity"] = int(stock_quantity_raw)

    # Saved to Catalog.offer_price - the GST-inclusive price the Invoice
    # Generator autofills (get_product_variants / get_catalog_product_for_invoice).
    # Each Catalog row is one model, so this only ever sets this one model's
    # price. Never shown on the public site, which shows "Contact for Pricing".
    # On error the raw string is kept so the form re-displays what was typed.
    price, price_error = parse_price(cleaned_data["price"], allow_zero=False)
    if price_error:
        errors["price"] = price_error
    else:
        cleaned_data["price"] = price

    # Saved to Catalog.gst_percent - the rate the Invoice Generator applies to
    # this model (price above is GST-inclusive). Same raw-string-on-error rule.
    gst_percent, gst_error = parse_gst_percent(cleaned_data["gst_percent"])
    if gst_error:
        errors["gst_percent"] = gst_error
    else:
        cleaned_data["gst_percent"] = gst_percent

    return cleaned_data, errors


def validate_specifications(
    properties: list[str], values: list[str]
) -> tuple[list[tuple[str, str]], str | None]:
    """Pair, trim, and validate submitted specification rows, skipping fully blank rows."""

    specifications: list[tuple[str, str]] = []

    for property_name, property_value in zip(properties, values):
        property_name = property_name.strip()
        property_value = property_value.strip()

        if not property_name and not property_value:
            continue
        if not property_name or not property_value:
            return [], "Each specification needs both a property and a value."
        if len(property_name) > 100 or len(property_value) > 255:
            return [], "Specification property or value is too long."

        specifications.append((property_name, property_value))

    return specifications, None


_MULTI_SPACE_PATTERN = re.compile(r"\s+")


def _normalise_name_for_comparison(name: str | None) -> str:
    """
    Case-insensitive, whitespace-collapsed comparison key for product
    names, brands and models (v1.0 Sprint 4) - shared logic mirrored by the
    Add/Edit Product form's client-side live duplicate check, so both agree
    on what counts as "the same". A missing value compares as "".
    """

    return _MULTI_SPACE_PATTERN.sub(" ", (name or "").strip()).lower()


def product_identity(product_name: str | None, brand: str | None, model: str | None) -> tuple[str, str, str]:
    """
    The comparison key that identifies one Catalog row: name + brand + model.

    Each Catalog row is one model with its own price and GST, and the same
    product name legitimately appears on several rows (one per model, and in
    one existing case per brand) - so a name alone is not a duplicate. Only
    the same name AND brand AND model is.
    """

    return (
        _normalise_name_for_comparison(product_name),
        _normalise_name_for_comparison(brand),
        _normalise_name_for_comparison(model),
    )


def get_all_product_names(exclude_id: int | None = None) -> list[dict[str, Any]]:
    """
    Return every catalog product's id/name/brand/model (v1.0 Sprint 4).
    Powers both the Add/Edit Product form's client-side live duplicate hint
    and the authoritative server-side checks below, from one shared query.
    """

    where_clause = "product_name IS NOT NULL AND TRIM(product_name) <> ''"
    params: list[Any] = []
    if exclude_id is not None:
        where_clause += " AND id <> %s"
        params.append(exclude_id)

    return fetch_all(f"SELECT id, product_name, brand, model FROM Catalog WHERE {where_clause};", tuple(params))


def find_duplicate_product(
    product_name: str, brand: str | None, model: str | None, exclude_id: int | None = None
) -> dict[str, Any] | None:
    """
    Return an existing catalog product with the same name, brand AND model
    (see product_identity()), or None. This is the authoritative duplicate
    check that blocks a save - the client-side live check is a hint only and
    can never be trusted on its own.

    Previously this compared the name alone, which also blocked editing any
    product whose name is shared with another model's row.
    """

    target = product_identity(product_name, brand, model)
    for candidate in get_all_product_names(exclude_id):
        if product_identity(candidate["product_name"], candidate["brand"], candidate["model"]) == target:
            return candidate
    return None


def find_same_name_product(product_name: str, exclude_id: int | None = None) -> dict[str, Any] | None:
    """
    Return another catalog product with the same name (but, once
    find_duplicate_product() has passed, a different brand or model), or
    None. Used only for a soft "check this really is a different model"
    note after saving - never to block it.
    """

    target = _normalise_name_for_comparison(product_name)
    for candidate in get_all_product_names(exclude_id):
        if _normalise_name_for_comparison(candidate["product_name"]) == target:
            return candidate
    return None


def create_product(
    product_data: dict[str, Any],
    image_files: list,
    specifications: list[tuple[str, str]],
) -> int:
    """
    Create a catalog product with its images and specifications as one atomic write.

    Standard write-operation pattern (see AI_CONTEXT.md):
    Begin Transaction -> Database Write -> Filesystem Write -> Database Metadata -> Commit.
    On failure: Rollback Database -> Delete Uploaded Files -> Return Error (re-raised).
    """

    product_id = None

    try:
        with transaction() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("""
                    INSERT INTO Catalog (
                        product_name, Department, category, brand, model, stock_quantity, offer_price, gst_percent
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
                """, (
                    product_data["product_name"],
                    product_data["department"],
                    product_data["category"],
                    product_data["brand"],
                    product_data["model"],
                    product_data["stock_quantity"],
                    product_data["price"],
                    product_data["gst_percent"],
                ))
                product_id = cursor.lastrowid

                image_paths = save_product_images(product_id, image_files)

                for image_path in image_paths:
                    cursor.execute("""
                        INSERT INTO ProductImages (ProductID, ImageURL) VALUES (%s, %s);
                    """, (product_id, image_path))

                for property_name, property_value in specifications:
                    cursor.execute("""
                        INSERT INTO ProductDetails (ProductID, Property, PropertyValue) VALUES (%s, %s, %s);
                    """, (product_id, property_name, property_value))
            finally:
                cursor.close()
    except Exception:
        if product_id is not None:
            delete_product_folder(product_id)
        raise

    return product_id


def update_product(
    product_id: int,
    product_data: dict[str, Any],
    specifications: list[tuple[str, str]],
    new_images: list,
    replacement_images: dict[int, Any],
) -> None:
    """
    Update a catalog product's fields, specifications, and images as one atomic write.

    Standard write-operation pattern (see AI_CONTEXT.md):
    Begin Transaction -> Database Update -> Filesystem Update -> Database Metadata -> Commit.
    On failure: Rollback Database -> Cleanup Files -> Return Error (re-raised).

    Replaced images are only deleted from disk after the transaction commits,
    so a mid-write failure never destroys a still-referenced file.
    """

    replaced_image_ids = list(replacement_images.keys())
    newly_saved_paths: list[str] = []
    old_paths_to_delete: list[str] = []

    try:
        with transaction() as conn:
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute("""
                    UPDATE Catalog
                    SET product_name = %s, Department = %s, category = %s,
                        brand = %s, model = %s, stock_quantity = %s, offer_price = %s, gst_percent = %s
                    WHERE id = %s;
                """, (
                    product_data["product_name"],
                    product_data["department"],
                    product_data["category"],
                    product_data["brand"],
                    product_data["model"],
                    product_data["stock_quantity"],
                    product_data["price"],
                    product_data["gst_percent"],
                    product_id,
                ))

                current_rows: dict[int, str] = {}
                if replaced_image_ids:
                    placeholders = ", ".join(["%s"] * len(replaced_image_ids))
                    cursor.execute(f"""
                        SELECT ImageID, ImageURL FROM ProductImages
                        WHERE ProductID = %s AND ImageID IN ({placeholders});
                    """, (product_id, *replaced_image_ids))
                    current_rows = {row["ImageID"]: row["ImageURL"] for row in cursor.fetchall()}

                files_to_save = list(new_images) + [replacement_images[image_id] for image_id in replaced_image_ids]
                saved_paths = save_product_images(product_id, files_to_save)
                newly_saved_paths = saved_paths

                added_paths = saved_paths[:len(new_images)]
                replacement_paths = saved_paths[len(new_images):]

                for image_path in added_paths:
                    cursor.execute("""
                        INSERT INTO ProductImages (ProductID, ImageURL) VALUES (%s, %s);
                    """, (product_id, image_path))

                for image_id, new_path in zip(replaced_image_ids, replacement_paths):
                    cursor.execute("""
                        UPDATE ProductImages SET ImageURL = %s WHERE ImageID = %s;
                    """, (new_path, image_id))
                    if image_id in current_rows:
                        old_paths_to_delete.append(current_rows[image_id])

                cursor.execute("DELETE FROM ProductDetails WHERE ProductID = %s;", (product_id,))
                for property_name, property_value in specifications:
                    cursor.execute("""
                        INSERT INTO ProductDetails (ProductID, Property, PropertyValue) VALUES (%s, %s, %s);
                    """, (product_id, property_name, property_value))
            finally:
                cursor.close()
    except Exception:
        for image_path in newly_saved_paths:
            delete_image_file(image_path)
        raise

    for image_path in old_paths_to_delete:
        delete_image_file(image_path)


def delete_product_image(product_id: int, image_id: int) -> tuple[bool, str | None]:
    """Delete one product image; refuses to delete a product's last remaining image."""

    image_count = fetch_one(
        "SELECT COUNT(*) AS total FROM ProductImages WHERE ProductID = %s;", (product_id,)
    )["total"]
    if image_count <= 1:
        return False, "A product must have at least one image. Add a replacement before deleting this one."

    image = fetch_one(
        "SELECT ImageURL FROM ProductImages WHERE ImageID = %s AND ProductID = %s;",
        (image_id, product_id),
    )
    if image is None:
        return False, "Image not found."

    execute("DELETE FROM ProductImages WHERE ImageID = %s;", (image_id,))
    delete_image_file(image["ImageURL"])
    return True, None


def deactivate_product(product_id: int, employee_id: int) -> None:
    """
    Soft-delete a product: set IsActive = 0, DeletedAt = NOW(), DeletedBy =
    employee_id. v1.0 Sprint 7 (Product Lifecycle Management) - permanently
    replaces the old hard delete_product() (see AI_CONTEXT.md "Product
    Deletion" / "Soft Delete Product" in Planned Roadmap for the full
    history). Products, their images, specifications, StockHistory rows,
    and Enquiries references are never removed - a deactivated product
    still exists everywhere except customer-facing listings and inventory
    transactions (see get_product()/get_related_products()'s
    include_inactive parameter and apply_stock_transaction()'s IsActive
    check).

    A single-table UPDATE needs no transaction() wrapper (see Write
    Operation Pattern in AI_CONTEXT.md - that convention is for writes
    spanning multiple tables or combining a database write with a
    filesystem write; this is neither). No filesystem change happens here
    at all, unlike the old hard delete which removed the product's upload
    folder.
    """

    execute(
        "UPDATE Catalog SET IsActive = 0, DeletedAt = NOW(), DeletedBy = %s WHERE id = %s;",
        (employee_id, product_id),
    )


def restore_product(product_id: int) -> None:
    """
    Reactivate a previously deactivated product: IsActive = 1, DeletedAt
    and DeletedBy cleared. v1.0 Sprint 7 - the inverse of
    deactivate_product() above. DeletedAt/DeletedBy are cleared (not kept
    as "last deactivation" history) since Catalog only ever tracks current
    state; if deactivation history is needed later, that's a StockHistory-
    style audit table, not more columns on Catalog.
    """

    execute(
        "UPDATE Catalog SET IsActive = 1, DeletedAt = NULL, DeletedBy = NULL WHERE id = %s;",
        (product_id,),
    )


# =========================================================
# Inventory Transactions (v1.0 Sprint 5.1: Stock In / Stock Out / Adjustment)
#
# One reusable transaction, not three separate features - "transaction_type"
# is one of the keys in _TRANSACTION_TYPE_LABELS below, and every write goes
# through apply_stock_transaction() so Catalog.stock_quantity and
# StockHistory can never drift out of sync (see Write Operation Pattern).
# =========================================================

_TRANSACTION_TYPE_LABELS = {
    "stock_in": "Stock In",
    "stock_out": "Stock Out",
    "adjustment": "Adjustment",
}

# The actual StockHistory.TransactionType values written to the database.
# ALL_CAPS to match this column's own DEFAULT 'ADJUSTMENT' (see
# 009_alter_stockhistory_add_transaction_columns.sql / AI_CONTEXT.md for the
# schema-drift note explaining why - the live column defaults were hardened
# to NOT NULL with specific defaults after the migration file was written).
_TRANSACTION_TYPE_DB_VALUES = {
    "stock_in": "STOCK_IN",
    "stock_out": "STOCK_OUT",
    "adjustment": "ADJUSTMENT",
}

# Every Sprint 5.1 transaction is directly employee-initiated - there is no
# Purchase Order/Goods Receipt/Sales Invoice to point back to yet (see
# AI_CONTEXT.md Out of Scope), so ReferenceType is always this sentinel
# (matching StockHistory.ReferenceType's own DEFAULT) and ReferenceID stays
# NULL.
_MANUAL_REFERENCE_TYPE = "MANUAL"


def get_active_product_names() -> list[dict[str, Any]]:
    """
    Return every distinct, active catalog product name, for the Invoice
    Generator's product picker (services/invoice_service.py,
    routes/receipts.py). IsActive = 1 only - unlike
    get_all_product_names() above (which powers duplicate-name checks and
    intentionally sees every product, active or not), a deactivated
    product must not be billable on a new invoice.
    """

    rows = fetch_all("""
        SELECT DISTINCT product_name
        FROM Catalog
        WHERE product_name IS NOT NULL AND TRIM(product_name) <> '' AND IsActive = 1
        ORDER BY product_name;
    """)
    for row in rows:
        row["product_name"] = _normalise_catalog_text(row["product_name"])
    return rows


def get_product_variants(product_name: str) -> list[dict[str, Any]]:
    """
    Return the active, billable Catalog rows (id/model/brand/offer_price/
    gst_percent/HSN placeholder) for one product name - populates the
    Invoice Generator's model dropdown once a product is chosen
    (routes/receipts.py). IsActive = 1 only, matching
    get_active_product_names() above: a deactivated variant must not be
    selectable on a new invoice even if an older invoice already
    references it (that invoice's own InvoiceItems row is a snapshot and
    is never re-read from here).
    """

    rows = fetch_all("""
        SELECT id, model, NULLIF(TRIM(brand), '') AS brand, offer_price, gst_percent
        FROM Catalog
        WHERE product_name = %s AND IsActive = 1;
    """, (product_name,))

    for row in rows:
        # None (not 0.0) for a variant with no catalog price, so the invoice
        # form leaves its Price box empty for the employee to fill in rather
        # than silently pre-filling ₹0.
        row["offer_price"] = float(row["offer_price"]) if row["offer_price"] is not None else None
        row["gst_percent"] = float(row["gst_percent"]) if row["gst_percent"] is not None else 0.0
    return rows


def get_catalog_product_for_invoice(product_id: int) -> dict[str, Any] | None:
    """
    Return one active Catalog product's billing fields (product_name,
    model, brand, offer_price, gst_percent) for
    services/invoice_service.py to snapshot onto an InvoiceItems row.

    Returns None for a missing OR deactivated product - invoice_service.py
    treats that as "this line item can no longer be billed" and refuses to
    generate the invoice (see AI_CONTEXT.md "Invoice Generator Module
    (Merge)"), the same rule apply_stock_transaction() above already
    enforces for inventory transactions.
    """

    return fetch_one("""
        SELECT id, product_name, model, NULLIF(TRIM(brand), '') AS brand, offer_price, gst_percent
        FROM Catalog
        WHERE id = %s AND IsActive = 1;
    """, (product_id,))


def get_products_for_transaction() -> list[dict[str, Any]]:
    """
    Return every catalog product's id/name/department/category/stock, for
    the Inventory Transaction form's searchable product selector and its
    client-side current-stock preview (v1.0 Sprint 5.1). Unpaginated and
    deliberately minimal - reuses the same "valid product" WHERE clause as
    every other product-listing query.

    v1.0 Sprint 7: still includes inactive (deactivated) products rather
    than hiding them from the selector - an employee searching for a
    deactivated product should be told it's deactivated (see
    inventory_transaction.html's client-side block, mirrored server-side
    by apply_stock_transaction() below), not have it silently disappear as
    if it never existed. `is_active` is embedded per product so the page's
    script can block the transaction before it's even submitted.
    """

    products = fetch_all("""
        SELECT id, product_name, Department, category, stock_quantity, IsActive
        FROM Catalog
        WHERE product_name IS NOT NULL AND TRIM(product_name) <> ''
        ORDER BY product_name;
    """)

    for product in products:
        product["product_name"] = _normalise_catalog_text(product["product_name"])
        product["stock_quantity"] = product["stock_quantity"] or 0
        product["is_active"] = bool(product.pop("IsActive"))
    return products


def validate_stock_transaction_form(form_data: dict[str, str]) -> tuple[dict[str, Any], dict[str, str]]:
    """
    Validate and normalize the Inventory Transaction form (v1.0 Sprint 5.1).

    quantity_input means different things depending on transaction_type: the
    amount to add/remove for Stock In/Stock Out, or the new absolute stock
    level for Adjustment - apply_stock_transaction() below is what turns it
    into an actual OldStock/NewStock/QuantityChanged triple. This function
    only checks shape (present, numeric, in-range) - it does not touch the
    database, matching validate_product_form()'s existing split between pure
    field validation and the separate DB-backed checks (find_duplicate_product,
    find_same_name_product) called from the route.
    """

    cleaned_data: dict[str, Any] = {
        "product_id": form_data.get("product_id", "").strip(),
        "transaction_type": form_data.get("transaction_type", "").strip(),
        "quantity_input": form_data.get("quantity_input", "").strip(),
        "reason": form_data.get("reason", "").strip(),
    }
    errors: dict[str, str] = {}

    if cleaned_data["transaction_type"] not in _TRANSACTION_TYPE_LABELS:
        errors["transaction_type"] = "Please choose a transaction type."

    if not cleaned_data["product_id"].isdigit():
        errors["product_id"] = "Please select a product."
    else:
        cleaned_data["product_id"] = int(cleaned_data["product_id"])

    if not cleaned_data["quantity_input"].isdigit():
        errors["quantity_input"] = "Please enter a quantity."
    else:
        cleaned_data["quantity_input"] = int(cleaned_data["quantity_input"])
        if cleaned_data["transaction_type"] == "adjustment":
            if cleaned_data["quantity_input"] < 0:
                errors["quantity_input"] = "New stock quantity cannot be negative."
        elif cleaned_data["quantity_input"] <= 0:
            errors["quantity_input"] = "Quantity must be greater than 0."

    if not cleaned_data["reason"]:
        errors["reason"] = "Please enter a reason."
    elif len(cleaned_data["reason"]) > 255:
        errors["reason"] = "Reason must be 255 characters or fewer."

    return cleaned_data, errors


def apply_stock_transaction(
    product_id: int, transaction_type: str, quantity_input: int, reason: str, employee_id: int
) -> tuple[int, int]:
    """
    Atomically update Catalog.stock_quantity and insert exactly one
    StockHistory row - the two writes always happen together or not at all
    (see Write Operation Pattern in AI_CONTEXT.md). Returns (old_stock,
    new_stock) on success.

    Raises ValueError with a user-facing message, and writes nothing at all,
    if the product doesn't exist, is deactivated (v1.0 Sprint 7 - see
    AI_CONTEXT.md "Inventory Blocks Transactions on Inactive Products"), or
    a Stock Out would produce negative stock. The current stock is re-read
    here with FOR UPDATE (not trusted from an earlier page load) so two
    concurrent Stock Out requests for the same product can never both
    succeed and push stock negative.
    """

    if transaction_type not in _TRANSACTION_TYPE_LABELS:
        raise ValueError("Unknown transaction type.")

    with transaction() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT stock_quantity, IsActive FROM Catalog WHERE id = %s FOR UPDATE;", (product_id,)
            )
            row = cursor.fetchone()
            if row is None:
                raise ValueError("This product could not be found.")
            if not row["IsActive"]:
                raise ValueError(
                    "This product has been deactivated. Restore it before performing inventory transactions."
                )
            old_stock = row["stock_quantity"] or 0

            if transaction_type == "stock_in":
                new_stock = old_stock + quantity_input
            elif transaction_type == "stock_out":
                new_stock = old_stock - quantity_input
                if new_stock < 0:
                    raise ValueError(
                        f"Cannot stock out {quantity_input} units - only {old_stock} currently in stock."
                    )
            else:  # adjustment
                new_stock = quantity_input

            quantity_changed = new_stock - old_stock

            cursor.execute("UPDATE Catalog SET stock_quantity = %s WHERE id = %s;", (new_stock, product_id))
            cursor.execute("""
                INSERT INTO StockHistory
                    (ProductID, EmployeeID, TransactionType, OldStock, NewStock,
                     QuantityChanged, Reason, ReferenceType)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
            """, (
                product_id,
                employee_id,
                _TRANSACTION_TYPE_DB_VALUES[transaction_type],
                old_stock,
                new_stock,
                quantity_changed,
                reason,
                _MANUAL_REFERENCE_TYPE,
            ))
        finally:
            cursor.close()

    return old_stock, new_stock
