"""
=========================================================
Project : Sridevi Enterprises
File    : employee.py
Purpose : Employee routes.

Author  : Srikar
=========================================================
"""

import logging
from datetime import datetime
from math import ceil

from flask import Blueprint, abort, flash, render_template, request, session, redirect, url_for
from config import Config
from services import email_service, gem_stock_service, password_service
from services.auth_service import authenticate_employee, get_employee_id_for_user, login_throttle_subject
from services.csrf_service import csrf_protect, validate_csrf
from services.department_service import (
    get_department_for_edit,
    get_departments_for_management,
    upsert_department_image,
)
from services.enquiry_service import get_customer_count, get_customers, get_enquiries, get_enquiry_count
from services.image_service import validate_image_file, validate_image_files
from services.maintenance_service import get_maintenance_config, set_maintenance_enabled
from services.product_service import (
    apply_stock_transaction,
    create_product,
    deactivate_product as deactivate_product_service,
    delete_product_image,
    find_duplicate_product,
    find_same_name_product,
    get_all_product_names,
    get_inventory_by_category,
    get_inventory_by_department,
    get_inventory_summary,
    get_low_stock_threshold,
    get_product,
    get_product_count,
    get_product_filters,
    get_product_for_edit,
    get_product_images_with_ids,
    get_products,
    get_products_by_stock_status,
    get_products_for_transaction,
    get_related_products,
    get_stock_status_count,
    restore_product as restore_product_service,
    product_identity,
    update_product,
    validate_product_form,
    validate_specifications,
    validate_stock_transaction_form,
)

logger = logging.getLogger(__name__)

EMPLOYEE_PORTAL_ROLES = ("Employee", "Admin")
SPEC_ROW_COUNT = 6
RECENT_ENQUIRIES_LIMIT = 5

_STATUS_BADGE_CLASSES = {
    "pending": "status-pending",
    "in progress": "status-in-progress",
    "in-progress": "status-in-progress",
    "resolved": "status-resolved",
    "closed": "status-closed",
}


def _duplicate_product_message(form_data: dict, duplicate: dict) -> str:
    """Error shown when another Catalog row already has this exact name + brand + model."""

    return (
        f'Product #{duplicate["id"]} already has this name, brand ({form_data["brand"] or "none"}) '
        f'and model ({form_data["model"] or "none"}). Use a different model, or edit #{duplicate["id"]} instead.'
    )


def _pad_spec_rows(pairs) -> list[dict[str, str]]:
    """Build the fixed-size specification row list product_form.html renders."""

    rows = [{"property": property_name, "value": property_value} for property_name, property_value in pairs]
    while len(rows) < SPEC_ROW_COUNT:
        rows.append({"property": "", "value": ""})
    return rows


def _paginate(page: int, total_items: int, per_page: int) -> tuple[int, int, int, int]:
    """Clamp the requested page and compute the pagination window shared by every list route."""

    total_pages = ceil(total_items / per_page) if total_items > 0 else 1

    if page < 1 or page > total_pages:
        page = 1

    start_page = max(1, page - 2)
    end_page = min(total_pages, page + 2)

    return page, total_pages, start_page, end_page

employee_bp = Blueprint("employee", __name__)


@employee_bp.app_template_filter("status_class")
def status_class_filter(status: str | None) -> str:
    """
    Map an Enquiries.Status value to its .status-badge CSS modifier class.

    Single source of truth for this mapping, reused by the Enquiries table,
    the Enquiries detail modal, and the Dashboard's Recent Enquiries list -
    previously duplicated inline in enquiries.html.
    """

    return _STATUS_BADGE_CLASSES.get((status or "").strip().lower(), "status-other")


