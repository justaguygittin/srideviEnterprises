"""
=========================================================
Project : Sridevi Enterprises
File    : gem.py
Purpose : GeM module routes (stage 1: orders entered by hand).

          Who gets in: Admins, and Employees an Admin has given GeM access
          (/admin/gem-access). Everyone else gets 403 - including Employees
          without access, whatever URL they type. Which statuses a person
          can set depends on their GeM areas; see
          services/gem_access_service.py.

Author  : Srikar
=========================================================
"""

import logging
from functools import wraps

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from routes.employee import _paginate
from services import gem_access_service, gem_order_service, gst_service
from services.csrf_service import csrf_protect

logger = logging.getLogger(__name__)

gem_bp = Blueprint("gem", __name__)

_PER_PAGE = 20


def _gem_access(admin_only: bool = False):
    """Anonymous -> login page; no GeM access (or not Admin) -> 403. Runs before CSRF."""

    def decorate(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not session.get("UserID"):
                return redirect(url_for("employee.login"))
            access = gem_access_service.current_access()
            if not access["admin" if admin_only else "gem"]:
                abort(403)
            return view(*args, **kwargs)

        return wrapper

    return decorate


def _render(template: str, current_page: str = "gem_orders", **context):
    return render_template(
        template,
        username=session.get("Username"),
        role=session.get("Role"),
        current_page=current_page,
        access=gem_access_service.current_access(),
        **context,
    )


def _load_order(order_id: int):
    order = gem_order_service.get_order(order_id)
    if order is None:
        abort(404)
    return order


@gem_bp.route("/employee/gem", methods=["GET"])
@_gem_access()
def order_list():
    """Searchable, filterable, paginated GeM orders."""

    assigned = request.args.get("assigned", "")
    filters = {
        "search": request.args.get("search", "").strip(),
        "status": request.args.get("status", "open"),
        "assigned_to": session["UserID"] if assigned == "me" else None,
        "overdue": request.args.get("overdue") == "1",
    }
    total = gem_order_service.get_order_count(filters)
    page, total_pages, start_page, end_page = _paginate(request.args.get("page", 1, type=int), total, _PER_PAGE)
    query = {
        "search": filters["search"] or None,
        "status": filters["status"],
        "assigned": "me" if assigned == "me" else None,
        "overdue": "1" if filters["overdue"] else None,
    }
    return _render(
        "employee/gem_orders.html",
        orders=gem_order_service.get_orders(filters, page, _PER_PAGE),
        filters=filters,
        query=query,
        statuses=gem_order_service.STATUS_NAMES,
        total_orders=total,
        page=page,
        total_pages=total_pages,
        start_page=start_page,
        end_page=end_page,
    )


@gem_bp.route("/employee/gem/orders/<int:order_id>", methods=["GET"])
@_gem_access()
def order_details(order_id):
    order = _load_order(order_id)
    access = gem_access_service.current_access()
    return _render(
        "employee/gem_order_details.html",
        order=order,
        next_statuses=gem_order_service.allowed_statuses(order["Status"], access),
        reopen_statuses=[name for name, _ in gem_order_service.FLOW if name != gem_order_service.COMPLETED],
        flow_names=[name for name, _ in gem_order_service.FLOW],
        exception_names=[name for name, _ in gem_order_service.EXCEPTIONS],
    )


@gem_bp.route("/employee/gem/orders/add", methods=["GET", "POST"])
@_gem_access()
@csrf_protect
def add_order():
    return _order_form(None)


@gem_bp.route("/employee/gem/orders/<int:order_id>/edit", methods=["GET", "POST"])
@_gem_access()
@csrf_protect
def edit_order(order_id):
    order = _load_order(order_id)
    if order["closed"]:
        flash("This order is closed. An admin must reopen it before it can be edited.", "warning")
        return redirect(url_for("gem.order_details", order_id=order_id))
    return _order_form(order)


def _order_form(order):
    """Show and save the order form; `order` is None when adding."""

    order_id = order["GemOrderID"] if order else None
    form_data = gem_order_service.order_to_form(order) if order else {"consignees": [{}], "items": [{}]}
    updated_at = str(order["UpdatedAt"]) if order else ""
    errors: dict = {}

    if request.method == "POST":
        updated_at = request.form.get("updated_at", "")
        form_data, errors = gem_order_service.validate_order(request.form)
        if not errors:
            duplicate = gem_order_service.find_duplicate(form_data["order_number"], order_id)
            if duplicate:
                errors["order_number"] = f'GeM order {duplicate["OrderNumber"]} is already in the system.'
        if not errors:
            try:
                if order_id:
                    changed = gem_order_service.update_order(
                        order_id, form_data, updated_at, session["UserID"], request.remote_addr
                    )
                    flash("Order saved." if changed else "Nothing was changed.", "success" if changed else "info")
                else:
                    order_id = gem_order_service.create_order(form_data, session["UserID"], request.remote_addr)
                    flash(f'GeM order {form_data["order_number"]} was added.', "success")
                return redirect(url_for("gem.order_details", order_id=order_id))
            except gem_order_service.DuplicateOrderError:
                errors["order_number"] = "Someone else just added an order with this number."
            except gem_order_service.OrderChangedError:
                errors["form"] = ("Someone else changed this order after you opened it. Open it again to see "
                                  "their changes - your edits were not saved.")
            except gem_order_service.StatusChangeError as problem:
                flash(str(problem), "warning")
                return redirect(url_for("gem.order_details", order_id=order_id))

        if not form_data["consignees"]:
            form_data["consignees"] = [{}]
        if not form_data["items"]:
            form_data["items"] = [{}]

    return _render(
        "employee/gem_order_form.html",
        order=order,
        form_data=form_data,
        errors=errors,
        updated_at=updated_at,
        bid_types=gem_order_service.BID_TYPES,
        states=sorted(gst_service.STATE_NAMES.items(), key=lambda pair: pair[1]),
        assignable=gem_access_service.get_assignable_users(),
        catalog=gem_order_service.get_catalog_choices(),
    )


@gem_bp.route("/employee/gem/orders/<int:order_id>/status", methods=["POST"])
@_gem_access()
@csrf_protect(redirect_endpoint="gem.order_list")
def change_status(order_id):
    try:
        gem_order_service.change_status(
            order_id,
            request.form.get("current_status", ""),
            request.form.get("status", ""),
            request.form.get("reason", ""),
            gem_access_service.current_access(),
            session["UserID"],
            request.remote_addr,
        )
        flash(f'Status changed to "{request.form.get("status")}".', "success")
    except gem_order_service.StatusChangeError as problem:
        flash(str(problem), "warning")
    return redirect(url_for("gem.order_details", order_id=order_id))


@gem_bp.route("/employee/gem/orders/<int:order_id>/reopen", methods=["POST"])
@_gem_access(admin_only=True)
@csrf_protect(redirect_endpoint="gem.order_list")
def reopen_order(order_id):
    try:
        gem_order_service.reopen_order(
            order_id, request.form.get("status", ""), request.form.get("reason", ""),
            session["UserID"], request.remote_addr,
        )
        flash("Order reopened.", "success")
    except gem_order_service.StatusChangeError as problem:
        flash(str(problem), "warning")
    return redirect(url_for("gem.order_details", order_id=order_id))


@gem_bp.route("/employee/gem/orders/<int:order_id>/notes", methods=["POST"])
@_gem_access()
@csrf_protect(redirect_endpoint="gem.order_list")
def add_note(order_id):
    problem = gem_order_service.add_note(order_id, request.form.get("body", ""), session["UserID"])
    flash(problem or "Note added.", "warning" if problem else "success")
    return redirect(url_for("gem.order_details", order_id=order_id) + "#notes")


@gem_bp.route("/admin/gem-access", methods=["GET", "POST"])
@_gem_access(admin_only=True)
@csrf_protect
def manage_access():
    """Admin: give or remove employees' GeM access and areas."""

    if request.method == "POST":
        user_id = request.form.get("user_id", type=int)
        enabled = request.form.get("enabled") == "1"
        areas = {area for area in gem_access_service.AREAS if request.form.get(area) == "1"}
        try:
            gem_access_service.set_access(user_id, enabled, areas, session["UserID"])
            flash("GeM access saved." if enabled else "GeM access removed.", "success")
        except gem_access_service.NotAnEmployeeError:
            flash("GeM access can only be set for employee accounts.", "warning")
        return redirect(url_for("gem.manage_access"))

    return _render(
        "admin/gem_access.html",
        current_page="gem_access",
        accounts=gem_access_service.get_access_list(),
        areas=gem_access_service.AREAS,
    )
