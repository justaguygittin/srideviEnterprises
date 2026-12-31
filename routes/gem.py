"""
=========================================================
Project : Sridevi Enterprises
File    : gem.py
Purpose : GeM module routes: orders entered by hand, or read from the
          contract PDF downloaded from GeM (upload -> review -> save), the
          buyers register (buyers grouped across orders), and stock for
          GeM orders (reserve per order, GeM stock needed).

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

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, session, url_for

from routes.employee import _paginate
from services import (
    gem_access_service,
    gem_buyer_service,
    gem_contract_service,
    gem_order_service,
    gem_stock_service,
    gst_service,
)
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
        stock=gem_stock_service.order_stock(order),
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


def _order_form(order, contract: dict | None = None):
    """
    Show and save the order form; `order` is None when adding. `contract`
    ({token, name, notes, duplicate}) when the form was filled in from an
    uploaded contract PDF.
    """

    order_id = order["GemOrderID"] if order else None
    form_data = gem_order_service.order_to_form(order) if order else {"consignees": [{}], "items": [{}]}
    if contract:
        form_data = contract["form"]
    updated_at = str(order["UpdatedAt"]) if order else ""
    errors: dict = {}
    document = None

    if request.method == "POST":
        updated_at = request.form.get("updated_at", "")
        token = "" if order else request.form.get("contract_token", "")
        form_data, errors = gem_order_service.validate_order(request.form)
        if token:
            document = gem_contract_service.pending_document(token)
            contract = {"token": token, "name": gem_contract_service.pending_name(token), "notes": [],
                        "duplicate": None}
            if document is None:
                errors["form"] = ("The uploaded contract is no longer available (uploads are kept for "
                                  f"{gem_contract_service.PENDING_DAYS} days). Upload it again.")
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
                    order_id = gem_order_service.create_order(
                        form_data, session["UserID"], request.remote_addr,
                        source="Contract PDF" if document else "Manual", document=document,
                    )
                    if document:
                        gem_contract_service.forget_pending(token)
                    flash(f'GeM order {form_data["order_number"]} was added'
                          f'{" with its contract PDF" if document else ""}.', "success")
                return redirect(url_for("gem.order_details", order_id=order_id))
            except gem_order_service.DuplicateOrderError:
                errors["order_number"] = "Someone else just added an order with this number."
            except gem_order_service.OrderChangedError:
                errors["form"] = ("Someone else changed this order after you opened it. Open it again to see "
                                  "their changes - your edits were not saved.")
            except gem_order_service.StatusChangeError as problem:
                flash(str(problem), "warning")
                return redirect(url_for("gem.order_details", order_id=order_id))
            except gem_buyer_service.BuyerError as problem:
                errors["buyer_ref"] = str(problem)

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
        buyers=gem_buyer_service.get_buyer_choices(),
        contract=contract,
    )


# ---------------------------------------------------------------------------
# Contract PDF import
# ---------------------------------------------------------------------------

@gem_bp.route("/employee/gem/contracts/upload", methods=["GET", "POST"])
@_gem_access()
@csrf_protect
def upload_contract():
    """Upload a GeM contract PDF; on success go to its review form."""

    error = None
    if request.method == "POST":
        upload = request.files.get("contract")
        if not upload or not upload.filename:
            error = "Choose the contract PDF first."
        elif not upload.filename.lower().endswith(".pdf"):
            error = "Upload the contract as a PDF, as downloaded from GeM."
        else:
            try:
                token = gem_contract_service.save_upload(upload)
            except gem_contract_service.ContractReadError as problem:
                error = str(problem)
            else:
                return redirect(url_for("gem.review_contract", token=token))
    return _render("employee/gem_contract_upload.html", error=error,
                   max_mb=gem_contract_service.MAX_BYTES // (1024 * 1024)), (400 if error else 200)


@gem_bp.route("/employee/gem/contracts/<token>/review", methods=["GET"])
@_gem_access()
def review_contract(token):
    """The order form, filled in from an uploaded contract, with notes on what to check."""

    try:
        result = gem_contract_service.review(token)
    except gem_contract_service.ContractReadError as problem:
        flash(str(problem), "warning")
        return redirect(url_for("gem.upload_contract"))
    if result is None:
        flash("That upload is no longer available. Upload the contract again.", "warning")
        return redirect(url_for("gem.upload_contract"))
    result.update(token=token, name=gem_contract_service.pending_name(token))
    return _order_form(None, contract=result)


@gem_bp.route("/employee/gem/contracts/<token>/file", methods=["GET"])
@_gem_access()
def pending_contract_file(token):
    """The uploaded PDF, before it is saved with an order (uploader only)."""

    path = gem_contract_service.pending_path(token)
    if path is None:
        abort(404)
    return send_file(path, mimetype="application/pdf", download_name=gem_contract_service.pending_name(token))


@gem_bp.route("/employee/gem/orders/<int:order_id>/documents/<int:document_id>", methods=["GET"])
@_gem_access()
def order_document(order_id, document_id):
    found = gem_contract_service.document_path(order_id, document_id)
    if found is None:
        abort(404)
    path, name = found
    return send_file(path, mimetype="application/pdf", download_name=name)


@gem_bp.route("/employee/gem/orders/<int:order_id>/status", methods=["POST"])
@_gem_access()
@csrf_protect(redirect_endpoint="gem.order_list")
def change_status(order_id):
    try:
        released = gem_order_service.change_status(
            order_id,
            request.form.get("current_status", ""),
            request.form.get("status", ""),
            request.form.get("reason", ""),
            gem_access_service.current_access(),
            session["UserID"],
            request.remote_addr,
        )
        flash(f'Status changed to "{request.form.get("status")}".', "success")
        if released:
            message = "The order's reserved stock was released."
            if request.form.get("status") not in ("Cancelled", "Returned / Rejected"):
                message += (" Stock quantities have not changed: record a Stock Out in Inventory for the goods "
                            "that have left.")
            flash(message, "info")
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


def _purchase_only():
    if not gem_access_service.current_access().get("purchase"):
        abort(403)


@gem_bp.route("/employee/gem/orders/<int:order_id>/stock/reserve", methods=["POST"])
@_gem_access()
@csrf_protect(redirect_endpoint="gem.order_list")
def reserve_stock(order_id):
    """Purchase area: hold free stock for this order."""

    _purchase_only()
    try:
        changes = gem_stock_service.reserve_order(order_id, session["UserID"], request.remote_addr)
        flash("Stock reserved. " + "; ".join(changes), "success")
    except gem_stock_service.StockError as problem:
        flash(str(problem), "warning")
    return redirect(url_for("gem.order_details", order_id=order_id) + "#stock")


@gem_bp.route("/employee/gem/orders/<int:order_id>/stock/release", methods=["POST"])
@_gem_access()
@csrf_protect(redirect_endpoint="gem.order_list")
def release_stock(order_id):
    """Purchase area: give back everything this order holds."""

    _purchase_only()
    try:
        gem_stock_service.release_order(order_id, session["UserID"], request.remote_addr,
                                        why="Released by hand.")
        flash("The order's reserved stock was released.", "success")
    except gem_stock_service.StockError as problem:
        flash(str(problem), "warning")
    return redirect(url_for("gem.order_details", order_id=order_id) + "#stock")


@gem_bp.route("/employee/gem/stock", methods=["GET"])
@_gem_access()
def stock_needed():
    """Products open GeM orders need: what to buy and what can be reserved."""

    show = "all" if request.args.get("show") == "all" else "short"
    return _render(
        "employee/gem_stock.html",
        current_page="gem_stock",
        needed=gem_stock_service.get_stock_needed(show),
        show=show,
    )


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


# ---------------------------------------------------------------------------
# Buyers register
# ---------------------------------------------------------------------------

def _load_buyer(buyer_id: int):
    buyer = gem_buyer_service.get_buyer(buyer_id)
    if buyer is None:
        abort(404)
    return buyer


@gem_bp.route("/employee/gem/buyers", methods=["GET"])
@_gem_access()
def buyer_list():
    """Searchable list of GeM buyers with their order totals."""

    filters = {
        "search": request.args.get("search", "").strip(),
        "state": request.args.get("state", "") if request.args.get("state", "") in gst_service.STATE_NAMES else "",
        "sort": request.args.get("sort", "recent") if request.args.get("sort") in gem_buyer_service.SORTS else "recent",
    }
    total = gem_buyer_service.get_buyer_count(filters)
    page, total_pages, start_page, end_page = _paginate(request.args.get("page", 1, type=int), total, _PER_PAGE)
    query = {"search": filters["search"] or None, "state": filters["state"] or None,
             "sort": filters["sort"] if filters["sort"] != "recent" else None}
    return _render(
        "employee/gem_buyers.html",
        current_page="gem_buyers",
        buyers=gem_buyer_service.get_buyers(filters, page, _PER_PAGE),
        filters=filters,
        query=query,
        states=sorted(gst_service.STATE_NAMES.items(), key=lambda pair: pair[1]),
        total_buyers=total,
        page=page,
        total_pages=total_pages,
        start_page=start_page,
        end_page=end_page,
    )


@gem_bp.route("/employee/gem/buyers/<int:buyer_id>", methods=["GET"])
@_gem_access()
def buyer_details(buyer_id):
    buyer = _load_buyer(buyer_id)
    access = gem_access_service.current_access()
    return _render(
        "employee/gem_buyer_details.html",
        current_page="gem_buyers",
        buyer=buyer,
        merge_choices=[choice for choice in gem_buyer_service.get_buyer_choices() if choice["BuyerID"] != buyer_id]
        if access["admin"] else [],
    )


@gem_bp.route("/employee/gem/buyers/add", methods=["GET", "POST"])
@_gem_access()
@csrf_protect
def add_buyer():
    return _buyer_form(None)


@gem_bp.route("/employee/gem/buyers/<int:buyer_id>/edit", methods=["GET", "POST"])
@_gem_access()
@csrf_protect
def edit_buyer(buyer_id):
    return _buyer_form(_load_buyer(buyer_id))


def _buyer_form(buyer):
    buyer_id = buyer["BuyerID"] if buyer else None
    form_data = gem_buyer_service.buyer_to_form(buyer) if buyer else {}
    updated_at = str(buyer["UpdatedAt"]) if buyer else ""
    errors: dict = {}

    if request.method == "POST":
        updated_at = request.form.get("updated_at", "")
        form_data, errors = gem_buyer_service.validate_buyer(request.form)
        if not errors:
            owner = gem_buyer_service.email_owner(form_data["email"], buyer_id)
            if owner:
                errors["email"] = (f'This email belongs to the buyer {owner["BuyerName"]}. If they are the same '
                                   "office, ask an Admin to merge the two buyers.")
        if not errors:
            try:
                if buyer_id:
                    changed = gem_buyer_service.update_buyer(buyer_id, form_data, updated_at, session["UserID"])
                    flash("Buyer saved." if changed else "Nothing was changed.", "success" if changed else "info")
                else:
                    buyer_id = gem_buyer_service.create_buyer(form_data, session["UserID"])
                    flash(f'Buyer {form_data["name"]} was added.', "success")
                return redirect(url_for("gem.buyer_details", buyer_id=buyer_id))
            except gem_buyer_service.BuyerError as problem:
                errors["email"] = str(problem)
            except gem_buyer_service.BuyerChangedError:
                errors["form"] = ("Someone else changed this buyer after you opened it. Open it again to see "
                                  "their changes - your edits were not saved.")

    return _render(
        "employee/gem_buyer_form.html",
        current_page="gem_buyers",
        buyer=buyer,
        form_data=form_data,
        errors=errors,
        updated_at=updated_at,
        states=sorted(gst_service.STATE_NAMES.items(), key=lambda pair: pair[1]),
    )


@gem_bp.route("/employee/gem/buyers/<int:buyer_id>/emails/forget", methods=["POST"])
@_gem_access()
@csrf_protect(redirect_endpoint="gem.buyer_list")
def forget_buyer_email(buyer_id):
    try:
        forgotten = gem_buyer_service.forget_email(buyer_id, request.form.get("email_key", ""))
        flash("New orders from that email will no longer be matched to this buyer." if forgotten
              else "That email was not found on this buyer.", "success" if forgotten else "info")
    except gem_buyer_service.BuyerError as problem:
        flash(str(problem), "warning")
    return redirect(url_for("gem.buyer_details", buyer_id=buyer_id) + "#emails")


@gem_bp.route("/employee/gem/buyers/<int:buyer_id>/merge", methods=["POST"])
@_gem_access(admin_only=True)
@csrf_protect(redirect_endpoint="gem.buyer_list")
def merge_buyer(buyer_id):
    """Admin: merge another buyer into this one (its orders, emails and notes move here)."""

    other_id = gem_buyer_service.parse_reference(request.form.get("other", ""))
    if other_id is None:
        flash("Pick the buyer to merge from the list.", "warning")
        return redirect(url_for("gem.buyer_details", buyer_id=buyer_id) + "#merge")
    try:
        moved = gem_buyer_service.merge_buyers(buyer_id, other_id, session["UserID"], request.remote_addr)
        flash(f"Buyers merged. {moved} {'order was' if moved == 1 else 'orders were'} moved to this buyer.", "success")
    except gem_buyer_service.BuyerError as problem:
        flash(str(problem), "warning")
    return redirect(url_for("gem.buyer_details", buyer_id=buyer_id))