@employee_bp.route("/employee/login", methods=["GET", "POST"])
@csrf_protect
def login():
    """
    Handle employee login page and authentication.

    Password Management cycle: CSRF-protected, rate limited per username and
    per client IP (failed attempts only, stored in AuthThrottle), clears any
    previous session before logging in, and records Users.SessionEpoch so a
    later password change/reset invalidates this session (app.py).
    """

    error = None

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        client_ip = request.remote_addr or ""

        throttle_subject = login_throttle_subject(username) if username else ""

        if not username or not password:
            error = "Username (or email) and password are required."
        elif password_service.is_rate_limited("login_user", throttle_subject) or password_service.is_rate_limited(
            "login_ip", client_ip
        ):
            logger.warning("Login rate limit reached - ip=%s", client_ip)
            error = "Too many failed login attempts. Please wait 15 minutes and try again."
        else:
            user = authenticate_employee(username, password)

            if user:
                password_service.clear_attempts("login_user", throttle_subject)
                session.clear()
                session["UserID"] = user["UserID"]
                session["Username"] = user["Username"]
                session["Role"] = user["Role"]
                session["Designation"] = user["Designation"]
                session["SessionEpoch"] = int(user["SessionEpoch"])

                return redirect(url_for("employee.dashboard"))
            else:
                password_service.record_attempt("login_user", throttle_subject)
                password_service.record_attempt("login_ip", client_ip)
                error = "Invalid username/email or password."

    return render_template("employee/login.html", error=error)


def _reset_path_for_token(raw_token: str) -> str:
    """Site-relative reset link path for an emailed token."""

    return url_for("employee.reset_password_link", token=raw_token)


@employee_bp.route("/employee/account/password", methods=["GET", "POST"])
@csrf_protect
def change_password():
    """
    Change Password for a logged-in Employee or Admin. On success every
    session for the account (including this one) is invalidated and the
    user must log in again with the new password.
    """

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    errors: list[str] = []

    if request.method == "POST":
        errors = password_service.change_password(
            session["UserID"],
            request.form.get("current_password", ""),
            request.form.get("new_password", ""),
            request.form.get("confirm_password", ""),
        )
        if not errors:
            session.clear()
            flash("Your password was changed. Please log in with your new password.", "success")
            return redirect(url_for("employee.login"))

    return render_template(
        "employee/change_password.html",
        username=session.get("Username"),
        role=session.get("Role"),
        current_page="account",
        errors=errors,
        min_length=password_service.PASSWORD_MIN_LENGTH,
    )


@employee_bp.route("/employee/forgot-password", methods=["GET", "POST"])
@csrf_protect
def forgot_password():
    """
    Public "Forgot password" page for Employees and Admins. Always answers
    with the same message whether or not the email is registered.
    """

    email_available = email_service.is_email_configured()
    submitted = False
    error = None

    if request.method == "POST" and email_available:
        email = password_service.normalise_email(request.form.get("email", ""))
        client_ip = request.remote_addr or ""

        if not password_service.is_valid_email(email):
            error = "Enter a valid email address."
        elif password_service.is_rate_limited("reset_request_ip", client_ip) or password_service.is_rate_limited(
            "reset_request_email", email
        ):
            error = "Too many reset requests. Please wait an hour and try again."
        else:
            password_service.record_attempt("reset_request_ip", client_ip)
            password_service.record_attempt("reset_request_email", email)
            try:
                password_service.request_self_service_reset(email, _reset_path_for_token)
            except Exception as failure:
                # Logged by type only; the user still gets the generic answer so
                # a failure for a real account cannot reveal that it exists.
                logger.error("Forgot-password request FAILED - %s", type(failure).__name__)
            submitted = True

    return render_template(
        "employee/forgot_password.html",
        email_available=email_available,
        submitted=submitted,
        error=error,
        token_minutes=Config.PASSWORD_RESET_TOKEN_MINUTES,
    )


@employee_bp.route("/employee/reset-password/<token>", methods=["GET"])
def reset_password_link(token):
    """
    Landing URL from the reset email. Moves the token into the session and
    redirects to a token-free URL, so the token does not linger in browser
    history or leak through the Referer header.
    """

    session["password_reset_token"] = token
    return redirect(url_for("employee.reset_password"))


