"""
=========================================================
Project : Sridevi Enterprises
File    : vendors.py
Purpose : Vendor list routes (Vendor Management stage 1).

          Admins and Employees can see, add and edit vendors. Bank and UPI
          details, and the Excel import, are Admin only.

Author  : Srikar
=========================================================
"""

from functools import wraps

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, session, url_for

from routes.employee import EMPLOYEE_PORTAL_ROLES, _paginate
from services import vendor_import_service, vendor_service
from services.csrf_service import csrf_protect

vendors_bp = Blueprint("vendors", __name__)

_PER_PAGE = 20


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


def _render(template: str, **context):
    return render_template(
        template,
        username=session.get("Username"),
        role=session.get("Role"),
        current_page="vendors",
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
    return _render("employee/vendor_details.html", vendor=vendor)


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
