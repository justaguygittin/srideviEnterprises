"""
=========================================================
Project : Sridevi Enterprises
File    : vendors.py
Purpose : Vendor list (Vendor Management stage 1) and vendor bills
          (stage 2).

          Admins and Employees can see, add and edit vendors. Bank and UPI
          details, the Excel import and vendor bills are Admin only: bills
          hold purchase cost.

Author  : Srikar
=========================================================
"""

from functools import wraps

from datetime import date

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, session, url_for

from routes.employee import EMPLOYEE_PORTAL_ROLES, _paginate
from services import gem_stock_service, vendor_bill_service, vendor_import_service, vendor_service
from services.auth_service import get_employee_id_for_user
from services.csrf_service import csrf_protect

vendors_bp = Blueprint("vendors", __name__)

_PER_PAGE = 20
_RECENT_BILLS = 10


def _portal_access(*roles):
    """Anonymous -> login page; any role not listed -> 403. Runs before CSRF."""

    def decorate(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not session.get("UserID"):
                return redirect(url_for("employee.login"))
            if session.get("Role") not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapper

    return decorate


def _is_admin() -> bool:
    return session.get("Role") == "Admin"


def _render(template: str, current_page: str = "vendors", **context):
    return render_template(
        template,
        username=session.get("Username"),
        role=session.get("Role"),
        current_page=current_page,
        is_admin=_is_admin(),
        **context,
    )


@vendors_bp.route("/employee/vendors", methods=["GET"])
@_portal_access(*EMPLOYEE_PORTAL_ROLES)
def vendor_list():
    """Searchable, paginated vendor list."""

    filters = {
        "search": request.args.get("search", "").strip(),
        "incomplete": request.args.get("show") == "incomplete",
    }
    total = vendor_service.get_vendor_count(filters, _is_admin())
    page, total_pages, start_page, end_page = _paginate(
        request.args.get("page", 1, type=int), total, _PER_PAGE
    )
    return _render(
        "employee/vendors.html",
        vendors=vendor_service.get_vendors(filters, page, _PER_PAGE, _is_admin()),
        filters=filters,
        total_vendors=total,
        page=page,
        total_pages=total_pages,
        start_page=start_page,
        end_page=end_page,
    )


@vendors_bp.route("/employee/vendors/<int:vendor_id>", methods=["GET"])
@_portal_access(*EMPLOYEE_PORTAL_ROLES)
def vendor_details(vendor_id):
    """One vendor's details."""

    vendor = vendor_service.get_vendor(vendor_id, _is_admin())
    if vendor is None:
        abort(404)
    bills = None
    if _is_admin():
        bills = vendor_bill_service.get_bills({"vendor_id": vendor_id}, 1, _RECENT_BILLS)
    return _render("employee/vendor_details.html", vendor=vendor, bills=bills, recent_bills=_RECENT_BILLS)


@vendors_bp.route("/employee/vendors/add", methods=["GET", "POST"])
@_portal_access(*EMPLOYEE_PORTAL_ROLES)
@csrf_protect
def add_vendor():
    return _vendor_form(None)


@vendors_bp.route("/employee/vendors/<int:vendor_id>/edit", methods=["GET", "POST"])
@_portal_access(*EMPLOYEE_PORTAL_ROLES)
@csrf_protect
def edit_vendor(vendor_id):
    vendor = vendor_service.get_vendor(vendor_id, _is_admin())
    if vendor is None:
        abort(404)
    return _vendor_form(vendor)


def _vendor_form(vendor):
    """Show and save the vendor form; `vendor` is None when adding."""

    vendor_id = vendor["vendor_id"] if vendor else None
    form_data = vendor or {}
    errors: dict = {}

    if request.method == "POST":
        form_data, errors = vendor_service.validate_vendor(request.form, _is_admin())
        if not errors:
            duplicate = vendor_service.find_duplicate(form_data, vendor_id)
            if duplicate:
                errors["form"] = f'"{duplicate["VendorName"]}" is already in the list with this GSTIN, or this name and phone.'
        if not errors:
            try:
                if vendor_id:
                    vendor_service.update_vendor(vendor_id, form_data, session["UserID"], _is_admin())
                else:
                    vendor_id = vendor_service.create_vendor(form_data, session["UserID"], _is_admin())
            except vendor_service.DuplicateVendorError:
                errors["form"] = "Another vendor with this GSTIN was just added."
            else:
                flash(f'{form_data["vendor_name"]} was saved.', "success")
                return redirect(url_for("vendors.vendor_details", vendor_id=vendor_id))

    return _render(
        "employee/vendor_form.html", vendor=vendor, form_data=form_data, errors=errors,
        bank_names=vendor_service.BANK_NAMES,
    )


@vendors_bp.route("/employee/vendors/import", methods=["GET", "POST"])
@_portal_access("Admin")
@csrf_protect
def import_vendors():
    """Add vendors from an Excel sheet (Admin only)."""

    result = None
    error = None
    if request.method == "POST":
        upload = request.files.get("file")
        if not upload or not upload.filename:
            error = "Choose an Excel file first."
        elif not upload.filename.lower().endswith(".xlsx"):
            error = "Only .xlsx files can be imported. In Excel, use Save As and pick Excel Workbook."
        else:
            try:
                content = upload.stream.read(vendor_import_service.MAX_FILE_BYTES + 1)
                result = vendor_import_service.import_vendors(content, session["UserID"])
            except vendor_import_service.VendorImportError as problem:
                error = str(problem)
            except vendor_service.DuplicateVendorError:
                error = "Someone added one of these vendors during the import, so nothing was saved. Please try again."

    return _render(
        "admin/vendor_import.html", result=result, error=error, max_vendors=vendor_import_service.MAX_VENDORS
    )


@vendors_bp.route("/employee/vendors/import/template", methods=["GET"])
@_portal_access("Admin")
def import_template():
    """Download the blank Excel template."""

    return Response(
        vendor_import_service.build_template(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=vendor-template.xlsx"},
    )


# ---------------------------------------------------------------------------
# Vendor bills (Admin only)
# ---------------------------------------------------------------------------

_NO_EMPLOYEE_RECORD = (
    "Your account is not linked to an employee record, so the stock change cannot be recorded. "
    "Contact your administrator."
)


@vendors_bp.route("/employee/vendor-bills", methods=["GET"])
@_portal_access("Admin")
def bill_list():
    """Searchable, paginated list of vendor bills."""

    filters = {
        "search": request.args.get("search", "").strip(),
        "status": request.args.get("status", ""),
    }
    if filters["status"] not in vendor_bill_service.STATUSES:
        filters["status"] = ""
    total = vendor_bill_service.get_bill_count(filters)
    page, total_pages, start_page, end_page = _paginate(
        request.args.get("page", 1, type=int), total, _PER_PAGE
    )
    return _render(
        "admin/vendor_bills.html",
        current_page="vendor_bills",
        bills=vendor_bill_service.get_bills(filters, page, _PER_PAGE),
        filters=filters,
        statuses=vendor_bill_service.STATUSES,
        total_bills=total,
        page=page,
        total_pages=total_pages,
        start_page=start_page,
        end_page=end_page,
    )


@vendors_bp.route("/employee/vendor-bills/<int:bill_id>", methods=["GET"])
@_portal_access("Admin")
def bill_details(bill_id):
    bill = vendor_bill_service.get_bill(bill_id)
    if bill is None:
        abort(404)
    return _render(
        "admin/vendor_bill_details.html", current_page="vendor_bills", bill=bill,
        tax_types=vendor_bill_service.TAX_TYPES, cancel_error=None, cancel_reason="",
    )


@vendors_bp.route("/employee/vendor-bills/<int:bill_id>/cancel", methods=["POST"])
@_portal_access("Admin")
@csrf_protect
def cancel_bill(bill_id):
    bill = vendor_bill_service.get_bill(bill_id)
    if bill is None:
        abort(404)
    reason = request.form.get("reason", "").strip()
    employee_id = get_employee_id_for_user(session["UserID"])
    try:
        if employee_id is None:
            raise vendor_bill_service.BillError(_NO_EMPLOYEE_RECORD)
        vendor_bill_service.cancel_bill(bill_id, reason, session["UserID"], employee_id)
    except vendor_bill_service.BillError as problem:
        return _render(
            "admin/vendor_bill_details.html", current_page="vendor_bills",
            bill=vendor_bill_service.get_bill(bill_id), tax_types=vendor_bill_service.TAX_TYPES,
            cancel_error=str(problem), cancel_reason=reason,
        ), 400
    flash(f"Bill {bill['BillNumber']} was cancelled and its stock taken back out.", "success")
    warning = gem_stock_service.stock_warning([line["ProductID"] for line in bill["lines"] if line["ProductID"]])
    if warning:
        flash(warning, "warning")
    return redirect(url_for("vendors.bill_details", bill_id=bill_id))


@vendors_bp.route("/employee/vendor-bills/add", methods=["GET", "POST"])
@_portal_access("Admin")
@csrf_protect
def add_bill():
    """Enter a vendor bill; saving it adds its products to stock."""

    errors: dict = {}
    form_data: dict = {"items": [{"kind": "product"}], "bill_date": date.today().isoformat()}
    copied_from = None
    from_gem = False

    if request.method == "POST":
        form_data, errors = vendor_bill_service.validate_bill(request.form)
        if not errors:
            if vendor_bill_service.find_duplicate(form_data["vendor_id"], form_data["bill_number"]):
                errors["bill_number"] = "This vendor already has a bill with this number."
        employee_id = get_employee_id_for_user(session["UserID"])
        if not errors and employee_id is None:
            errors["form"] = _NO_EMPLOYEE_RECORD
        if not errors:
            try:
                bill_id = vendor_bill_service.create_bill(form_data, session["UserID"], employee_id)
            except vendor_bill_service.BillError as problem:
                errors["form"] = str(problem)
            else:
                flash(f"Bill {form_data['bill_number']} was saved and its products added to stock.", "success")
                return redirect(url_for("vendors.bill_details", bill_id=bill_id))
        if not form_data["items"]:
            form_data["items"] = [{"kind": "product"}]
    else:
        copy_id = request.args.get("copy", type=int)
        vendor_id = request.args.get("vendor_id", type=int)
        if request.args.get("gem_shortfall") == "1":
            # Started from GeM stock needed: one line per product to buy.
            items = gem_stock_service.bill_items_to_buy()
            if items:
                form_data["items"] = items
                from_gem = True
            else:
                flash("Open GeM orders are not short of any product right now.", "info")
        if copy_id:
            source = vendor_bill_service.get_bill(copy_id)
            if source is None:
                abort(404)
            form_data = vendor_bill_service.bill_to_form(source)
            copied_from = source
        elif vendor_id:
            vendor = vendor_bill_service.get_vendor_choice(vendor_id)
            if vendor is None:
                abort(404)
            form_data.update(vendor=vendor["reference"], tax_type=vendor["tax_type"])

    return _render(
        "admin/vendor_bill_form.html",
        current_page="vendor_bills",
        form_data=form_data,
        errors=errors,
        copied_from=copied_from,
        from_gem=from_gem,
        tax_types=vendor_bill_service.TAX_TYPES,
        line_types=vendor_bill_service.LINE_TYPES,
        vendors=vendor_bill_service.get_vendor_choices(),
        catalog=vendor_bill_service.get_catalog_choices(),
        max_round_off=vendor_bill_service.MAX_ROUND_OFF,
    )