@employee_bp.route("/employee/reset-password", methods=["GET", "POST"])
@csrf_protect
def reset_password():
    """Choose a new password using a valid, unused, unexpired reset token."""

    raw_token = session.get("password_reset_token", "")
    token = password_service.get_valid_reset_token(raw_token)

    if token is None:
        session.pop("password_reset_token", None)
        return render_template("employee/reset_password.html", invalid=True, errors=[])

    errors: list[str] = []

    if request.method == "POST":
        client_ip = request.remote_addr or ""
        if password_service.is_rate_limited("reset_submit_ip", client_ip):
            errors = ["Too many attempts. Please wait 15 minutes and try again."]
        else:
            password_service.record_attempt("reset_submit_ip", client_ip)
            new_password = request.form.get("new_password", "")
            errors = password_service.validate_new_password(
                new_password, request.form.get("confirm_password", ""), token["Username"]
            )
            if not errors:
                redeemed = password_service.redeem_reset_token(raw_token, new_password)
                session.clear()
                if redeemed is None:
                    return render_template("employee/reset_password.html", invalid=True, errors=[])
                flash("Your password has been reset. Please log in with your new password.", "success")
                return redirect(url_for("employee.login"))

    return render_template(
        "employee/reset_password.html",
        invalid=False,
        errors=errors,
        username=token["Username"],
        min_length=password_service.PASSWORD_MIN_LENGTH,
    )


@employee_bp.route("/employee/dashboard", methods=["GET"])
def dashboard():
    """
    Display the dashboard. Both roles get quick actions and stock health;
    Recent Enquiries, System Status and the Maintenance control are Admin
    only, so their data is neither loaded nor sent for Employees.
    """

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    username = session.get("Username")
    role = session.get("Role")
    is_admin = role == "Admin"

    now = datetime.now()
    if now.hour < 12:
        greeting = "Good morning"
    elif now.hour < 17:
        greeting = "Good afternoon"
    else:
        greeting = "Good evening"

    # Reuses the same get_enquiries() the Enquiries page and its search use -
    # no new query, just the existing newest-first list capped to 5 rows.
    recent_enquiries = get_enquiries({}, 1, RECENT_ENQUIRIES_LIMIT) if is_admin else []

    # Sprint 10 (Administration Tools): one read gets enabled state plus the
    # last_changed/changed_by metadata set_maintenance_enabled() records -
    # see AI_CONTEXT.md "Website Status Card". last_changed is stored as an
    # ISO string; formatted here (not in the template) to keep the template
    # free of parsing logic, matching this codebase's convention of routes
    # preparing plain display-ready values.
    maintenance_config = get_maintenance_config()
    maintenance_last_changed = maintenance_config["last_changed"]
    if maintenance_last_changed:
        try:
            maintenance_last_changed = datetime.fromisoformat(maintenance_last_changed).strftime(
                "%d %b %Y, %I:%M %p"
            )
        except ValueError:
            logger.warning(
                "Unparseable last_changed in config/maintenance.json: %r - "
                "the dashboard will omit the 'Since ...' line.",
                maintenance_config["last_changed"],
            )
            maintenance_last_changed = None

    return render_template(
        "employee/dashboard.html",
        username=username,
        role=role,
        current_page="dashboard",
        greeting=greeting,
        current_date=now.strftime("%A, %B %d, %Y"),
        inventory_summary=get_inventory_summary(),
        recent_enquiries=recent_enquiries,
        app_version=Config.APP_VERSION,
        # Sprint 8 Review: lets an employee see at a glance, from the page
        # they're already most likely to have open during a deploy, that
        # customers are currently getting HTTP 503 - see the Maintenance
        # Mode Enabled card in dashboard.html.
        maintenance_mode_enabled=maintenance_config["enabled"],
        maintenance_last_changed=maintenance_last_changed,
        maintenance_changed_by=maintenance_config["changed_by"],
    )


@employee_bp.route("/employee/maintenance", methods=["POST"])
def update_maintenance():
    """
    Enable or disable Maintenance Mode from the Employee Dashboard. Admin
    only - Employees may view maintenance status but never change it (see
    AI_CONTEXT.md "Administrator Permissions").

    One endpoint accepts the desired state via a `state` form field
    ("enable"/"disable") rather than two separate enable/disable routes,
    per the approved Sprint 10 architecture. Takes effect immediately -
    services/maintenance_service.py reads config/maintenance.json fresh on
    every request, so no Passenger restart or page-reload trick is needed.
    """

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") != "Admin":
        abort(403)

    # Checked after the role, so a non-Admin always gets 403.
    if not validate_csrf():
        flash("Your form expired or could not be verified. Please try again.", "warning")
        return redirect(url_for("employee.dashboard"))

    desired_state = request.form.get("state")
    if desired_state not in ("enable", "disable"):
        abort(400)

    set_maintenance_enabled(desired_state == "enable", session.get("Username"))

    flash(
        f"Maintenance Mode {'enabled' if desired_state == 'enable' else 'disabled'}.",
        "success",
    )
    return redirect(url_for("employee.dashboard"))


@employee_bp.route("/employee/products", methods=["GET"])
def products():
    """Display read-only products list for employees."""

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    username = session.get("Username")
    role = session.get("Role")

    page = request.args.get("page", 1, type=int)
    search = request.args.get("search", "").strip()
    department = request.args.get("department", "").strip()
    category = request.args.get("category", "").strip()
    brand = request.args.get("brand", "").strip()
    # v1.0 Sprint 7 (Product Lifecycle Management): defaults to "all" so a
    # bare /employee/products request keeps showing every product, active
    # and inactive, exactly as before this sprint - the tabs only narrow
    # the view when an employee explicitly picks one.
    status = request.args.get("status", "all").strip().lower()
    if status not in ("all", "active", "inactive"):
        status = "all"

    filters = {
        "search": search,
        "department": department if department else None,
        "category": category if category else None,
        "brand": brand if brand else None,
        "status": status,
    }

    per_page = 20
    total_products = get_product_count(filters)
    page, total_pages, start_page, end_page = _paginate(page, total_products, per_page)

    product_list = get_products(filters, page, per_page)

    return render_template(
        "employee/products.html",
        username=username,
        role=role,
        current_page="products",
        products=product_list,
        page=page,
        total_pages=total_pages,
        total_products=total_products,
        search=search,
        department=department,
        category=category,
        brand=brand,
        status=status,
        start_page=start_page,
        end_page=end_page,
    )


@employee_bp.route("/employee/products/add", methods=["GET", "POST"])
def add_product():
    """Display and handle the Add Product form for Employee and Admin roles."""

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    form_data: dict = {}
    errors: dict = {}
    spec_rows = _pad_spec_rows([])

    if request.method == "POST":
        form_data, errors = validate_product_form(request.form)

        spec_properties = request.form.getlist("spec_property")
        spec_values = request.form.getlist("spec_value")
        spec_rows = _pad_spec_rows(zip(spec_properties, spec_values))

        specifications, spec_error = validate_specifications(spec_properties, spec_values)
        if spec_error:
            errors["specifications"] = spec_error

        images = request.files.getlist("images")
        image_error = validate_image_files(images)
        if image_error:
            errors["images"] = image_error

        if not errors:
            duplicate = find_duplicate_product(form_data["product_name"], form_data["brand"], form_data["model"])
            if duplicate:
                errors["product_name"] = _duplicate_product_message(form_data, duplicate)

        if not errors:
            # Same name but a different brand/model is a legitimate new model
            # row - allowed, with a note so a typo'd model can be spotted.
            same_name = find_same_name_product(form_data["product_name"])

            try:
                product_id = create_product(form_data, images, specifications)
            except Exception:
                logger.exception(
                    "Create product FAILED - user=%s name=%r images=%d specs=%d",
                    session.get("Username"),
                    form_data.get("product_name"),
                    len(images),
                    len(specifications),
                )
                errors["form"] = "Could not save this product. Please try again."
            else:
                if same_name:
                    flash(
                        f"Note: product #{same_name['id']} has the same name "
                        f"(brand: {same_name['brand'] or 'none'}, model: {same_name['model'] or 'none'}). "
                        "Check this is a different model.",
                        "warning",
                    )
                flash("Product created successfully.", "success")
                return redirect(url_for("employee.product_details", product_id=product_id))

    return render_template(
        "employee/product_form.html",
        username=session.get("Username"),
        role=session.get("Role"),
        current_page="products",
        form_data=form_data,
        errors=errors,
        spec_rows=spec_rows,
        filter_options=get_product_filters(),
        existing_product_names=get_all_product_names(),
    )


@employee_bp.route("/employee/products/<int:product_id>/edit", methods=["GET", "POST"])
def edit_product(product_id):
    """Display and handle the Edit Product form for Employee and Admin roles."""

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    product = get_product_for_edit(product_id)
    if product is None:
        abort(404)

    existing_images = get_product_images_with_ids(product_id)

    form_data = {
        "product_name": product["product_name"],
        "department": product["department"],
        "category": product["category"],
        "brand": product["brand"] or "",
        "model": product["model"] or "",
        "stock_quantity": product["stock_quantity"],
        "price": product["price"],
        "gst_percent": product["gst_percent"],
    }
    errors: dict = {}
    spec_rows = _pad_spec_rows(
        (specification["property"], specification["value"]) for specification in product["specifications"]
    )

    if request.method == "POST":
        form_data, errors = validate_product_form(request.form)

        spec_properties = request.form.getlist("spec_property")
        spec_values = request.form.getlist("spec_value")
        spec_rows = _pad_spec_rows(zip(spec_properties, spec_values))

        specifications, spec_error = validate_specifications(spec_properties, spec_values)
        if spec_error:
            errors["specifications"] = spec_error

        new_images = [file for file in request.files.getlist("images") if file and file.filename]
        image_error = validate_image_files(new_images, existing_count=len(existing_images))
        if image_error:
            errors["images"] = image_error

        replacement_images = {}
        for image in existing_images:
            file = request.files.get(f"replace_image_{image['id']}")
            if file and file.filename:
                replace_error = validate_image_file(file)
                if replace_error:
                    errors["images"] = replace_error
                else:
                    replacement_images[image["id"]] = file

        # Saving a product without changing its name/brand/model can never
        # create a new duplicate, so it is not checked - this also keeps the
        # few rows that were already exact duplicates before this check
        # existed editable. Only an identity change is checked.
        identity_changed = product_identity(
            form_data["product_name"], form_data["brand"], form_data["model"]
        ) != product_identity(product["product_name"], product["brand"], product["model"])

        if not errors and identity_changed:
            duplicate = find_duplicate_product(
                form_data["product_name"], form_data["brand"], form_data["model"], exclude_id=product_id
            )
            if duplicate:
                errors["product_name"] = _duplicate_product_message(form_data, duplicate)

        if not errors:
            try:
                update_product(product_id, form_data, specifications, new_images, replacement_images)
            except Exception:
                logger.exception(
                    "Update product FAILED - user=%s product_id=%s new_images=%d replaced=%d",
                    session.get("Username"),
                    product_id,
                    len(new_images),
                    len(replacement_images),
                )
                errors["form"] = "Could not save these changes. Please try again."
            else:
                flash("Product updated successfully.", "success")
                return redirect(url_for("employee.product_details", product_id=product_id))

    return render_template(
        "employee/product_form.html",
        username=session.get("Username"),
        role=session.get("Role"),
        current_page="products",
        product=product,
        form_data=form_data,
        errors=errors,
        spec_rows=spec_rows,
        existing_images=existing_images,
        filter_options=get_product_filters(),
        existing_product_names=get_all_product_names(exclude_id=product_id),
    )


@employee_bp.route("/employee/products/<int:product_id>/images/<int:image_id>/delete", methods=["POST"])
def delete_image(product_id, image_id):
    """Delete one product image. Admin only."""

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") != "Admin":
        abort(403)

    deleted, error = delete_product_image(product_id, image_id)
    if deleted:
        logger.info(
            "Product image deleted - user=%s product_id=%s image_id=%s",
            session.get("Username"),
            product_id,
            image_id,
        )
    else:
        logger.warning(
            "Product image delete refused - user=%s product_id=%s image_id=%s reason=%s",
            session.get("Username"),
            product_id,
            image_id,
            error,
        )
    flash(error if error else "Image deleted.", "danger" if error else "success")

    return redirect(url_for("employee.product_details", product_id=product_id))


@employee_bp.route("/employee/products/<int:product_id>/delete", methods=["POST"])
def deactivate_product(product_id):
    """
    Deactivate (soft-delete) a product. Admin only.

    v1.0 Sprint 7 (Product Lifecycle Management): permanently replaces the
    old hard-delete route. The URL path is unchanged from the previous
    Delete Product route (see AI_CONTEXT.md) - only the underlying action
    and the view function's name changed, so no existing link/bookmark
    breaks. See services/product_service.py:deactivate_product() for what
    this does and doesn't touch.
    """

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") != "Admin":
        abort(403)

    product = get_product(product_id, include_inactive=True)
    if product is None:
        abort(404)

    employee_id = get_employee_id_for_user(session["UserID"])
    if employee_id is None:
        flash(
            "Your account is not linked to an employee record, so this action cannot be recorded. "
            "Contact your administrator.",
            "danger",
        )
        return redirect(url_for("employee.product_details", product_id=product_id))

    try:
        deactivate_product_service(product_id, employee_id)
    except Exception:
        logger.exception(
            "Deactivate product FAILED - user=%s product_id=%s employee_id=%s",
            session.get("Username"),
            product_id,
            employee_id,
        )
        flash("Could not deactivate this product. Please try again.", "danger")
        return redirect(url_for("employee.product_details", product_id=product_id))

    # Lifecycle changes are logged at INFO even on success: this hides a
    # product from the customer site, and "when did this stop being visible,
    # and who did it" is a question the Catalog audit columns alone answer
    # only for the most recent change.
    logger.info(
        "Product deactivated - user=%s product_id=%s employee_id=%s",
        session.get("Username"),
        product_id,
        employee_id,
    )
    flash(f'Product "{product["product_name"]}" was deactivated.', "success")
    return redirect(url_for("employee.products"))


@employee_bp.route("/employee/products/<int:product_id>/restore", methods=["POST"])
def restore_product(product_id):
    """Restore (reactivate) a previously deactivated product. Admin only."""

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") != "Admin":
        abort(403)

    product = get_product(product_id, include_inactive=True)
    if product is None:
        abort(404)

    try:
        restore_product_service(product_id)
    except Exception:
        logger.exception(
            "Restore product FAILED - user=%s product_id=%s",
            session.get("Username"),
            product_id,
        )
        flash("Could not restore this product. Please try again.", "danger")
        return redirect(url_for("employee.product_details", product_id=product_id))

    logger.info(
        "Product restored - user=%s product_id=%s", session.get("Username"), product_id
    )
    flash(f'Product "{product["product_name"]}" was restored.', "success")
    return redirect(url_for("employee.product_details", product_id=product_id))


@employee_bp.route("/employee/products/<int:product_id>", methods=["GET"])
def product_details(product_id):
    """Display one product's read-only details for Employee and Admin roles."""

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    # include_inactive=True: employees must still be able to view (and
    # restore) a deactivated product's details - only customer routes 404
    # on an inactive product (see AI_CONTEXT.md "Customer Site (IsActive
    # Filtering)").
    product = get_product(product_id, include_inactive=True)
    if product is None:
        abort(404)

    return render_template(
        "employee/product_details.html",
        username=session.get("Username"),
        role=session.get("Role"),
        current_page="products",
        product=product,
        related_products=get_related_products(product, include_inactive=True),
        images_with_ids=get_product_images_with_ids(product_id),
    )


@employee_bp.route("/employee/inventory", methods=["GET"])
def inventory():
    """Display the read-only Inventory Summary page for employees."""

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    username = session.get("Username")
    role = session.get("Role")

    per_page = 10
    low_stock_page = request.args.get("low_stock_page", 1, type=int)
    out_of_stock_page = request.args.get("out_of_stock_page", 1, type=int)

    total_low_stock = get_stock_status_count("low_stock")
    low_stock_page, low_stock_total_pages, low_stock_start_page, low_stock_end_page = _paginate(
        low_stock_page, total_low_stock, per_page
    )
    low_stock_products = get_products_by_stock_status("low_stock", low_stock_page, per_page)

    total_out_of_stock = get_stock_status_count("out_of_stock")
    out_of_stock_page, out_of_stock_total_pages, out_of_stock_start_page, out_of_stock_end_page = _paginate(
        out_of_stock_page, total_out_of_stock, per_page
    )
    out_of_stock_products = get_products_by_stock_status("out_of_stock", out_of_stock_page, per_page)

    return render_template(
        "employee/inventory.html",
        username=username,
        role=role,
        current_page="inventory",
        summary=get_inventory_summary(),
        department_summary=get_inventory_by_department(),
        category_summary=get_inventory_by_category(),
        low_stock_threshold=get_low_stock_threshold(),
        low_stock_products=low_stock_products,
        low_stock_page=low_stock_page,
        low_stock_total_pages=low_stock_total_pages,
        low_stock_start_page=low_stock_start_page,
        low_stock_end_page=low_stock_end_page,
        total_low_stock=total_low_stock,
        out_of_stock_products=out_of_stock_products,
        out_of_stock_page=out_of_stock_page,
        out_of_stock_total_pages=out_of_stock_total_pages,
        out_of_stock_start_page=out_of_stock_start_page,
        out_of_stock_end_page=out_of_stock_end_page,
        total_out_of_stock=total_out_of_stock,
    )


@employee_bp.route("/employee/inventory/transaction", methods=["GET", "POST"])
def inventory_transaction():
    """
    Display and handle the unified Stock In / Stock Out / Adjustment form
    for Employee and Admin roles (v1.0 Sprint 5.1).

    One route/template for all three transaction types - see
    apply_stock_transaction() in product_service.py for why.
    """

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    default_type = request.args.get("type", "stock_in")
    form_data: dict = {"transaction_type": default_type}
    errors: dict = {}

    if request.method == "POST":
        form_data, errors = validate_stock_transaction_form(request.form)

        if not errors:
            employee_id = get_employee_id_for_user(session["UserID"])
            if employee_id is None:
                errors["form"] = (
                    "Your account is not linked to an employee record, so this transaction "
                    "cannot be recorded. Contact your administrator."
                )

        if not errors:
            try:
                apply_stock_transaction(
                    form_data["product_id"],
                    form_data["transaction_type"],
                    form_data["quantity_input"],
                    form_data["reason"],
                    employee_id,
                )
            except ValueError as error:
                # Deliberate flow control, not a fault: apply_stock_transaction()
                # raises ValueError with a user-facing message for expected
                # business-rule refusals (stock would go negative, product is
                # deactivated). Logged at INFO with no traceback - a refused
                # transaction is normal, but nothing else records that it was
                # ever attempted, since StockHistory only gets successes.
                logger.info(
                    "Stock transaction REFUSED - user=%s product_id=%s type=%s qty=%s reason=%s",
                    session.get("Username"),
                    form_data.get("product_id"),
                    form_data.get("transaction_type"),
                    form_data.get("quantity_input"),
                    error,
                )
                errors["form"] = str(error)
            else:
                logger.info(
                    "Stock transaction recorded - user=%s employee_id=%s product_id=%s type=%s qty=%s",
                    session.get("Username"),
                    employee_id,
                    form_data["product_id"],
                    form_data["transaction_type"],
                    form_data["quantity_input"],
                )
                flash("Inventory transaction recorded successfully.", "success")
                warning = gem_stock_service.stock_warning([form_data["product_id"]])
                if warning:
                    flash(warning, "warning")
                return redirect(url_for("employee.inventory"))

    return render_template(
        "employee/inventory_transaction.html",
        username=session.get("Username"),
        role=session.get("Role"),
        current_page="inventory",
        form_data=form_data,
        errors=errors,
        products=_with_gem_reserved(get_products_for_transaction()),
    )


def _with_gem_reserved(products):
    """Add each product's units held for GeM orders, for the form's warning."""

    reserved = gem_stock_service.reserved_totals()
    for product in products:
        product["gem_reserved"] = reserved.get(product["id"], 0)
    return products


@employee_bp.route("/employee/departments", methods=["GET"])
def departments():
    """Display every Catalog department and its Department Image Management status."""

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    return render_template(
        "employee/departments.html",
        username=session.get("Username"),
        role=session.get("Role"),
        current_page="departments",
        departments=get_departments_for_management(),
    )


@employee_bp.route("/employee/departments/<department_name>/edit", methods=["GET", "POST"])
def edit_department(department_name):
    """
    Display and handle the Add/Edit Department Image form for Employee and
    Admin roles. department_name must already exist in Catalog - departments
    are never freely nameable here, which is what prevents duplicates.
    """

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    department = get_department_for_edit(department_name)
    if department is None:
        abort(404)

    form_data = {
        "display_order": department["display_order"],
        "is_active": department["is_active"],
    }
    errors: dict = {}

    if request.method == "POST":
        display_order_raw = request.form.get("display_order", "").strip()
        is_active = "is_active" in request.form
        form_data = {"display_order": display_order_raw, "is_active": is_active}

        if not display_order_raw.isdigit():
            errors["display_order"] = "Display order must be a non-negative whole number."
        else:
            form_data["display_order"] = int(display_order_raw)

        image_file = request.files.get("image")
        image_file = image_file if image_file and image_file.filename else None
        if image_file:
            image_error = validate_image_file(image_file)
            if image_error:
                errors["image"] = image_error
        elif not department["is_configured"]:
            errors["image"] = "Please upload an image for this department."

        if not errors:
            try:
                # Use the canonical Catalog.Department string resolved by
                # get_department_for_edit() above, not the raw URL segment -
                # keeps DepartmentImages.DepartmentName consistently
                # canonical even if the URL had different casing/spacing.
                upsert_department_image(
                    department["department_name"], form_data["display_order"], is_active, image_file
                )
            except Exception:
                logger.exception(
                    "Save department FAILED - user=%s department=%r new_image=%s",
                    session.get("Username"),
                    department["department_name"],
                    bool(image_file),
                )
                errors["form"] = "Could not save this department. Please try again."
            else:
                flash(f'"{department["department_name"]}" saved successfully.', "success")
                return redirect(url_for("employee.departments"))

    return render_template(
        "employee/department_form.html",
        username=session.get("Username"),
        role=session.get("Role"),
        current_page="departments",
        department=department,
        form_data=form_data,
        errors=errors,
    )


@employee_bp.route("/employee/enquiries", methods=["GET"])
def enquiries():
    """Display customer enquiries for employees."""

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    username = session.get("Username")
    role = session.get("Role")

    page = request.args.get("page", 1, type=int)
    search = request.args.get("search", "").strip()
    filters = {"search": search}

    per_page = 20
    total_enquiries = get_enquiry_count(filters)
    page, total_pages, start_page, end_page = _paginate(page, total_enquiries, per_page)

    enquiry_list = get_enquiries(filters, page, per_page)

    return render_template(
        "employee/enquiries.html",
        username=username,
        role=role,
        current_page="enquiries",
        enquiries=enquiry_list,
        search=search,
        total_enquiries=total_enquiries,
        total_pages=total_pages,
        page=page,
        start_page=start_page,
        end_page=end_page,
    )


@employee_bp.route("/employee/customers", methods=["GET"])
def customers():
    """Display customers derived from enquiry records for employees."""

    if not session.get("UserID"):
        return redirect(url_for("employee.login"))

    if session.get("Role") not in EMPLOYEE_PORTAL_ROLES:
        abort(403)

    username = session.get("Username")
    role = session.get("Role")

    page = request.args.get("page", 1, type=int)
    search = request.args.get("search", "").strip()
    filters = {"search": search}

    per_page = 20
    total_customers = get_customer_count(filters)
    page, total_pages, start_page, end_page = _paginate(page, total_customers, per_page)

    customer_list = get_customers(filters, page, per_page)

    return render_template(
        "employee/customers.html",
        username=username,
        role=role,
        current_page="customers",
        customers=customer_list,
        search=search,
        total_customers=total_customers,
        total_pages=total_pages,
        page=page,
        start_page=start_page,
        end_page=end_page,
    )


@employee_bp.route("/employee/logout", methods=["GET"])
def logout():
    """Clear session and redirect to login."""

    session.clear()

    flash("You have been logged out successfully.", "success")
    return redirect(url_for("employee.login"))
