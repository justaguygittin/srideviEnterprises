# AI_CONTEXT.md

# Sridevi Enterprises
Current Version: v1.4.0 — stock for GeM orders (v1.3.0: GeM buyers register; v1.2.0: portal redesign, Vendor Management list and bills, GeM orders with contract PDF import)

The single source of truth for the version string is `Config.APP_VERSION`
(`config.py`), surfaced via `GET /health` and the Employee Dashboard's System
Status panel. This header and `README.md` must be updated alongside it.
Versioning (from v1.2.0): bump the minor number once per fully developed
feature (v1.2.0 -> v1.3.0), a patch number for fixes, and move CHANGELOG's
[Unreleased] entries under the new version heading at the same time.

---

## How This Document Is Organized

1. **Project Overview** — what this is, scope, technology stack
2. **Implemented Features** — what is built today, and how each feature behaves
3. **Architecture & Conventions** — layered architecture, RBAC model, data conventions, coding/UI rules that apply to all future work
4. **Development Workflow** — testing policy, Git workflow
5. **Deployment Notes** — deployment target, lessons learned, what's been prepared
6. **Planned Roadmap** — v0.8.0 onward, not yet built

---

# 1. Project Overview

Sridevi Enterprises is a Flask-based showroom management system for a furniture and home appliances business.

The application consists of two major modules:

1. Customer Website
2. Employee Management Portal

The Employee Portal was the v0.7.0 development priority and is now feature-complete (see Implemented Features). The objective is to complete a fully functional demonstration build before expanding into advanced business modules.

## Current Scope

The current project is focused solely on the Sridevi Enterprises showroom application.

The application must become a complete, deployable standalone system before any integration with external projects is considered.

**Update (Invoice Generator Module merge):** the launch-only bridge described below has been superseded. The standalone Receipt Generator project has been merged into this codebase as `routes/receipts.py` (mounted at `/employee/invoices`) — it is no longer a second, independently-deployed Flask application, and the Employee Portal no longer links out to anything external for invoicing. See "Invoice Generator Module (Merge)" below for what changed and why; the "Employee Invoice Generator Bridge" section further down is kept for history only.

## Technology Stack

Backend
- Python 3
- Flask
- MariaDB
- mysql-connector-python

Frontend
- HTML5
- Bootstrap 5
- CSS3
- JavaScript

Template Engine
- Jinja2

Deployment
- HostCare
- Passenger WSGI

Version Control
- Git
- GitHub

---

# 2. Implemented Features

## Customer Website

✓ Home Page (see Homepage below for section detail)
✓ Products Page (search, filters, pagination)
✓ Product Details Page
✓ Departments Page (customer-facing label; internal route/template still `/categories` — see Categories Page below and Department Image Management)
✓ Search
✓ Contact Page (general enquiry form)

Not yet built (see Planned Roadmap):
- Product Comparison — **no route exists.** `/compare` was a placeholder route returning a bare `<h2>Compare - Coming Soon</h2>` with no layout; it was removed entirely in v1.0 Sprint 11 (RC-3) and now falls through to the branded 404 like any other unknown URL. See "Sprint 11 — Release Candidate" below. It had already been unlinked from the navbar and footer during the Customer Experience Audit; those placeholder comments are gone too. If Compare is ever built, add the route and the two nav entries together — nothing is left behind to reactivate.

### Homepage

The homepage no longer displays categories as a static grid — it uses a Featured Categories Slider.

Sections, in order:
- Hero
- Quick Actions
- Featured Categories Slider
- Featured Products
- Popular Brands
- About Section
- Location Map

The dedicated Categories page (`/categories`) is separate and unaffected by the slider — see Categories Page below.

The Featured Products section displays 8 products from `get_featured_products()` (`services/customer_service.py`) — a `LIMIT 8` query, randomly ordered (`ORDER BY RAND()`) for variety on each page load, not a fixed "first 8 by id". It uses the homepage's own `.product-card` markup/styling (distinct from the Products page's `.catalog-product-card`) and ends with a centered "View All Products" button linking to `/products`. No backend changes were needed — the query already returned exactly 8 products.

Regression tested: Homepage, Products page, Categories navigation, Mobile, Desktop, no JS console errors, no route changes.

**Bug fix (Department Image Management sprint): Featured Products images were never real.** `home.html` hardcoded every card to `images/placeholder.png` with a `<!-- TODO: Replace with product-specific images when image data is available -->` comment — stale even at the time, since Add Product/ProductImages had already shipped. `get_featured_products()` never called the shared image-attaching helper any other product listing uses. Fixed by calling `product_service.add_primary_images()` (see below) after the query and rendering `product.image_path` instead of the hardcoded path. Products that genuinely have no uploaded images still correctly show the placeholder — this is not a bug, most of the current demo catalog has zero `ProductImages` rows (verified via `SELECT COUNT(*) FROM ProductImages` during this fix).

### Categories Page

`/categories` is a premium, standalone category browsing page — not a variant of the homepage slider. It reuses `get_home_departments()` (`services/customer_service.py`), the same data source as the homepage Featured Categories slider, so category names, product counts, and images stay consistent across both. No new service function or API endpoint was introduced.

Sections, in order:
- Hero (heading, description, category search input)
- Category Grid — large image cards showing department name, product count, and an Explore button

Category search is client-side only (`initCategorySearch()` in `static/js/main.js`): it filters the already-rendered `.category-grid-card` elements by name as the user types, and toggles an empty-state message when nothing matches. No page reload, no new route.

Each card's Explore button links to `/products?department=<Department>` — the same existing product-listing route and query parameter the homepage slider already uses, so no new listing template was needed.

Styling lives in `static/css/categories.css` (new `.categories-page-hero`, `.categories-search`, `.category-grid`, `.category-grid-card` rules), appended alongside the existing homepage slider rules in the same file without modifying them. Grid is mobile-first: 1 column by default, expanding to 2 / 3 / 4 columns at wider breakpoints. Cards use a hover lift (shadow + translateY), an image zoom, and a gradient overlay on hover.

Both the navbar's and footer's "Categories" links now point to `url_for('customer.categories')`.

**Update (Department Image Management sprint) — "Category" deprecated in favor of "Department" as the customer-facing browsing concept**, per explicit user clarification mid-sprint. Renamed everywhere a customer sees the word: navbar link, footer link, this page's `<title>`, `<h1>` ("Shop by Category" → "Shop by Department"), the homepage slider's heading, both pages' search label/placeholder/empty-state text, the Explore button ("Explore" → "Browse", matching the sprint's literal wording), and the Products page empty-state's "Browse Categories" suggestion link. **Deliberately NOT renamed**: the `/categories` URL and the `customer.categories` endpoint name (left as-is to avoid a breaking route/bookmark/SEO change without more explicit instruction), the internal CSS classes (`.category-grid`, `.categories-page-hero`, etc.) and JS (`initCategorySearch()` in `main.js`, keyed off unchanged `#category-search`/`#category-grid`/`#category-empty-state` ids) — all of which are implementation details invisible to a customer, not the thing that was asked to change. **Also NOT touched**: the Products page's separate "Category" filter dropdown (`Catalog.category`, the finer-grained field, distinct from `Catalog.Department`) — the deprecation is about the *browsing/navigation* concept this page and the homepage slider represent, not a mandate to remove the existing, working `category` field filter, which is out of scope here and would be a separate, larger change if ever needed.

#### Navbar Active-Page Highlighting

`templates/components/navbar.html` now sets the `active` class per link by comparing `request.endpoint` against each route's endpoint (e.g. `request.endpoint == 'customer.categories'`), instead of hardcoding `active` on Home. This was a pre-existing gap (previously Home always showed active, regardless of the current page) surfaced while verifying the Categories page's active nav state, and is now correct on every customer page (Home, Products, Categories, Contact). (Compare was mentioned here originally as having no route yet; as of v1.0 Sprint 11 it has no route *and* no nav entry — see Product Comparison above.)

#### Category Image Fallback

`_resolve_category_image()` in `services/customer_service.py` now checks that a mapped category image file actually exists **and is non-empty** before using it; otherwise it falls back to the placeholder. This fixed a real bug found while verifying image fallbacks: `electronics.jpg`, `furniture.jpg`, and `miscellaneous.jpg` under `static/images/categories/` are committed as 0-byte stub files, which the browser can't decode — they rendered as broken images instead of the placeholder. Since `get_home_departments()` is shared, this fix also corrects the homepage Featured Categories slider, which had the same broken images. The underlying stub image files still need to be replaced with real photography; until then, all categories correctly show the placeholder.

**Update — superseded:** `_resolve_category_image()` and the hardcoded `_CATEGORY_IMAGES` dict it read from (only 4 of the catalog's 10 departments, ever) were fully removed and replaced by Department Image Management (see below) — `get_home_departments()` now delegates to `department_service.get_active_department_cards()`, which reads real, employee-uploaded images from the `DepartmentImages` table instead. The 0-byte stub files under `static/images/categories/` are no longer read by any code path; they can be deleted in a future cleanup pass (left alone here since deleting unrelated dead files wasn't this sprint's scope).

### Products Page — Filtering Experience

`/products` uses a single reusable filter form — `templates/customer/products.html`'s `.filter-panel` inside a Bootstrap 5 responsive off-canvas (`offcanvas-lg`) — that renders as a sticky left sidebar at the `lg` breakpoint (≥992px) and collapses into a slide-in drawer (opened via a "Filters" toggle button) below it. The same markup serves both layouts; nothing is duplicated between desktop and mobile.

Each filter (Department, Category, Brand, Availability, Sort By) is a collapsible group (Bootstrap `collapse`, expanded by default) with its native `<select>` unchanged from the prior implementation — no new filter dimensions, no new query parameters, no backend or `services/product_service.py` changes. Sort was moved from the old top-toolbar dropdown into the filter panel as its own group (per the sprint's explicit filter list); it still auto-submits on change via `onchange="this.form.submit()"`, while the other filters require "Apply Filters".

**Note:** the sprint spec listed Department/Brand/Availability/Sort as the filter set; Category was kept as a fifth group since it was already a working filter (existing `filter_options.categories` / `category` query param) — dropping it would have removed functionality that wasn't asked to be removed. Flag if this should instead be trimmed to match the spec exactly.

Active filters (Department, Category, Brand, Availability — not search or sort) render as removable chips above the product grid (e.g. "Furniture ×"). Chip removal URLs and the mobile filter-count badge are computed server-side in `routes/customer.py`'s `_build_active_filter_chips()`, reusing the same `filters` dict and `customer.products` route — no new route or API. Product cards, pagination, and the search bar are unchanged from the prior implementation.

**Implementation gotcha:** Bootstrap 5.3.7's responsive offcanvas only works with the size-scoped class alone (`offcanvas-lg`) on the container; adding the base `.offcanvas` class alongside it (as most examples show) causes the element to stay permanently hidden at all breakpoints, because the unconditional `.offcanvas` rule (visibility:hidden, transform:translateX(-100%)) is not overridden by the `.offcanvas-lg` responsive breakpoint rules in this build. Confirmed by inspecting the actual downloaded CDN stylesheet — the `@media (min-width:992px){.offcanvas-lg{...}}` block never resets `visibility`/`transform`. Use `offcanvas-lg` (or `offcanvas-{sm|md|xl|xxl}`) alone, never combined with plain `offcanvas`, for responsive sidebar/drawer patterns in this codebase.

**Dev note:** `FLASK_DEBUG=False` in `.env` means `TEMPLATES_AUTO_RELOAD` is off and the Werkzeug reloader isn't watching files — template and route edits require restarting the `flask-dev` server to take effect, they will not hot-reload.

### Products Page — Search Experience

`/products`'s search bar (`.search-bar` in `templates/customer/products.html`) was rebuilt visually only — same `GET` form, same `search` query param, same `get_products()`/`_build_product_filters()` LIKE-query backend in `services/product_service.py`. It now has an inset search icon, a larger input, and (when `filters.search` is set) an inline clear (×) link — all pure CSS/Jinja, no JavaScript added.

**Search persistence** was already correct going into this sprint (a side effect of the filter-chip work): every filter form, the sort auto-submit, pagination links, and filter-chip removal links already round-trip the full `filters` dict, including `search`. This sprint didn't need to change that — it was verified across all of those interactions (filters, sort, chip removal, pagination) rather than re-implemented.

**Search highlighting**: `routes/customer.py` registers a Jinja filter, `highlight_search(text, term)` (`@customer_bp.app_template_filter`), applied only in `products.html` to `product.product_name` and `product.brand` — so it only affects the Products page, not Product Details or anywhere else. It does a case-insensitive substring match on the existing `filters.search` term already in the template context — no new query, no DB change. Matches are wrapped in `<mark class="search-highlight">`. Each raw text segment is escaped individually via `markupsafe.escape()` before being reassembled as `Markup`, rather than escaping the whole string first and matching against escaped output — this avoids mismatches when the product text itself contains HTML-special characters (e.g. catalog entries like "Tv & Entertainment Units"). Verified against an XSS payload (`<script>...`) as the search term: Jinja's default autoescaping renders it as inert text everywhere it's echoed back (input value, empty-state heading).

**Clear-search URL**: `routes/customer.py`'s `products()` view computes `clear_search_url = url_for("customer.products", **dict(filters, search=""))` once per request and passes it to the template — reused by both the inline × button and the empty state's "Clear Search" button, so clearing search always preserves every other active filter/sort and resets pagination (no `page` param is ever carried by these links, so it naturally defaults back to page 1).

**Empty state**: replaced the one-line "No products match..." with an icon, a heading (quotes the search term when one was used), a suggestions list (spelling, filters, Categories link, clear search — each shown only when relevant), and action buttons ("Clear Search" / "Clear All Filters", each shown only when applicable). Same `{% for %}...{% else %}` block as before, no new route.

Product cards, pagination, and the filter sidebar/drawer from the previous sprint are unchanged.

### Products Page — Card Polish

**Shared-component constraint:** `.catalog-product-card` and its child classes (`.catalog-product-brand`, `.catalog-product-pricing`, `.catalog-product-card-body`, `.catalog-product-card h2/h3`, the direct-child `img` rule) are reused verbatim by the "Similar Products" section on **both** `customer/product_details.html` and `employee/product_details.html`, and `.catalog-product-brand`/`.catalog-product-pricing` are also used by the main product-info panel on those same pages. Editing those shared rules in place would have visually changed Product Details, which was explicitly out of scope for this sprint. So none of those base declarations were touched — every new/changed rule is scoped under a new additive modifier class, `product-grid-card`, added only to the `<article>` in `products.html`'s catalog loop. Verified in-browser: the Similar Products cards on Product Details still render the old flush `<img>` (no wrapper), no availability badge, and the original (non-uppercase, non-bold) brand typography — confirming zero bleed-through.

**Image presentation:** each card's `<img>` is now wrapped in `.catalog-product-image-wrap` (fixed 208px height, `overflow:hidden`, light gray background) so `.catalog-product-image` can `transform: scale(1.06)` on card hover without the zoomed image escaping the card's rounded corners. `object-fit: contain` was kept (not switched to `cover`/cropping) — deliberate: several catalog photos are furniture/appliance product shots at varying aspect ratios, and cropping risks cutting off part of the product in a showroom context where the full silhouette matters more than filling the frame edge-to-edge. `loading="lazy"` was added for smoother below-the-fold loading (no JS). When `product.image_path` is the shared placeholder (`images/placeholder.png` — same literal string `services/product_service.py`'s `_PLACEHOLDER_IMAGE` already returns), the wrapper gets a `--placeholder` modifier that dims the image slightly (`opacity: .82`) to visually de-emphasize it as "not a real photo" — a template-only check against data already in the `product` dict, no backend change.

**Availability badge:** replaces the old plain-text availability line with a colored pill + dot (`.availability-badge`, green `--in-stock` / amber `--on-request`), driven entirely by the existing two-state `product.availability` string (`"In stock"` / `"Available on request"` from `services/product_service.py`'s `CASE WHEN stock_quantity > 0...` query) — no new field, no third "Limited Stock" state invented, per the sprint's explicit constraint.

**Typography/hierarchy:** reordered to Brand (small, uppercase, bold, letter-spaced) → Product Name → Department/Category meta → Availability badge → "Contact for Pricing" → View Details button, so the badge (more actionable for a showroom than the boilerplate pricing note) reads before it. The CTA button gained a trailing arrow icon and a subtle box-shadow on card hover; its Bootstrap `.btn-primary` class and click behavior (same `href` to `customer.product_details`) are unchanged.

**Equal card heights** continue to work exactly as before (Bootstrap's `.row` flex + `.h-100` on the card + `margin-top: auto` on the button) — verified in-browser that a 4-card row with mismatched brand/name lengths still renders identical card heights.

### Products Page — Pagination & Grid Polish

**Results summary**: the toolbar's product count was replaced with a range-aware summary — "Showing 25–48 of 314 products" when there's more than one page, or "Showing N products" when everything fits on one page (avoids a redundant "1–7 of 7"). `range_start`/`range_end` are computed in `routes/customer.py`'s `products()` view as pure arithmetic from values already there (`page`, `per_page`, `total_products`) — no new query.

**Pagination controls**: restyled as individually-rounded pill buttons with a gap (overriding Bootstrap's default joined-border pagination look), themed to the site's `#1E4FA3` blue for the active page, all scoped under the existing `.product-pagination` wrapper — this page is the only place in the customer site using Bootstrap's `.pagination`/`.page-item`/`.page-link` classes (the employee portal's pagination at `templates/employee/products.html` is unrelated hand-rolled markup with its own inline styles, not Bootstrap pagination, so there was no shared-component risk here, unlike the card-polish sprint). Previous/Next gained chevron icons; their text label is hidden below the `sm` breakpoint (`d-none d-sm-inline`) so they collapse to icon-only touch targets on phones without wrapping. Touch targets are 42px (44px under 576px).

**Accessibility**: the active page link gets `aria-current="page"`; disabled Previous/Next links get `aria-disabled="true" tabindex="-1"` (their `href` is left exactly as the existing clamped `url_for(...)` value — only the reachability was fixed, not the URL) so a keyboard user can no longer Tab onto and activate a link that Bootstrap only *visually* disables via `pointer-events: none` (which doesn't block keyboard activation on its own). Verified: 6 of the 7 pagination links are keyboard-focusable on page 1 (the disabled Previous is correctly excluded).

**Scroll-to-grid anchor**: pagination links append a `#product-grid` fragment (id placed on `.product-list-toolbar`, with `scroll-margin-top: 100px` so the sticky navbar doesn't cover it) so clicking a page number lands the user back at the results toolbar instead of the very top of the page. Pure HTML fragment + CSS, no JavaScript. Only pagination links carry the fragment — normal navigation to `/products` (navbar, homepage, category cards) is unaffected. Fragments aren't sent to the server, so this doesn't change the server-visible URL/query contract.

**Out-of-range pages**: `?page=999` (or `?page=abc`, `?page=-5`) needed no backend changes — the existing `page = min(max(requested_page, 1), total_pages)` clamp in `products()` already handles all of these gracefully (Werkzeug's `type=int` on `request.args.get` also already silently falls back to the default on non-numeric input). Verified in-browser: `?page=999&department=Furniture` (only 4 valid pages) renders page 4 with a correct results summary and active pagination state, no broken layout.

No changes to `services/product_service.py`, product cards, filters, or search this sprint.

### Product Details Page — Premium Showroom Experience

`templates/customer/product_details.html` was restyled to read as a showroom hero (Brand → Name → Meta → Availability → Pricing note → Model → CTA, then Specifications, then Similar Products) instead of a flat stack of lines. No route or service changes — same `get_product()`/`get_related_products()` data, same `customer.product_enquiry` CTA destination.

**Availability badge**: the plain-text `.product-detail-availability` line was replaced with the same `.availability-badge`/`--in-stock`/`--on-request` markup introduced on Product Cards, for visual consistency across the site. Only the main hero panel changed — the Similar Products cards on this page were left untouched (still `.catalog-product-card`, no badge), per the sprint's explicit "review spacing only, do not redesign the shared cards" constraint.

**Specifications**: `.specifications-list` (inside `.product-details-page` only) is now a two-column CSS grid at `≥768px`, collapsing to one column below that — pure CSS, no template/query changes. `.product-facts` (the Model row) and the employee portal's identical `.specifications-list` markup are untouched, since the two-column rule is scoped under the customer-only `.product-details-page` ancestor.

**No Description field**: the `Catalog` table has no description column (verified against `database/schema/001_create_catalog.sql`), so the "Description" step in the requested scan order was intentionally skipped rather than fabricated. Flag if a future schema change should add one.

**Component isolation**: `product_details.html` shares several CSS classes with `templates/employee/product_details.html` (`.product-main-image`, `.product-gallery`, `.product-facts`, `.specifications-section`, `.related-products-section`, `.catalog-product-card`, `.back-link`) and, less obviously, with `templates/customer/enquiry_form.html` and `enquiry_success.html` (both also wrap their content in `.product-details-page`). Every new rule was scoped to avoid touching either: page-unique elements (main image, gallery, spec grid, section spacing) are scoped under the customer-only `.product-details-page` ancestor; elements that recur elsewhere on the *same* page (hero brand/pricing text, which also appears in this page's own Similar Products cards) are scoped under two new wrapper classes, `.product-hero-media` and `.product-hero-info`, added only around the hero columns; and the back-link (which also exists on `enquiry_form.html`, nested in the same `.product-details-page` wrapper) got its own dedicated `.pd-back-link` class rather than relying on `.product-details-page .back-link`, which would have leaked a margin change onto the enquiry page. Verified in-browser: `enquiry_form.html`'s back-link has no `pd-back-link` class and 0px margin, confirming zero bleed.

**Image gallery**: the thumbnail row is skipped entirely when a product has only its one placeholder image (`{% if product.images|length > 1 %}`) — previously it rendered a duplicate thumbnail identical to the main image. Thumbnails remain non-interactive (no click-to-swap) — that behavior is deliberately deferred to the separate "Product Image Gallery" roadmap item, not part of this sprint. The gallery row also gained `overflow-x: auto` (scoped to `.product-details-page`) so it won't overflow once products have multiple images; not yet exercised by real data — no product in the current catalog has more than one image.

**Placeholder image treatment**: the main image now gets the same `--placeholder` opacity dimming (0.82) introduced for Product Cards, plus corrected alt text ("Image not available" instead of the product name) when `product.images[0].is_placeholder` is true, and a `#F5F7FA` background (matching the card image wrap) instead of plain white.

**CTA**: the existing "Send Enquiry" button (same href, same text) was wrapped in `.product-hero-cta` with a top border and extra spacing to read as a distinct action area, and goes full-width on mobile. No new buttons were introduced.

Regression tested: Homepage, Categories, Products (search + pagination + filters), Product Details (products with/without specifications, with/without real images), Enquiry Form/Success pages, Employee Portal's shared CSS classes confirmed unaffected by grep + computed-style checks, mobile/tablet/desktop viewports, no console or server errors.

### Product Details Page — Image Gallery Experience

Thumbnail click-to-swap was implemented on `templates/customer/product_details.html`, completing the "Product Image Gallery" roadmap item. This is customer-only — `templates/employee/product_details.html` was intentionally left untouched (see below).

**Markup**: each gallery thumbnail is now a `<button type="button" class="product-gallery-thumb">` wrapping the existing thumbnail `<img>`, instead of a bare `<img>`. The button carries `data-image-src`, `data-image-alt`, and `data-is-placeholder` (mirroring the same placeholder-alt logic already used for the hero image), plus an `aria-label` ("View image N of TOTAL"). The inner `<img>` gets an empty `alt` since the button's `aria-label` already announces it — this avoids double-announcing the same information to screen readers. The hero `<img>` gained `id="product-hero-image"` as the swap target. The `{% if product.images|length > 1 %}` guard around the whole gallery strip (from the previous sprint) is unchanged, so placeholder-only and single-image products still show no thumbnail strip at all.

**Behavior**: `initProductGallery()` in `static/js/main.js` (added to the `DOMContentLoaded` init list alongside `initFeaturedCategoriesSliders()` / `initCategorySearch()`, following the same pattern) wires a click listener per thumbnail. On click: active state moves to the clicked thumbnail (`is-active` class + `aria-current="true"`, removed from the rest), the hero image briefly fades out via a CSS class, then after 150ms its `src`/`alt`/placeholder-dimming class are swapped and the fade class is removed. Because native `<button>` elements are used (not `<img>` or `<div>` with manual `tabindex`/`keydown` handling), Enter/Space activation and Tab-focusability are guaranteed by the browser for free — no custom keyboard code was written, per the "lightest solution possible" constraint.

**Styling**: new rules are `.product-gallery-thumb` (button reset: no border/background/padding, `cursor: pointer`), `.product-gallery-thumb.is-active` (blue box-shadow ring + `scale(1.05)`), `.product-gallery-thumb:hover:not(.is-active)` (neutral gray ring), and `.product-gallery-thumb:focus-visible` (blue outline) — all new classes, so the pre-existing `.product-gallery img` sizing/border rule (shared with the Employee Portal) still applies unchanged to the thumbnail images themselves. The hero's fade transition (`.product-details-page .product-main-image { transition: opacity 150ms ease }` / `.is-fading { opacity: 0 }`) is scoped under `.product-details-page`, so the Employee Portal's own `.product-main-image` (no gallery interactivity there) is unaffected.

**Component isolation**: confirmed via grep that `product-gallery-thumb` and `product-hero-image` appear only in `templates/customer/product_details.html` — the Employee Portal's product details page (which has its own image-management UI: per-thumbnail delete buttons, no click-to-swap) was not modified. Employee-side thumbnail swap was explicitly out of scope for this sprint.

**Out of scope, deliberately not built**: lightbox, fullscreen, zoom, swipe/pinch gestures, videos, 360° viewer, image downloads — per the sprint's constraints.

Regression tested against a real 4-image product: hero swap, active-thumbnail state, mobile (375px, thumbnails fit on one row, no overflow), tablet (768px), desktop, placeholder-only product, single-image product, Homepage, Categories, Products (search + filters + sort + pagination combined), Enquiry form (back-link margin isolation still holds), Employee Portal shared classes (confirmed via grep, no bleed-through). No console or server errors.

**Tooling note**: keyboard Enter/Space activation was verified structurally (native `<button>` semantics guarantee this in any real browser) rather than via the automated browser tool's synthetic key dispatch, which was confirmed unable to trigger click activation even on an unrelated pre-existing Bootstrap button (the navbar toggler) — a tool limitation, not a product defect.

### Customer Experience Audit — Sitewide Consistency Pass

A holistic UX audit across the full customer journey (Homepage → Categories → Products → Product Details → Enquiry) found and fixed four cross-page inconsistencies, plus a documented-but-deferred button-styling review. No new routes, services, or SQL — every fix reuses templates/CSS/data that already existed.

**Navbar search is now wired to the real Products search.** `templates/components/searchbar.html` previously posted to `action="#"` and did nothing on any page. It now submits `GET` to `customer.products` reusing the existing `search` query parameter — identical to the Products page's own search form, no new route/service/backend logic. It also now reuses the same `.search-bar`/`.search-bar-field`/`.search-bar-icon`/`.search-bar-input`/`.search-bar-submit` classes as the Products page's own search form, so the navbar search looks and behaves identically to it everywhere. `navbar.css` keeps only a `.navbar-search-bar` width rule (320px desktop / 100% below 992px) — no icon/height/padding/radius/focus CSS is duplicated.

**New shared component stylesheet: `static/css/components/search.css`.** The `.search-bar*` rules (input, icon, clear button, submit button — the whole reusable search widget) were extracted out of `products.css` into this new file, which is loaded globally in `templates/layout/base.html` alongside `base.css`/`navbar.css`/`footer.css`. This was an explicit architectural cleanup: the navbar renders on every page, so it must not depend on a page-specific stylesheet like `products.css` for a component it uses sitewide. `.search-highlight` (the `<mark>` styling for matched search terms in product listings) stayed in `products.css` — it's a Products-page search-*results* concern, not part of the shared input widget. **Convention going forward:** `static/css/components/` is where sitewide-reusable UI pieces belong (loaded globally from `base.html`); `products.css` goes back to holding only Products/Product Details/Enquiry/Contact-page-specific styling and is loaded per-page via each template's `page_css` block — including `home.html`, which now links it directly (not globally) purely to reuse `.availability-badge`/`.catalog-product-pricing` for Featured Products, the same way Contact/Enquiry already reused it for their own styling.

**Homepage Featured Products cards** (`templates/customer/home.html`, `static/css/home.css`) reuse the `.availability-badge` component (green in-stock / amber on-request) and the `.catalog-product-pricing` class for "Contact for Pricing," replacing two `<p>` tags that both carried the same `.product-availability` class — a real bug where `home.css` defined that class twice with different styles, so the cascade made the pricing note and the actual stock status render identically (both blue/bold/1.2rem), impossible to tell apart. `.product-brand` was also updated to the same uppercase/bold/letter-spaced treatment already used for the brand line on Products cards and Product Details, for typographic consistency. Card layout/image handling was not touched (still the homepage's own placeholder image, per the existing TODO — no backend/data change).

**Similar Products cards on Product Details** (`templates/customer/product_details.html`) previously hardcoded `Available on Request` for every related product regardless of actual stock, and had no availability badge. Confirmed `get_related_products()` already returns real `availability` data, so this was template-only: added the same `.availability-badge` markup used elsewhere and corrected the pricing line to the sitewide "Contact for Pricing" wording. A small scoped rule, `.related-products-section .availability-badge { margin-bottom: 12px; }`, was added to `products.css` for spacing — confirmed via grep that the Employee Portal (which shares `.catalog-product-card`/`.related-products-section`) never uses `.availability-badge`, so this cannot bleed into the employee product details page.

**Category slider arrows** (`.slider-arrow` in `categories.css`) gained a `:focus-visible` outline matching the same pattern already used on pagination links, the search-clear button, and gallery thumbnails (`outline: 3px solid #1E4FA3; outline-offset: 2px;`) — closes a keyboard-accessibility gap where this was the only circular icon-button in the codebase without one.

**Compare is temporarily removed from customer navigation** (navbar and footer) rather than left as a dead `href="#"` link. The `/compare` route itself is untouched (still returns its placeholder response) — only the two nav entries pointing to it were removed, each replaced with an HTML comment noting it's deferred to v0.9. Reversing this when Compare ships is a two-line change.

> **Superseded (v1.0 Sprint 11, RC-3):** the `/compare` route and both placeholder nav comments were subsequently deleted outright — a placeholder page reachable at a public URL contradicts this project's own "do not commit placeholder pages" testing policy. `/compare` now returns the branded 404. Nothing remains to reverse; building Compare means adding the route and nav entries from scratch.

**Button consistency review (documented, not changed):** searched for duplicated primary-button CSS across the customer site. Nearly all buttons already reuse plain Bootstrap `btn-primary`/`btn-outline-primary` with no custom per-instance styling (Enquiry/Contact submit buttons, Product Details CTAs, empty-state actions). The few custom treatments found — `.category-slide-body .btn` (Homepage slider "Explore") vs. `.category-grid-card-body .btn` (Categories page "Explore", which has an icon hover-translate micro-interaction the slider version lacks) — style the same conceptual action differently, but consolidating them would mean editing CSS shared by two already-shipped, previously-approved sections outside this pass's scope, for a cosmetic micro-interaction difference. Left unchanged per the audit's own risk rule ("if consolidation would introduce risk, leave unchanged and document"). Also noted: `.hero-buttons` in `home.css` is unused dead CSS (`hero.html` has no buttons in the hero itself; the homepage's buttons live in `quick_actions.html`) — not a duplication case, just unused code, left alone as out of scope for this pass.

## Employee Portal

✓ Employee Login
✓ Session Management
✓ Logout
✓ Protected Routes
✓ RBAC (see Architecture & Conventions)
✓ Employee Dashboard
✓ Employee Enquiries (read-only)
✓ Employee Customers (read-only, derived from Enquiries)
✓ Invoice Generator Integration Bridge (launch-only, see Employee Invoice Generator Bridge)
✓ Product Listing (search, filters, pagination)
✓ Product Details
✓ Add Product
✓ Upload Product Images
✓ Edit Product
✓ Replace Product Images
✓ Delete Product Images (Admin)
✓ Deactivate / Restore Product (Admin) — soft delete, see Product Deactivation (Soft Delete); replaces the old hard Delete Product (v1.0 Sprint 7)
✓ Inventory Summary (read-only, v1.0 Sprint 1, see Employee Inventory Summary Module)
✓ Inventory Transactions — Stock In / Stock Out / Adjustment (v1.0 Sprint 5.1, see Employee Inventory Summary Module)
✓ Departments — Department Image Management (see Department Image Management)

This completes the Employee Product Management lifecycle: Add, Edit, Replace/Delete Images, and Deactivate/Restore Product all exist and share the same transaction and image-handling infrastructure (see Write Operation Pattern).

### Add Product

A product must never exist without an image.

Workflow: Create Product → Generate ProductID → Upload Minimum One Image → Save

Validation: Minimum Images 1, Maximum Images 10

### Edit Product

Workflow: Open Product Details → Click Edit Product (Employee or Admin) → Edit product fields and specifications → Replace or add images → Save → Return to Product Details

Routes: `GET/POST /employee/products/<id>/edit`

Reuses `product_form.html` (Add and Edit share one template), and `validate_product_form()` / `validate_specifications()` unchanged from Add Product. See Write Operation Pattern for `update_product()`'s transaction handling and its file-cleanup refinement for replaced images.

Specifications are fully replaced on every save (existing rows deleted, submitted rows re-inserted) rather than diffed row-by-row, since spec rows have no stable identity in the form.

**Entry points (v0.9 Milestone 5):** Edit was previously only reachable from Product Details or a direct URL. The Products list (`templates/employee/products.html`) now also has an "Edit" `.action-link` next to "View" on every row, linking to the same `employee.edit_product` route — no new route, no new backend logic, purely an additional entry point using the page's existing action-link styling. `product_form.html` also gained an explicit "Cancel" button (`btn-outline-secondary`, next to Save Changes/Create Product) that returns to Product Details when editing or the Products list when adding — previously the only way back was the "Back to..." link at the top of the page. Both Add and Edit already shared 100% of their validation, image-handling, and transaction logic before this milestone (see Write Operation Pattern) — this sprint found nothing left to extract at the service layer, only these two UI entry-point gaps.

**Note:** as of this milestone, Delete Product and Delete Product Image (Admin-only, see below) already exist and are unaffected by this sprint — Product Management (Add/Edit/Delete/Image management) is now a complete lifecycle end-to-end, not a future dependency.

### Product Form UX & Validation (v1.0 Sprint 4)

**Phase 3 binding review (done first, per the sprint's own instruction):** before making any UX changes, the reported "Department field displays an incorrect value" bug was investigated exhaustively — `get_product_for_edit()`'s SQL alias (`Department AS department`), the route's `form_data` dict, and the rendered `<input value="...">` were all compared against the raw `Catalog.Department` column for **all 315 products** via an automated end-to-end check (real DB value vs. actual rendered HTML). Zero mismatches were found. **No binding bug exists in the current code** — Department, Category, Brand, Model, and Stock Quantity all bind correctly on Edit. This is recorded here rather than silently skipped so a future reader doesn't re-open a non-issue; if the symptom recurs, suspect a stale `flask-dev` process first (see the recurring `FLASK_DEBUG=False`/no-autoreload dev note elsewhere in this doc) before assuming a code regression.

**Searchable Department/Category dropdowns (Phase 1).** Both fields changed from a free-text `<input list="...">` (HTML `<datalist>`) to a custom combobox: the same `.form-control` input, plus a Bootstrap `.list-group` suggestion menu that appears on focus/typing, filters as-you-type, and supports Arrow/Enter/Escape keyboard navigation. **Deliberately still allows free text** (not a locked `<select>`) — the datalist it replaces already allowed typing a brand-new department/category, and the catalog's 152-category taxonomy is clearly still growing organically; locking the field to a fixed list would have silently removed that capability, which the sprint brief never asked for. "Searchable dropdown" here means better UX (filtering, keyboard nav, cascading) layered on the same open-text semantics, not a hard constraint.

**Cascading filter**: `services/product_service.py:_get_department_category_map()` (called from `get_product_filters()`, whose existing `departments`/`categories`/`brands` keys are unchanged — this is purely an additive `department_category_map` key, since `get_product_filters()` is also shared by the customer Products page filter via `routes/customer.py`) groups categories by department in one query. The whole map is embedded as JSON in `product_form.html` and filtered client-side in JS — no AJAX endpoint, no per-keystroke server round-trip. Changing Department clears whatever Category was previously typed, since it's very unlikely to still apply.

**Live duplicate Product Name validation (Phase 2).** *Superseded (post-v1.1.0, unreleased): the blocking check is now name + brand + model — `find_duplicate_product()` / `product_identity()` — because each Catalog row is one model and names are legitimately shared across models; `find_similar_product()` and `find_duplicate_product_name()` no longer exist. See "Invoice Generator Module (Merge)" → "Pricing and form improvements". Original Sprint 4 notes kept below for history.* Two distinct duplicate checks now exist and must not be confused:
- `find_similar_product()` (pre-existing) compares name+brand+model together and only produces a **soft warning** flash message after saving — unchanged.
- `find_duplicate_product_name()` / `get_all_product_names()` (new) compare product name **alone**, case-insensitively with whitespace collapsed (multiple internal spaces included), and **block the save** with an error under the Product Name field. Add blocks any match; Edit passes `exclude_id=product_id` so keeping the current name is explicitly allowed, while renaming to another existing product's name is blocked. Both the client-side live check (an inline `<script>` in `product_form.html`, using the same `existing_product_names` list — normalisation logic duplicated intentionally in JS since it must run without a round-trip) and the server-side check share one `get_all_product_names()` query, so they can never disagree about what "duplicate" means. **The server-side check is authoritative** — verified by testing all three cases end-to-end (Add duplicate blocked, Edit-keep-own-name allowed, Edit-rename-to-existing blocked) via direct POST requests bypassing the client-side JS entirely.

**Form polish (Phase 4).** `autofocus` on Product Name; a red `<span class="text-danger">*</span>` on every truly-required label (Product Name, Department, Category, and Product Images — but only in Add mode, since Edit doesn't require a new image upload); Save is disabled whenever `form.checkValidity()` fails or the live duplicate check fails, and again on submit (with a Bootstrap `spinner-border-sm` + "Saving..." text) to block double-submission. `novalidate` stays on the `<form>` (suppresses the browser's own validation popups in favor of the existing Bootstrap `.invalid-feedback` styling) but native HTML5 constraint validation still runs via `checkValidity()` — if JS fails to load, the button simply never disables and the pre-existing server-side validation remains the real backstop, per progressive enhancement.

**No shared JS file was introduced** — the combobox/duplicate-check/button-state logic lives in one inline `<script>` at the bottom of `product_form.html`'s content block, following this codebase's established "each page keeps its own styles/logic inline" convention (previously CSS-only; this is the first employee page to extend that convention to page-specific JS). Reuse this pattern (inline `<script>` in the owning template, not a new shared file) for any future page-specific interactive behavior that isn't reusable elsewhere.

### Product Image Management

Employee can:
- Add new images to an existing product
- Replace an existing image (same slot, new file)

Admin can additionally:
- Delete an individual product image

A product's last remaining image cannot be deleted (server-enforced in `services/product_service.py:delete_product_image`), matching the rule that a product must never exist without an image.

Routes: `POST /employee/products/<id>/images/<image_id>/delete` (Admin only)

Image validation, storage, and deletion all go through `services/image_service.py` — no upload or filesystem logic is duplicated elsewhere.

### Product Deactivation (Soft Delete)

**Update (v1.0 Sprint 7 — Product Lifecycle Management): implemented, permanently superseding the hard-delete behavior this section originally described.** Deactivating (and restoring) a product is Admin only. Employees never see the Deactivate/Restore controls and are refused with 403 if either route is called directly.

Workflow: Product Details or the Products list (Admin) → Click Deactivate (reason-aware confirmation, with a non-blocking stock warning if `stock_quantity > 0`) → `UPDATE Catalog SET IsActive=0, DeletedAt=NOW(), DeletedBy=<EmployeeID>` → Redirect. Restore is the inverse (`IsActive=1`, both audit columns cleared) and needs only a plain confirmation.

Routes: `POST /employee/products/<id>/delete` (Admin only — URL kept from the original hard-delete route so no existing link/bookmark breaks; the view function itself was renamed to `deactivate_product`) and the new `POST /employee/products/<id>/restore` (Admin only).

Confirmation is still a plain browser `confirm()` dialog — the same lightweight pattern already used for Delete Product Image, no new UI component was introduced — but its wording is now reason-aware ("Deactivate this product? It will be hidden from customers but preserved for inventory history and invoices. Existing records will not be deleted.") rather than the old destructive-sounding "Delete this product permanently?".

**Nothing is deleted from disk or from any table anymore.** `ProductDetails`, `ProductImages`, `StockHistory`, and `Enquiries` rows referencing a deactivated product are all left exactly as they were — this is the entire point of the change. See "Sprint 7 — Product Lifecycle Management" below for the full implementation detail (schema, service-layer defaults, customer-site filtering, and the Inventory Transactions block on inactive products).

No hard `DELETE` should be introduced anywhere else in this codebase — this was the last one.

### Employee Dashboard — Command Center

The dashboard (`templates/employee/dashboard.html`, `routes/employee.py:dashboard()`) was restructured into three sections — Welcome Card, Statistics, Quick Actions — without touching `employee_nav.html` or any other employee page. Grep-confirmed the dashboard's CSS classes (`.dashboard-header`, `.dashboard-card`, `.coming-soon`, etc.) are used only in this one template, so all styling was edited in place rather than isolated behind new modifier classes.

**Welcome Card**: greeting ("Good morning/afternoon/evening") and the formatted current date are computed server-side in `dashboard()` from `datetime.now()` — no JavaScript, no new dependency. Designation/role and username were already in the session and template context.

**Statistics**: Products reuses the existing `get_product_count({})` (`services/product_service.py`, already used by the Products list page) for a real catalog count — no new query. Customers and Enquiries show "Coming Soon" and Invoice Generator shows "Available Soon" since none of those modules exist yet; no numbers are fabricated.

**Quick Actions**: five cards — View Products, Add Product, View Enquiries, Customers (all link to existing routes), plus Invoice Generator, which is a static, non-link, visually "disabled" card (`.dashboard-card.is-disabled`) since no Invoice Generator route exists in this app (it remains a separate future project per Future Roadmap). Enquiries/Customers keep a "Coming Soon" badge since those routes currently render only a placeholder message, not the real module.

No new routes, no schema changes, no auth changes. `coming_soon_message` branch (used by the placeholder `/employee/enquiries` and `/employee/customers` routes) is untouched.

#### Dashboard Polish (Milestone 2)

**"Pending module" convention**: any Quick Action card whose underlying module isn't built yet gets `.is-pending`, which mutes the icon, title, and description color (not just the "Coming Soon" badge), so unavailable actions read as visually secondary at a glance. `.is-disabled` is layered on top only for cards with no real route (currently just Invoice Generator) to drop the pointer cursor/hover lift, since it's a plain `<div>`, not an `<a>`. **When Enquiries or Customers gets built in a future milestone, remove `is-pending` from that card** (and update its stat card out of "Coming Soon") — that's the intended flip point for this convention.

**Equal card heights**: `.dashboard-card` is now a flex column (`height: 100%`, so it fills its stretched CSS Grid row) with a reserved min-height on the title and a 2-line `-webkit-line-clamp` on the description, and `margin-top: auto` on the optional `.coming-soon` badge. This keeps all Quick Action cards the same height/alignment regardless of whether a card has a badge — reuse this pattern for any future card grid on this page instead of relying on padding alone.

**Role badge**: `.role-badge` still displays the real `designation` (falling back to `role`) — no designation-to-category mapping was invented, since collapsing real job titles (e.g. "Warehouse Staff") into a fixed Manager/Sales/Admin enum would fabricate data not backed by `Employees.Designation`. Instead it was restyled as a pill, with a `role-badge-admin` accent variant driven by the session's authoritative `Role` (Employee/Admin) — the one designation-adjacent field RBAC already treats as ground truth.

**System Status panel**: `db_connected`/`catalog_loaded` in `dashboard()` are set `True` directly after `get_product_count()` returns — no new health-check query. Reaching that line already proves the DB call succeeded, so this is a free-standing implication of an existing call, not fabricated status. If a real health-check becomes necessary later, replace this inline logic rather than assuming it already checks anything beyond that one query.

**Recent Enquiries empty state**: intentionally static markup ("No enquiries available yet...") — does not query the `Enquiries` table. Wiring it to real data is Enquiry Management (v0.9.5), out of scope here. **Update (Milestone 3):** the Overview stat and Quick Actions card below now DO show real data (see Employee Enquiries Module) — only this Operations panel remains static. This is a known, flagged inconsistency (the dashboard can show "14" in Overview while this panel still says "No enquiries available yet"); reconciling it is deferred to a future milestone rather than done as an unscoped fix here. **Update (v1.0 Sprint 2 — Inventory Management Foundation):** resolved. See "Recent Enquiries wiring" under Employee Inventory Summary Module below — this panel now shows the 5 most recent enquiries, closing the inconsistency described above.

### Employee Enquiries Module

Foundation (read-only) employee-facing view of the `Enquiries` table, replacing the `/employee/enquiries` placeholder that used to render `dashboard.html`'s `coming_soon_message` branch. **Update (Milestone 5):** `employee.customers()` was later rewired the same way — see Employee Customers Module below. Neither route uses the `coming_soon_message` branch anymore.

**Database**: no schema changes. `Enquiries` (`database/schema/005_create_enquiries.sql`) already existed and was already being written to by the customer site's product-enquiry and Contact forms (`services/enquiry_service.py:create_enquiry()`, used by `routes/customer.py`). This module only adds read queries.

**Service layer**: `get_enquiries(filters, page, per_page)` and `get_enquiry_count(filters)` were added to `services/enquiry_service.py`, mirroring `product_service.py`'s `get_products()`/`get_product_count()` pattern exactly (same `_build_*_filters()` helper shape, same `fetch_all`/`fetch_one` reuse from `database/db.py`). `get_enquiries()` `LEFT JOIN`s `Catalog` to resolve `ProductID` to a product name for display (`ProductID` is nullable — general Contact-form enquiries have none, shown as "General Enquiry"). Search matches Customer Name, Email, Phone, or the joined product name.

**Route/template**: `routes/employee.py:enquiries()` follows the exact same pagination shape as `products()` (`per_page = 20`, `start_page`/`end_page` window, clamped `page`). `templates/employee/enquiries.html` is a new, self-contained page (own `page_css` block, own scoped class names — `.enquiries-table`, not `.products-table`) that structurally follows `products.html`'s list-page pattern (search bar → table → pagination → empty state), while reusing the Dashboard's *visual language*: card shadows/radii, the pill-badge convention, and the Operations panel's exact `.empty-state` CSS, copied in per the sprint's explicit instruction to reuse it (each employee page keeps its own inline styles — no shared CSS file was introduced, consistent with how `dashboard.html`/`products.html` already do this independently).

**Dashboard integration**: `dashboard()` now also calls `get_enquiry_count({})` and passes `enquiry_count` to the template. The Overview stat card shows the real number instead of "Coming Soon", and the "View Enquiries" Quick Action card lost its `is-pending`/`.coming-soon` treatment — it now looks and behaves exactly like "View Products"/"Add Product". (The Customers stat/card were still pending at the time this module shipped; see Employee Customers Module for when that changed.)

#### UI Polish (Milestone 4)

**Detail view is now a read-only Bootstrap modal, not `<details>`.** Each row's "View Details" is a `.btn.btn-primary.btn-sm` (the same primary-button convention already used elsewhere in the portal, e.g. Add Product) that opens `#enquiryModal{{ EnquiryID }}` — one modal per row, rendered in its own loop right after the table (not nested inside `<td>`, to keep the table markup simple and avoid any interaction between the table's `overflow-x: auto` scroll container and the modal). **This is the first Bootstrap modal used anywhere in the app** — it works because `bootstrap.bundle.min.js` is already loaded globally in `layout/base.html`; no new script was added. The modal is strictly read-only: header + a `<dl>` of Customer Name/Phone/Email/Product/Date/Status/Message + a single Close button in the footer — no edit, status-update, or delete controls, matching the module's read-only scope.

**Status badge palette expanded for future values.** `.status-badge` now has distinct styles for `status-pending` (amber), `status-in-progress` (blue), `status-resolved` (green), `status-closed` (gray), and `status-other` (neutral fallback) — only `status-pending` can appear today since nothing writes any other value to `Enquiries.Status` yet, but the CSS and the Jinja `status_class` selection logic (duplicated identically in the table row and the modal, both driven by the same `Status` string) already handle `Resolved`/`Closed`/`In Progress` so a future status-update feature can start writing those values without touching this page's CSS.

**Convention for future employee list pages needing a read-only detail view**: reuse this per-row-modal pattern (loop after the table, `id="{{ prefix }}{{ row.PrimaryKey }}"`, `<dl>` body, Close-only footer) rather than inventing a new disclosure mechanism.

### Employee Customers Module

Foundation (read-only) employee-facing customer list, replacing the `/employee/customers` placeholder the same way Milestone 3 replaced Enquiries.

**Data source — deliberately not the `Customers` table.** A `Customers` table exists in schema (`database/schema/004_create_customers.sql`: `CustomerID, Name, Phone, Email, Address, CreatedDate`), but a full-codebase grep confirmed **nothing writes to it** — no route, form, or service creates a row there. It is dead schema. Real, existing customer data lives entirely in `Enquiries` (`CustomerName`, `Phone`, `Email` on every row — both `Phone` and `Email` are mandatory per `enquiry_service.py:validate_enquiry()`). This module derives customers by grouping `Enquiries` by `Email`, not by querying `Customers`. **If a future milestone starts actually writing to the `Customers` table** (e.g. a real signup/account flow), this module should be revisited to read from it instead — grouping by `Email` was a deliberate stand-in for a data source that doesn't exist yet, not a permanent architectural choice.

**Service layer** (`services/enquiry_service.py`, alongside the Enquiries functions — kept in the same file since the underlying data is Enquiries, not a separate concern): `get_customers(filters, page, per_page)` and `get_customer_count(filters)` treat one distinct `Email` as one customer. For each `Email`, the representative row (`CustomerName`, `Phone`) is the row with that email's `MAX(EnquiryDate)` — joined back via `agg.LastEnquiryDate = e.EnquiryDate` rather than a window function, to stay consistent with the rest of the codebase's plain-SQL style. This was verified against real data where the same person submitted under two different names ("Srikar" then later "Ravi", same email/phone): the customer correctly shows as one row using the more recent name. **Known edge case, intentionally unhandled**: if the same email has two enquiries with the exact same `EnquiryDate` to the second, both would match the join and the customer could appear twice; considered acceptable given realistic submission timing and the read-only, low-traffic nature of this admin page — flag if this becomes a real problem.

**Search scope**: matches the representative (most recent) row's `CustomerName`/`Phone`/`Email` only, not every historical name/enquiry a customer ever used. In the "Srikar"/"Ravi" example above, searching "Ravi" matches the *other* still-separate "Ravi Kumar" customer but not "Srikar" (whose older enquiry happened to use "Ravi" as the name) — a deliberate simplification over re-deriving from full history on every search, consistent with keeping this a small read-only page rather than a bigger reporting feature.

**Recent Products / Recent Messages (customer detail modal)**: `_add_recent_enquiries()` fetches all matching enquiries for the current page's customers in **one batched query** (`WHERE Email IN (...)`, same `IN (placeholders)` pattern as `product_service.py:_add_primary_images()`), then slices the newest 5 per customer in Python — not N+1 per-row queries, and not a SQL "top N per group" query, matching the codebase's existing preference for simple SQL plus a small Python grouping step.

**Template**: `templates/employee/customers.html` follows the same structural/visual pattern as `enquiries.html` exactly (search bar → table → per-row Bootstrap modal → pagination → empty state, all in an inline `page_css` block with page-scoped class names). The customer modal's `id` is keyed by `loop.index` (not a `CustomerID`, since none exists) rather than `Email`, since raw emails aren't safe to embed directly as HTML `id` attribute values.

**Dashboard integration**: `dashboard()` now also calls `get_customer_count({})` and passes `customer_count`. The Overview stat card shows the real distinct-customer count instead of "Coming Soon", and the "Customers" Quick Action card lost its `is-pending`/`.coming-soon` treatment — it now behaves exactly like the other fully-active cards.

**Future extension points**: `Customers.Address` (unused, since the page is Enquiries-derived and Enquiries has no address field) and any real `Customers` table usage are natural follow-ups if a genuine customer-accounts feature is ever built. No customer status was introduced, per this sprint's explicit constraint.

**Future extension points**: the table has plain `<th>` columns (Customer, Product, Date, Status, Actions) with no colspan/rowspan tricks, so future columns (Priority, Assigned Employee, Last Updated) can be appended without restructuring. `Status` currently only ever contains `'Pending'` (no UI writes to it yet — this module is read-only); `.status-badge`'s color mapping already handles `Resolved`/`Closed` and an "other" fallback so a future status-update feature can start writing new values without any CSS changes here.

### Invoice Generator Module (Merge)

Supersedes the "Employee Invoice Generator Bridge" section immediately below, which is kept only as a record of the decision this merge reverses.

**What changed**: the standalone Receipt Generator project (a separate Flask app, own `app.py`/`passenger_wsgi.py`/DB connection, sharing only the `Catalog` table) has been folded into this application as `routes/receipts.py`. It is no longer deployed separately, has no auth of its own, and is no longer linked to from an external URL — the Employee Portal's `/employee/invoices` now generates invoices itself, using this application's own session auth, `database/db.py`, and `Catalog` table directly.

**Why the reversal**: the bridge section below explains, correctly at the time, why merging was rejected (two conflicting Flask processes, duplicated business logic, no shared session). Those tradeoffs didn't change — what changed is the decision about which cost to accept: a second deployable process/auth system indefinitely, versus a one-time migration cost to bring the logic in-house. The merge was chosen deliberately, in favor of "one Flask application, one codebase, one database, one authentication system."

**New pieces**:
- `services/gst_service.py` — pure GST math (Decimal, ROUND_HALF_UP), GSTIN format validation, GST state-code → name lookup. No Flask/DB imports, so it's testable in isolation.
- `services/invoice_service.py` — form validation and persistence. Validates every submitted product against Catalog *at generation time* (a deactivated/deleted product refuses the invoice, matching `apply_stock_transaction()`'s "don't trust an earlier page load" rule) and writes `Invoices` + `InvoiceItems` inside one `database.db.transaction()` — an invoice number is never consumed by a submission that fails validation.
- `services/pdf_service.py` — renders `templates/invoice_pdf.html` to PDF using Playwright's headless Chromium, not the old project's xhtml2pdf. xhtml2pdf renders through reportlab, a non-browser layout engine with real limits (nested percentage-width tables inside a table cell reliably miscalculate column widths - this was hit and worked around repeatedly while porting the old invoice template before Chromium replaced it entirely); Chromium is a real browser, so `invoice_pdf.html` is ordinary print HTML/CSS with none of those workarounds. The showroom logo and (if present) a signature/stamp image are embedded as base64 `data:` URIs rather than referenced by a `static/` path, which sidesteps the old project's own asset-path bug under Passenger (a relative path has nothing to resolve against once Chromium loads the page from an in-memory string via `page.set_content()`).
- `Invoices` / `InvoiceItems` tables (`database/schema/013_create_invoices.sql`, `014_create_invoiceitems.sql` — numbered from 013 since `012_add_performance_indexes.sql` was already the latest file when this merge started). Every InvoiceItems row snapshots `ProductName`/`Model`/`HSN`/`UnitPrice`/`GSTPercent` at generation time — a later Catalog price/model edit must never change what a previously generated invoice shows. `InvoiceItems.ProductID` is Catalog's first-ever inbound foreign key: every other table in this schema (ProductImages, ProductDetails, StockHistory, Enquiries) deliberately avoids one, specifically because Catalog used to be shared with the independently-deployed Receipt Generator project — that reason no longer applies once Catalog is fully internal, so this is a deliberate, new precedent, not an oversight.
- Buyer/Consignee GSTIN is optional (an unregistered buyer legitimately has none), but the invoice still needs a determinable place of supply — so the New Invoice form has its own required "Buyer's State" field, not derived from slicing the GSTIN string. Tax type (CGST+SGST vs IGST) compares `Config.SELLER_GSTIN`'s state code against this field, never a hardcoded rate.

**Invoice numbering**: *superseded by "Admin Invoice Number Configuration" (§3, migrations 018–020) — the printed number is now `Invoices.InvoiceNumber` from a locked sequence row; `InvoiceID` stays the internal key. The original note follows for history.* `Invoices.InvoiceID` is a plain `AUTO_INCREMENT`. The standalone project's own `invoices` table only ever recorded a bare date (no invoice content was ever persisted there — a prior audit finding) and was used for testing only — it never issued or stored a real Sridevi Enterprises customer invoice, so there is no old production sequence to migrate or continue from. On a fresh import, `Invoices` is simply new and empty. Before the first real invoice is issued, confirm that emptiness (`SELECT COUNT(*) FROM Invoices;` = 0) and that `AUTO_INCREMENT` is at a sane value (1, absent a specific reason otherwise) — see `DEPLOYMENT.md` § 1.4. Any invoice number seen during development (e.g. on a reference invoice) is a test value, not a production sequence to start from.

**Pricing and form improvements (post-v1.1.0, unreleased)**:
- **Catalog price entry** — the Employee Portal's Add/Edit Product form has a required "Price (₹, incl. GST)" field saved to `Catalog.offer_price` (the column the Invoice Generator already reads). Each Catalog row is one model, so this sets one model's price only. Validated by `product_service.parse_price()`: up to 8 digits + 2 decimals (matches `DECIMAL(10,2)`), commas tolerated, negatives/letters/3+ decimals rejected, must be > ₹0. `base_price` is not written (equal to `offer_price` on every imported row, read by nothing). A required "GST Rate (%)" field saves `Catalog.gst_percent` (`product_service.parse_gst_percent()`: 0–100, up to 2 decimals, trailing "%" tolerated, 0 allowed for exempt goods, **no default** — blank is rejected). The edit form preloads the stored rate, so existing values are preserved. No slab list is enforced; imported rows are all 18.00. Prices and rates never reach public templates.
- **Per-row invoice price override** — the New Invoice form's Price column is an editable `price[]` input, pre-filled from the chosen model's `offer_price` (blank, not 0, when the model has no price). Only choosing a model refills it; quantity/HSN/other rows never touch it. `validate_invoice_form()` re-validates it (`parse_price(allow_zero=True)` — ₹0 lines stay allowed as before) and `create_invoice()` uses it for `calculate_line_item()` and the `InvoiceItems.UnitPrice` snapshot; GST rate still comes from Catalog. Nothing writes back to Catalog. A differing price is logged (`Invoice price override - product_id=... catalog_price=... invoice_price=...`). Precision is unchanged: 2 decimal places, ROUND_HALF_UP.
- **"Consignee details same as buyer"** checkbox (`consignee_same_as_buyer`) — copies buyer name/contact/address/GSTIN into read-only (not disabled, so still submitted), greyed consignee fields and keeps them in sync while checked; unchecking keeps the values and re-enables editing. Consignee contract number is not linked. Server-side, `validate_invoice_form()` re-copies those four values from the validated buyer fields whenever the box is checked, so the script is a convenience, not the source of truth.
- **Duplicate products = same name + brand + model** — `product_service.find_duplicate_product()` (key: `product_identity()`, case-insensitive, whitespace-collapsed, missing value = "") blocks Add and blocks an Edit that *changes* name/brand/model into an existing row. An Edit that keeps name/brand/model unchanged is never checked, so the 3 groups of exact duplicates that pre-date this rule (#114/#121/#146, #214/#226, #237/#242) stay editable. Same name with a different model or brand (14 + 1 existing groups, 32 rows) is allowed; Add shows a soft "same name as #N — check this is a different model" note (`find_same_name_product()`). The form's live check mirrors the same rule. This replaces the Sprint 4 name-only block, which made every multi-model row uneditable.
- **Open items**: #318 and #359 still have NULL price and GST until an employee edits them. Pre-existing: the New Invoice form's product rows are built by JavaScript and are not re-populated after a validation error.

**Removed**: the `/employee/invoices` external-link bridge route and its `templates/employee/invoices.html`; `Config.INVOICE_GENERATOR_URL`/`RECEIPT_GENERATOR_URL` (left defined, deprecated, read by nothing). Not migrated from the standalone project: `render.yaml`, its own `passenger_wsgi.py`/`app.py`, `import_catalog.py`, `recover/form.html` — none apply once this application's own WSGI entry point and Catalog import are what's live.

### Employee Invoice Generator Bridge

*(Historical - superseded by "Invoice Generator Module (Merge)" above. Kept for the record of why merging was originally rejected, not as current architecture.)*

**Renamed in v1.0 Sprint 3** (Invoice Terminology Update): this module was originally shipped in v0.9.0 as "Employee Receipt Generator Bridge" — every Employee Portal reference (route, template, config var, nav label, dashboard copy) was renamed from "Receipt Generator"/"Receipts" to "Invoice Generator"/"Invoices". **The external project itself was NOT renamed** — it remains a separate codebase actually named "Receipt Generator" (see below); only how the Employee Portal *displays* it changed. Route: `GET /employee/invoices` (`routes/employee.py:invoices()`, was `receipts()`/`/employee/receipts`). Template: `templates/employee/invoices.html` (was `receipts.html`, including its `.invoices-*` CSS classes, was `.receipts-*`). Config: `Config.INVOICE_GENERATOR_URL` (was `RECEIPT_GENERATOR_URL` — the old env var name is still read as a fallback for backward compatibility, see config.py).

The underlying external project is a **completely separate Flask project**, still actually named "Receipt Generator" (its own repo, `app.py`, dependencies, and process — found locally at a sibling directory outside this repo). It shares only the `Catalog` table in the same MariaDB database (already documented in `database/README.md`: "Catalog is the shared table with the Receipt Generator" — that note was deliberately left unrenamed, since it correctly names the real external project) and is deployed independently (it has its own `passenger_wsgi.py`/`render.yaml`, and even hardcodes its own local DB connection rather than reading this project's `.env`). This bridge adds only the **integration bridge** on the Employee Portal side — nothing in the external project was read into memory for reuse, copied, or modified.

**Why duplication/merging was rejected**: reverse-proxying, iframing, or re-implementing any invoice/GST logic here would (a) require running two Flask processes that already conflict on the same default port in local dev, (b) duplicate business logic (GST math, PDF generation) that already exists and works in the other project, and (c) blur a deployment boundary the two projects don't currently share (different hosting config, no shared session/auth). The external project also has **no authentication of its own** — its routes are open once reached — so the only safe integration from the Portal side is a plain outbound link, never an embed that would imply it's protected by this app's login.

**Launch method — configurable external link**: `Config.INVOICE_GENERATOR_URL` (`config.py`, read from `INVOICE_GENERATOR_URL`, falling back to the deprecated `RECEIPT_GENERATOR_URL` if unset, documented in `.env.example`) holds the deployed invoice-generation project's base URL. `routes/employee.py:invoices()` (`GET /employee/invoices`) passes it straight through to `templates/employee/invoices.html`:
- **If set**: renders a primary "Launch Invoice Generator" button (`target="_blank" rel="noopener noreferrer"`) — opens in a new tab since it's a genuinely separate application/origin, not something to embed.
- **If unset (the default, since no real deployment URL exists yet)**: renders a plain Bootstrap-styled "Invoice Generator Unavailable" info card — no stack trace, no technical detail exposed to the employee, just a professional "check back later or contact your administrator" message. This is the actual out-of-the-box state of this repo today.

**Dashboard integration**: the Invoice Generator Quick Action card is a normal active link to `employee.invoices` (no `is-pending`/`.coming-soon` — the module is real, exactly like Enquiries/Customers). The Overview stat card shows `"Ready"` or `"Not Configured"` (computed from whether the URL is set) instead of a static label — this mirrors the System Status panel's existing convention of reporting real boolean state rather than fabricating a number; there is no meaningful count to show here since invoices are created and stored entirely inside the other project's own database, which this app deliberately does not query.

**Navigation**: `employee_nav.html` has one `<li>` for this module ("Invoices", between Customers and Logout) — the same list-item pattern used by every other module link, not a nav redesign.

**Future integration roadmap**: if the two systems are ever meant to feel more integrated (e.g. showing recent invoice counts on the Dashboard, or single sign-on into the invoice-generation project), that requires the external project to expose either an API or shared authentication — neither exists today. Until then, this launch-link bridge is the intended integration boundary; do not add direct queries against the external project's own tables (e.g. its `invoices` table) from this codebase, since that would silently couple the two projects' schemas without either project agreeing to the contract.

### Employee Portal Release Audit (v0.9.0)

A polish/cleanup pass across every Employee Portal page — no new features, no redesign. Kept brief since nothing architectural changed:

- **Pagination**: `products()`, `enquiries()`, and `customers()` in `routes/employee.py` had identical page-clamping/window arithmetic copy-pasted three times; extracted into `_paginate(page, total_items, per_page)`. Behavior is unchanged — verified identical output before/after.
- **Accessibility**: added `scope="col"` to every list-table `<th>`, `aria-current="page"` to the active nav link and the current pagination page, visually-hidden `<label>`s on the Enquiries/Customers search inputs (Products already had visible labels — search inputs elsewhere didn't), and `aria-label`s on the previously-unlabeled spec-row inputs, per-image replace inputs, and the Admin-only delete-image button. Modal accessibility (`aria-labelledby`, `aria-hidden`, close button `aria-label`) was already correct.
- **Fixed a real bug**: `customers.html` defined a `.customer-contact` class (muted icon + text, matching Enquiries' styling) but never applied it to the Phone/Email table cells — they were rendering as unstyled default text. Now applied; visually matches Enquiries.
- **Removed dead files**: `templates/employee/inventory.html` and `templates/employee/reports.html` were 0-byte stub files from an early one-time `restructure_project.py` scaffolding run, never referenced by any route. Deleted. (`restructure_project.py` itself is a historical "run once only" migration script, left alone.)
- **Not changed, deliberately**: the per-page inline `<style>` block duplication across `products.html`/`enquiries.html`/`customers.html`/`invoices.html` (search-section, empty-state, pagination CSS repeated per page) is real duplication but is the established, documented convention in this codebase (page isolation over a shared stylesheet) — extracting it would be a structural change out of scope for a polish sprint. The repeated `if not session.get("UserID")` / role-check guard at the top of every route was also left as-is rather than wrapped in a decorator, for the same reason.

---

### Employee Inventory Summary Module (v1.0 Sprint 1 — Inventory Dashboard Foundation)

A read-only "inventory intelligence" layer over the existing `Catalog` table — not inventory management. No schema changes, no stock movement, no suppliers, no Invoice Generator integration changes; this sprint only adds read queries and two new views over data that already existed.

**Temporary global threshold.** `_LOW_STOCK_THRESHOLD = 5` (`services/product_service.py`) classifies every product into Healthy (`stock_quantity > 5`), Low Stock (`1–5`), or Out of Stock (`0` or `NULL`) — a module-level constant, not a database column. **This is intentionally temporary**: a future sprint will add a per-product `MinimumStock` column to `Catalog` (schema change, deliberately out of scope here) and replace this constant with a real per-product comparison. **Update (v1.0 Sprint 2):** this constant is now private and only ever read through `get_low_stock_threshold()` — see "Threshold wrapper" below for the single-change-point convention this enables.

**Service layer** (`services/product_service.py`, alongside the existing product-read functions — no new file, per the sprint's "reuse the Product Service" constraint): `get_inventory_summary()` (one aggregate query for the five headline counts), `get_inventory_by_department()` / `get_inventory_by_category()` (thin wrappers around one shared `_get_inventory_group_summary(column)` helper, since Department and Category needed identical aggregation SQL — avoids the duplicate-SQL trap explicitly called out in this sprint's brief), and `get_stock_status_count(status)` / `get_products_by_stock_status(status, page, per_page)`, both built on one shared `_stock_status_filter(status)` WHERE-clause helper (`"low_stock"` / `"out_of_stock"`) so the count and list queries can never drift out of sync with each other.

**Dashboard integration**: `dashboard()` now also calls `get_inventory_summary()` and passes it to the template. A new "Inventory Overview" `.stats-grid` section (identical `.stat-card` markup/styling to the existing "Overview" section — no new card design) sits between Overview and Quick Actions, showing Total Products / Total Stock Units / Healthy / Low Stock / Out of Stock. A new "Inventory Summary" Quick Action card was added alongside the existing five, linking to the new page.

**New page**: `GET /employee/inventory` (`routes/employee.py:inventory()`, `templates/employee/inventory.html`) follows the same structural pattern as Products/Enquiries/Customers (own inline `page_css` block, page-scoped class names, `.empty-state`/`.pagination` copied from the established convention) — page heading, Inventory Overview cards, Department Summary table, Category Summary table, Low Stock list, Out of Stock list.

**New convention: two independently paginated lists on one page.** The Low Stock and Out of Stock lists each paginate via their own query parameter (`low_stock_page`, `out_of_stock_page`) rather than sharing one `page` param, so paging through one list never resets the other. Every pagination link on the page carries both current values (mirroring how existing single-list pages already carry `search` through every pagination link). `per_page = 10` for both lists — smaller than the usual 20, a deliberate choice to keep two tables plus two summary tables readable on one page. Department Summary and Category Summary are rendered as full (unpaginated) tables — at the current catalog scale (10 departments, ~150 categories) this is appropriate per the existing "Future Scalability Improvements" convention; revisit if the category count grows substantially. **Reuse this dual-pagination pattern for any future page that needs two independent lists together**, rather than inventing a different mechanism.

**Status badge**: `.stock-status-badge` (page-scoped to `inventory.html`) extends the existing pill+dot visual language already established by `.availability-badge` (Product Cards/Details) and `.status-badge` (Enquiries) — reusing the exact same green/amber colors for Healthy/Low Stock, adding one new red variant for Out of Stock (`#FEF3F2`/`#B42318`) since no 3-state badge existed yet. Per the Component Isolation convention, this is a new page-scoped class, not a modification of `.availability-badge` or `.status-badge`.

**Not built, deliberately** (explicitly out of scope for this sprint): inventory movement, stock history, suppliers, purchase orders, goods receipt notes, stock reservations, any `MinimumStock` column, and no changes to Invoice Generator integration, Product Editing, the customer website, or employee authentication.

#### v1.0 Sprint 2 — Inventory Management Foundation

Builds usability on top of Sprint 1's read-only foundation. Still no stock movement, purchase orders, suppliers, receipts, or schema changes.

**Threshold wrapper (Phase 4).** `get_low_stock_threshold()` (`services/product_service.py`) is now the single point of access for the low-stock cutoff — `_get_inventory_group_summary()`, `_stock_status_filter()`, and `get_inventory_summary()` all call it instead of touching `_LOW_STOCK_THRESHOLD` directly, and `routes/employee.py` imports the function, not the constant. **This is the one place to change** when a per-product `MinimumStock` column ships: swap what this function returns/how callers use it, and every query and the Inventory Summary page's threshold note update automatically. See the function's docstring for the exact migration shape.

**Recent Enquiries wiring (Phase 2).** `dashboard()` now calls `get_enquiries({}, 1, 5)` — the exact same function and query the Enquiries page and its search already use, just capped to 5 rows, newest first (the function already orders `ORDER BY e.EnquiryDate DESC`). No new query was written. Each item shows Customer Name, Product (or "General Enquiry"), a status badge, and the submitted date. **Chosen interaction**: rather than duplicating the Enquiries page's per-row Bootstrap modal markup onto the Dashboard (which the sprint's own instructions flagged as an acceptable but non-mandatory option — "open the existing enquiry modal **or** navigate to the Enquiries page"), each item links to `employee.enquiries` with `?search=<CustomerName>` — reusing the existing `_build_enquiry_filters()` search match with zero new code, and giving each item a more useful destination than the plain "View All Enquiries" button next to it (which links to the unfiltered list). This closes the long-flagged Dashboard/Operations-panel inconsistency noted under Employee Dashboard — Command Center above.

**New template filter: `status_class`.** Registered via `@employee_bp.app_template_filter("status_class")` in `routes/employee.py`, mapping an `Enquiries.Status` value to its `.status-badge` CSS modifier class. This replaces three previously-duplicated copies of the same 5-line Jinja `{% set %}` chain (the Enquiries table row, the Enquiries detail modal, and now the Dashboard's Recent Enquiries) with `{{ enquiry.Status|status_class }}` everywhere. Pure refactor of `enquiries.html` — verified byte-for-byte equivalent output before/after. **Reuse this filter for any future badge keyed off `Enquiries.Status`** instead of re-deriving the status→class mapping inline.

**Inventory UI polish (Phase 3), same visual language, no redesign.** The Inventory Overview cards' Healthy/Low Stock/Out of Stock icons now use `.stat-card-icon--healthy`/`--low`/`--out` (green/amber/red, identical colors to `.stock-status-badge`) on both `dashboard.html` and `inventory.html` — Total Products/Total Stock Units stay the default blue, per the sprint's "totals remain neutral" rule. The Department Summary and Category Summary tables' Low Stock/Out of Stock number cells get the same amber/red treatment (`.inventory-figure--low`/`--out`) **only when the count is greater than 0** — a zero in red/amber would read as a false alarm, so this was a deliberate judgment call, not a literal "always color it" reading of the brief. **CSS specificity gotcha found and fixed**: the color modifier classes must be written as `.inventory-table td.inventory-figure--low` (not `.inventory-figure--low` alone) — the existing `.inventory-table td { color: #333; }` rule has higher specificity (0,1,1) than a single class selector (0,1,0) and was silently winning, leaving every cell neutral gray despite the class being applied. Caught via computed-style verification in-browser, not visually.

**Regression bug found and fixed**: adding the Recent Enquiries list caused a real horizontal-scroll overflow on the Dashboard at mobile width (375px). Root cause: `.info-panel` is a CSS Grid item inside `.info-grid` (`grid-template-columns: repeat(auto-fit, minmax(280px, 1fr))`) with no `min-width` override, so its default `min-width: auto` let a long `white-space: nowrap` product name (used for the ellipsis-truncation effect) force the whole card — and the page — wider than the viewport instead of truncating. Fixed by adding `min-width: 0` to `.info-panel`. **Convention for future grid items that contain nowrap/ellipsis text**: the grid item itself needs `min-width: 0`, not just the truncating element — `min-width: 0` on a descendant does nothing if an ancestor grid/flex item is still sized to content.

**Dev workflow note**: this project's `FLASK_DEBUG=False` disables Jinja template auto-reload (see the existing Dev note under Products Page — Filtering Experience), so every template/CSS edit during this sprint's verification required restarting the `flask-dev` process before the browser would see it — a plain page reload was not enough and silently served the stale compiled template.

#### v1.0 Sprint 3 — Inventory UX Refinement & Invoice Terminology

UI/UX-only sprint: no schema changes, no stock movement, no CRUD, and no changes to the standalone (externally-named) Receipt Generator project itself.

**Section reorder, same SQL/pagination.** On `templates/employee/inventory.html`, real employee use surfaced that Low Stock and Out of Stock — the two sections used most often day-to-day — sat below a 150+ row Category Summary table, forcing a long scroll past it every visit. The page order is now: Inventory Overview → Department Summary → Low Stock Products → Out of Stock Products → Category Summary. This was a pure `{% block content %}` reordering in the template — no route, service, query, or pagination logic changed; `low_stock_page`/`out_of_stock_page` still paginate independently exactly as in Sprint 2.

**Category Summary collapsed by default.** Now wrapped in a Bootstrap `.collapse` (`id="categorySummaryCollapse"`), toggled by a plain `btn-outline-primary` button reading "Show Category Summary ({{ category_summary|length }} Categories)" — reuses Bootstrap's existing collapse plugin (already loaded via `bootstrap.bundle.min.js`, same as the Enquiries/Customers detail modals use its modal plugin) rather than adding any custom JavaScript. The chevron icon flips via a pure-CSS rule keyed off the `aria-expanded` attribute Bootstrap already manages on the toggle button (`[aria-expanded="true"] { transform: rotate(180deg) }`) — no click handler was written. The table markup/columns inside are byte-for-byte unchanged from Sprint 2.

**Invoice terminology rename (Phase 2).** See Employee Invoice Generator Bridge above for the full before/after — in short, every Employee-Portal-facing "Receipt Generator"/"Receipts" string became "Invoice Generator"/"Invoices" (nav, dashboard card + stat label, page heading/buttons/empty states, route, template file, CSS class prefix, config var), while the actual external project keeps its real name, "Receipt Generator", unchanged. **Convention going forward**: when this codebase's prose or comments need to refer to the external invoice-generation project by its real name (e.g. explaining *why* two systems are separate), say so explicitly — don't assume "Invoice Generator" always means the external project, since inside this codebase it now means the Employee Portal's own display label for the bridge to it.

#### v1.0 Sprint 5.1 — Inventory Transactions (Stock In / Stock Out / Adjustment)

The first write-capable inventory module. Every transaction updates `Catalog.stock_quantity` and inserts exactly one `StockHistory` row atomically (see Write Operation Pattern) — there is no code path that touches one without the other.

**Schema-drift discovery (found before writing any transaction logic).** The previous sprint's `009_alter_stockhistory_add_transaction_columns.sql` added `TransactionType`/`QuantityChanged`/`ReferenceType` as nullable with `DEFAULT NULL`. Live-schema verification at the start of this sprint found the actual database already had all three hardened to `NOT NULL` with specific defaults (`'ADJUSTMENT'`, `0`, `'MANUAL'`) — a deliberate-looking change made directly against the database, outside that file, between sprints. Per this project's own documented rule ("never manually modify schema without reflecting the change back into version control" — see Deployment Lessons), **the migration file was updated to match the verified live schema** rather than the drift being silently reverted or ignored. Two concrete consequences for any code touching this table:
- `StockHistory.TransactionType` values are `'STOCK_IN'` / `'STOCK_OUT'` / `'ADJUSTMENT'` (ALL_CAPS, matching the column's own default) — not the Title Case labels (`"Stock In"` etc.) used for on-screen text. `services/product_service.py` keeps these as two separate maps (`_TRANSACTION_TYPE_LABELS` for display, `_TRANSACTION_TYPE_DB_VALUES` for storage) — don't collapse them into one.
- `StockHistory.ReferenceType` is always explicitly written as `'MANUAL'` for every Sprint 5.1 transaction (matching the column's default, but written explicitly rather than relied on implicitly, since "populate all available fields" was an explicit requirement) — `ReferenceID` stays `NULL`, since none of these transactions have a Purchase Order/Goods Receipt/Sales Invoice to point back to yet (see Out of Scope below).

**One reusable form, not three pages.** `GET/POST /employee/inventory/transaction` (`routes/employee.py:inventory_transaction()`, `templates/employee/inventory_transaction.html`) handles Stock In, Stock Out, and Adjustment through one route/template, switched by a `transaction_type` radio group (Bootstrap `.btn-check`/`.btn-outline-primary`, not a redesign — same button-group pattern Bootstrap already ships). A `?type=stock_in`/`stock_out`/`adjustment` query param pre-selects the radio so each of the Inventory Summary page's three new entry-point cards still feels distinct, without three separate implementations existing underneath. The same numeric `quantity_input` field is reinterpreted per type: an amount to add/remove for Stock In/Stock Out, or the new absolute stock level for Adjustment — its label and `min` attribute swap via JS depending on the selected type.

**New shared JS component: `static/js/components/searchable_select.js`.** The Department/Category combobox built in v1.0 Sprint 4 was extracted out of `product_form.html`'s inline `<script>` into this file (generalized to accept `{value, label}` option objects instead of plain strings, so the submitted value can differ from the displayed text) and reused as-is for this form's Product selector — "reuse the searchable product selector already used throughout the Employee module, do not build another product search component" was taken literally. **Convention going forward**: this is the first entry in `static/js/components/`, mirroring the existing `static/css/components/` convention (sitewide-reusable pieces get their own file, loaded via `<script src="...">` per page that needs them) — extract any future interactive widget here the moment a second page needs it, rather than copy-pasting.

**Product/current-stock data embedded, not fetched via AJAX.** `get_products_for_transaction()` (new, `product_service.py`) returns every product's id/name/department/category/stock_quantity in one query, embedded as JSON in the page (`{{ products | tojson }}`) — same pattern as Sprint 4's `existing_product_names`. This is what lets the confirmation modal compute and display "Current Stock"/"New Stock" instantly without a round-trip. The server never trusts this client-side snapshot for the actual write: `apply_stock_transaction()` re-reads `Catalog.stock_quantity` with `SELECT ... FOR UPDATE` inside the write transaction, so two concurrent Stock Out requests for the same product can never both succeed and push stock negative — the page-load snapshot is a UI convenience only.

**Confirmation modal, populated client-side.** Follows the existing per-page-modal convention (see Employee Enquiries Module) but is populated from the form's current values via JS immediately before showing it, rather than server-rendered per row (there's only one transaction being composed, not a list). "Confirm" is a real `<button type="submit" form="inventory-transaction-form">` outside the `<form>` tag (HTML5's `form` attribute) — clicking it submits the actual form with no extra JS required for the submission itself, only for populating and showing the modal beforehand.

**EmployeeID mapping.** `StockHistory.EmployeeID` has a foreign key to `Employees.EmployeeID` (added last sprint) — a *different* id than the session's `Users.UserID`. `services/auth_service.py:get_employee_id_for_user(user_id)` (new) does the lookup; if a logged-in account has no linked `Employees` row, the route shows a clear error and writes nothing, rather than letting the FK constraint fail as a raw 500.

**Validation, client-side hint + server-side authority.** `validate_stock_transaction_form()` (pure field-shape checks, no DB access — same split as `validate_product_form()`) plus `apply_stock_transaction()`'s own checks (product exists, Stock Out can't go negative) together guarantee **no invalid request can ever modify `Catalog` or `StockHistory`** — verified by direct POST testing seven invalid-input cases (missing product, missing reason, zero quantity, negative adjustment, non-numeric quantity, unknown transaction type, nonexistent product id) and confirming stock and history row counts were byte-for-byte unchanged after all seven. The client-side live preview (same "Cannot stock out N units — only M in stock" message shown in both places) is a UX hint only; it can be bypassed and the server still catches everything.

**Out of scope, deliberately not built** (per the sprint's explicit list): Purchase Orders, Goods Receipts, Supplier Management, Barcode Scanning, multi-location inventory, batch/serial numbers, CSV import/export, undo transaction, inventory reports. `ReferenceType`/`ReferenceID` exist on the table specifically so a future sprint building any of these can link a `StockHistory` row back to its originating record without another migration.

### Department Image Management

New feature (one new table, `DepartmentImages` — see Data & Storage Conventions below for the full column list and the "why no FK to Catalog" reasoning, same pattern already established for `StockHistory.EmployeeID`). **Permanently replaces** the old hardcoded `_CATEGORY_IMAGES` dict in `customer_service.py`, which only covered 4 of the catalog's 10 departments and silently fell back to a placeholder for the rest. `Catalog.Department` remains the sole source of truth for product classification — `DepartmentImages` is presentation-only, matched to a real Catalog department by `DepartmentName` (a UNIQUE string), never a foreign key, since `Catalog.Department` is free text with no id of its own.

**New service file: `services/department_service.py`** — the first new employee-facing service file since `image_service.py`. Houses everything Department Image Management needs: `get_catalog_department_names()` / `get_department_product_counts()` (the two small queries every other function here is built from), `get_departments_for_management()` (every Catalog department, joined with its `DepartmentImages` row if one exists — departments with no row yet still appear, so employees can see what still needs an image), `get_department_for_edit()`, `upsert_department_image()` (single-table Write Operation Pattern: save new file → write DB row → delete old file only after success, mirroring `update_product()`'s established refinement), and `get_active_department_cards()` (the customer-facing read, active+configured only).

**Employee Departments module** (`GET /employee/departments`, `GET/POST /employee/departments/<department_name>/edit`) — new nav entry (between Products and Inventory) and Dashboard Quick Action card, matching every other module. The list table (`templates/employee/departments.html`) mirrors `products.html`'s table conventions; the edit form (`templates/employee/department_form.html`) mirrors `product_form.html`'s card/label conventions. **Departments are never freely nameable**: `department_name` in the edit route is validated against `get_catalog_department_names()` (404 if it isn't a real Catalog department), so there is no code path that can create a `DepartmentImages` row for a name that doesn't exist in `Catalog.Department` — this, plus the column's own `UNIQUE` constraint, is what satisfies "do not allow duplicate department entries" without needing extra duplicate-checking logic. Image upload is optional when editing an already-configured department (keeps its current image if none is chosen) and required when configuring one for the first time (enforced both client-side via `required` and server-side, verified by direct POST bypassing the client check).

**Image storage**: a new `static/uploads/departments/` folder (parallel to the existing `static/uploads/products/<id>/`), added to `services/image_service.py` (`save_department_image()`, `delete_department_image_file()`, `department_image_path()`). Unlike `ProductImages.ImageURL` (a full relative path, since products have per-product subfolders), `DepartmentImages.ImageFilename` stores a bare filename only — matching the sprint's own schema field name literally, since every department image lives flat in one shared folder rather than a per-department folder (one department = one image, no gallery, so a subfolder per department would be unnecessary structure).

**Customer-facing behavior change, deliberate**: a department only appears on the homepage slider / `/categories` page once an employee has uploaded an image **and** enabled it — previously every Catalog department showed unconditionally (falling back to a placeholder if unmapped). This is intentional: it's what makes the Enable/disable control in the Employee Departments module actually mean something. Until employees configure departments, the customer-facing section may legitimately be empty — both templates already have an existing empty state ("No categories available yet.") for this, no new one was needed. `get_home_departments()` (`customer_service.py`) keeps its exact old return shape (`Department`, `total_products`, `image_path`) so neither customer template needed structural changes — see "Explore→Browse" scoping note under Categories Page above for what *was* and wasn't renamed.

**Seed data**: the four sample images the user supplied mid-sprint (Office Supplies, Computer & IT, Kitchen & Dining, Home Appliances) were saved via the real `upsert_department_image()` path (not a raw SQL insert), exercising the actual write path end-to-end. The other 6 catalog departments (Electrical, Electronics, Furniture, Miscellaneous, Safety & Industrial, Sports & Fitness) remain unconfigured — an employee needs to add images for them through the new module before they'll appear on the customer site.

**Public helper promoted**: `product_service._add_primary_images()` was renamed to `add_primary_images()` (dropped the leading underscore) so `customer_service.py` could reuse it for the Featured Products bug fix above, instead of duplicating the batched-image-lookup query a second time.

#### Pre-Commit Fix — Lookup Normalization

Every `Catalog.Department` ↔ `DepartmentImages.DepartmentName` comparison originally used exact string matching. Two different mechanisms were involved and only one was actually safe: SQL `WHERE DepartmentName = %s` happened to ride on the column's case-insensitive collation (`utf8mb4_uca1400_ai_ci`), but every **Python-side** comparison (`get_departments_for_management()`'s dict join, `get_active_department_cards()`'s `counts.get(row["DepartmentName"])`) was a plain case-sensitive, whitespace-sensitive `dict`/`==` lookup — silently dependent on a DB collation setting that nothing enforces will stay that way, and that never accounted for leading/trailing whitespace either way (collation doesn't trim). A `DepartmentImages` row saved with different casing or stray whitespace than the live `Catalog.Department` string would join correctly in the SQL layer but silently fail to join in the Python layer — showing as "Not Configured" in the Employee module, or a `0` product count on the customer site, despite a real row existing.

**Fixed by centralizing normalization in one place**: `department_service._normalise_department_name(name)` (`.strip().lower()`) is now the single comparison key every lookup and write goes through — nowhere else in the codebase does its own case/whitespace handling for department names. Concretely:
- `_find_department_image_row(department_name)` (new, replaces the old exact-match `SELECT ... WHERE DepartmentName = %s`) fetches all `DepartmentImages` rows (a handful of rows — this table will never be large, since it's one row per Catalog department) and matches in Python via the normalized key. Used by both `get_department_for_edit()` and `upsert_department_image()`, so there's one lookup implementation, not two.
- `_get_canonical_department_names()` (new) returns `{normalised_name: real Catalog.Department string}`. Every function that needs to resolve a `DepartmentImages` row back to a real Catalog department — `get_department_for_edit()`, `get_active_department_cards()` — goes through this, so the value that ends up in a `?department=` filter link or gets stored in a new `DepartmentImages` row is always the canonical Catalog casing, never a normalized (lowercased) or otherwise-drifted variant.
- `routes/employee.py:edit_department()` was updated to pass `department["department_name"]` (the canonical name `get_department_for_edit()` already resolved) to `upsert_department_image()`, instead of the raw URL segment — so a newly-created row is always stored with clean Catalog casing regardless of what casing/spacing appeared in the URL.

**No schema change, no new table, no FK, no route/URL change** — exactly as constrained. `DepartmentImages.DepartmentName` itself is still stored verbatim (whatever was canonical at write time); this fix is entirely about how it's *looked up*, not what's stored.

**Verified**: a row was deliberately inserted with mismatched casing and stray whitespace (`'  ELECTRICAL  '` against the real `'Electrical'`) and confirmed to correctly join in the management list, resolve via both canonical and mismatched-case URL input in `get_department_for_edit()` (including live through the actual route, not just the service function), resolve to the canonical name with the correct product count in the customer-facing cards, and get updated in place (not duplicated) by `upsert_department_image()` — then removed before finishing, so the four real seeded departments remain the only rows.

### Sprint 7 — Mobile Responsive Polish (v1.0)

UI-only sprint: no schema changes, no new routes, no backend logic changes, **no new JavaScript files**. Scope was a full mobile responsive audit of the Employee Portal (Dashboard, Products, Product Details, Add/Edit Product, Departments, Department Edit, Inventory Summary, Inventory Transactions, Customers, Enquiries, Invoices, Login), tested at 320/360/375/390/425/768px in a real browser (navigated, not just inspected in DevTools), plus regression at 768/769/992/1280px.

**Highest priority — mobile navigation redesign, zero custom JS.** `templates/components/employee_nav.html` previously rendered its `<ul>` of 8 links as a permanently-visible vertical stack on mobile (`flex-direction: column`, no toggle). Combined with the nav's pre-existing `position: sticky; top: 0`, the full 8-item list stayed pinned to the top of the viewport while scrolling — roughly half the screen on a typical phone — pushing page content below the fold.

**Fix reuses the codebase's existing toggle convention instead of adding a script.** This app already has three working examples of `data-bs-toggle="collapse"` doing exactly this kind of show/hide (the customer navbar's own mobile toggle in `navbar.html`, the Products page's filter-group accordions, and `inventory.html`'s Category Summary toggle, including its `[aria-expanded="true"] i { transform: rotate(...) }` CSS-only icon technique). `employee_nav.html` now follows the same pattern: a compact `.employee-nav-bar` (current-section icon+label, plus a `.employee-nav-toggle` button carrying `data-bs-toggle="collapse" data-bs-target="#employeeNavMenu"`) sits above the `<ul class="employee-nav-list collapse" id="employeeNavMenu">`. Bootstrap's already-loaded Collapse plugin (bundled JS, no new script tag) handles the show/hide, the height transition, and keeps `aria-expanded` in sync on the trigger button — **no `employee_nav.js` was written**; an earlier draft of this fix did add one and it was deliberately removed in favor of this approach once it was clear the architecture didn't need it.

What's still CSS-only, mirroring the same `.category-summary-toggle[aria-expanded="true"]` pattern:
- Hamburger icon rotates 90° when open, keyed off `[aria-expanded="true"]` — no click handler.
- Panel is capped at `max-height: 75vh; overflow-y: auto` so it can never exceed the viewport even if a future item is added (verified at a 320px-tall viewport: correctly clamps to 240px and scrolls internally).
- "Auto-close after navigating" needed no code at all: every nav link is a normal `<a href>` in this server-rendered Flask app, so clicking one is a full page load — the freshly-rendered page always starts with the panel closed.
- **No body-scroll-lock.** Considered and deliberately left out: the panel expands in-flow (see below), not as an overlay, so scrolling the page while it's open is normal and expected, not a bug to prevent. Locking the body would only be justified by a demonstrated problem an overlay-style menu has and this one doesn't.

**Positioning is unchanged from the existing pattern**: the panel expands **in-flow** (pushes subsequent content down, exactly like `navbar.html`'s and `inventory.html`'s own collapses) rather than as an absolutely/fixed-positioned overlay — there is no `position: absolute/fixed`, `z-index`, or backdrop element anywhere in this component. An earlier draft used `position: absolute` for an overlay-style dropdown; it was replaced with this in-flow approach specifically to avoid introducing positioning/z-index behavior that doesn't already exist elsewhere in the codebase.

**Real desktop regression caught during verification, fixed before shipping**: giving the `<ul>` Bootstrap's `collapse` class means it also inherits Bootstrap's own `.collapse:not(.show) { display: none }` rule, which has higher CSS specificity (two classes + `:not()`) than a plain `.employee-nav-list { display: flex }` class rule. Left alone, that would hide the entire nav on desktop too, any time the panel wasn't in its (irrelevant-on-desktop) "open" state. Fixed **without introducing a new breakpoint number**: `#employeeNavMenu { display: flex; }` (outside any media query) uses the element's existing `id` — an id selector always outranks Bootstrap's class-only rule, regardless of source order, so the nav is unconditionally visible by default. The existing `max-width: 768px` query (the one breakpoint this entire file, and every other employee page, already standardizes on) then reinstates the real closed state on mobile only, via `#employeeNavMenu.collapse:not(.show) { display: none; }` — three selector parts including the id, which outranks the unconditional rule within that same query. No `min-width` query, no `769`, no `!important` anywhere in the file. This also sidesteps a boundary bug a naive `min-width: 768px` companion query would have caused (double-matching at exactly 768px against the existing `max-width: 768px` block). Confirmed via computed-style checks at 768/769/992/1280px and a visual screenshot diff against the pre-sprint desktop layout (pixel-identical) before considering this done.

**Touch targets.** Every real `<button>`/`.btn`/pagination control across the portal now has an explicit `min-height: 44px` (`width`/`height: 44px` for square icon buttons) inside each page's own existing mobile media query — nav links and toggle, all four pages' pagination controls, search/reset/refresh buttons, `Add Product`, Save/Cancel and Review Transaction/Cancel button rows, the searchable-select suggestion list items, modal Close buttons (text and `.btn-close` icon), the Category Summary toggle, Edit/Delete Product, and the Departments "Show on customer website" checkbox row (checkbox itself enlarged to `1.3em`, its full row padded to a 48px tap target). This is scoped to actual buttons/toggles, not text `<input>`/`<select>` fields, which keep Bootstrap's default control height — resizing every form field was judged a much larger, unrequested visual change for a requirement that specifically named buttons. One deliberate, documented exception: the per-thumbnail gallery delete button on Product Details (Admin only) was bumped from 22px to 30px rather than 44px — at 44px it would cover most of a compact thumbnail and increase the risk of deleting the wrong image; the trade-off is called out inline in `product_details.html`'s CSS.

**One-handed forms.** Add/Edit Product's Save/Cancel, Department Edit's Save/Cancel, and Inventory Transaction's Review Transaction/Cancel now stack to full-width, one-per-row on mobile (`flex-direction: column` + `width: 100%` on each `.btn`), matching the Products page search form's own pre-existing full-width-stacked convention rather than inventing a new one. The Inventory Transaction type selector (Stock In/Stock Out/Adjust Stock) already stacked full-width from an earlier sprint; it now also meets the 44px minimum.

**Mobile spacing/typography consistency.** Every other employee list/detail page already shrinks its `h1` to `1.3rem` under 768px (Products, Departments, Customers, Enquiries, Inventory); the three form-card pages (`product_form.html`, `department_form.html`, `inventory_transaction.html`) had been missed and still showed a full `1.6rem` desktop heading on mobile. Now consistent at `1.3rem` across all three. Content padding (`1rem` on mobile) was already uniform across every page and needed no change.

**Full responsive audit findings, beyond the nav.**
- **Pagination didn't wrap.** `.pagination` in `products.html`, `customers.html`, `enquiries.html`, and `inventory.html` (both of its independently-paginated Low Stock / Out of Stock lists share the class) used `display: flex` with no `flex-wrap`, producing genuine page-level horizontal overflow on a list with enough pages (confirmed via `scrollWidth`: 326px of content in a 320px viewport). Fixed with `flex-wrap: wrap` plus explicit 44px pagination buttons (superseding an initial pass that shrank them to 36px to fit more per row — reverted once the 44px touch-target requirement made that the wrong trade-off; wrapping to an extra row is the correct fix, not shrinking below 44px). Desktop pagination sizing is untouched.
- **A second, pre-existing horizontal-overflow source, in scope once "no horizontal scrolling anywhere" was made explicit**: at exactly 320px, Bootstrap's own `.navbar-brand { white-space: nowrap }` (inherited by the tagline text) made the sitewide customer navbar's brand lockup a few pixels wider than the viewport, on every page including all Employee Portal pages. Fixed with a minimal, mobile-only addition to `navbar.css` (`@media (max-width: 350px)`) letting the tagline wrap and the text column shrink — engages only below 350px, verified to change nothing at 360px and up.
- **Everything else already handled itself correctly**: every data table already sits inside an `overflow-x: auto` container; spec rows, image uploads, and the transaction form already stacked to one column; card grids already collapsed to one column. The real gaps were specifically the nav, pagination wrap, touch targets, and the three form pages' missed mobile heading/button rules — not a systemic problem with the per-page CSS convention.

**Regression tested**: Dashboard, Products (incl. deep pagination), Customers, Enquiries, Inventory Summary (incl. Category Summary collapse, both independent paginations), Inventory Transaction, Departments, Department Edit, Add/Edit Product, Product Details, Invoices, Login — at 320/360/375/390/425/768/769/992/1280px. No console or server errors at any width. Desktop confirmed pixel-identical to pre-sprint (including the collapse-specificity bug caught and fixed before it could ship).

### Sprint 7 — Product Lifecycle Management (v1.0)

**Naming note**: this sprint was also labelled "Sprint 7" by the user, distinct from "Sprint 7 — Mobile Responsive Polish" directly above (also v1.0, same conversation) — recorded here verbatim so a future reader isn't confused by two same-numbered sprints; no renumbering scheme exists yet to resolve this, flag if one is needed.

Implements the **Soft Delete Product** item from Planned Roadmap > Product Management Roadmap (open since the Department Image Management sprint) — `delete_product()`'s hard `DELETE FROM ProductDetails/ProductImages/Catalog` is fully replaced by a deactivate/restore flow. No new table (no `ProductArchive`), no hard deletes anywhere in the new code, no schema change to any table other than `Catalog`.

**Schema**: `database/schema/011_alter_catalog_add_soft_delete.sql` adds `Catalog.IsActive BOOLEAN NOT NULL DEFAULT TRUE`, `DeletedAt DATETIME NULL`, `DeletedBy INT NULL`. `IsActive` defaults `TRUE` so all 315 pre-existing rows (and any future row the independently-deployed Receipt Generator project inserts into this shared table) are visible everywhere by default — no backfill needed. No foreign key on `DeletedBy`: consistent with Catalog's existing "never constrained, shared table" convention (see `StockHistory`'s note on this same page) — the app-level convention is that it conceptually references `Employees.EmployeeID` (the same id `StockHistory.EmployeeID` uses), resolved via `services/auth_service.py:get_employee_id_for_user()`, not enforced by the database.

**Service layer defaults are backward-compatible by design** — the guiding rule for every function touched was: a caller that doesn't ask about status keeps seeing exactly what it saw before this sprint, and only the specific call sites this sprint's Parts 5/6 name were changed to narrow to active-only:
- `services/product_service.py:_build_product_filters()` gained an optional `filters["status"]` (`"active"` / `"inactive"` / absent-or-anything-else = no filter). `get_products()`/`get_product_count()` are shared by both `routes/customer.py` and `routes/employee.py` — the Employee Products page explicitly reads a `status` query param (default `"all"`, preserving its pre-sprint "show everything" behavior for a bare `/employee/products` request); `routes/customer.py:products()` explicitly merges in `status="active"` **only for the two DB-query calls**, not into the `filters` dict that's also spread into every `url_for(...)` call for pagination/sort/chip-removal/clear-search — keeping every generated customer-facing URL byte-for-byte unchanged (a `status=active` query param has no business appearing in a URL bar for a filter that was never a real user choice).
- `get_product(product_id, include_inactive=False)` — customer routes call it with no extra argument, so an inactive product is indistinguishable from a nonexistent one and `routes/customer.py`'s existing `abort(404)` on `None` handles Part 6 automatically, with zero changes to `routes/customer.py` itself. Employee routes (`product_details`, `deactivate_product`, `restore_product`) explicitly pass `include_inactive=True`. Also now resolves `DeletedByName` via a `LEFT JOIN Employees ON Employees.EmployeeID = Catalog.DeletedBy` (no second query) for the employee-facing audit note.
- `get_related_products(product, include_inactive=False)` — same pattern: customer "Similar Products" defaults to active-only (Part 5), employee product_details explicitly passes `include_inactive=True` to keep its own Similar Products section exactly as it behaved before this sprint.
- `services/department_service.py:get_department_product_counts(active_only=False)` — the Employee Departments module (`get_departments_for_management()`) keeps showing true totals including deactivated products (unchanged); `get_active_department_cards()` (customer homepage/Categories page) explicitly passes `active_only=True`, since a customer-facing department card must never count a product the customer can't see. Verified end-to-end: deactivating a Computer & IT product dropped the homepage's department card from 70 → 69 while the Employee Departments page kept showing 70.
- `services/customer_service.py:get_featured_products()` and `services/enquiry_service.py:get_enquiry_product()` both gained a plain `AND IsActive = 1` — no parameter needed, since neither is called from an employee context. `get_enquiry_product()` returning `None` for an inactive product already flows into `routes/customer.py`'s pre-existing "This product is no longer available." message with zero route/template changes.
- **Deliberately not touched**: `get_product_filters()` (department/category/brand dropdown *value lists*, shared by the customer Products filter sidebar and the Add/Edit Product form's searchable comboboxes) and `get_popular_brands()`. Filtering the former to active-only would have silently removed department/category options from the *employee* Add/Edit Product form the moment every product in one happened to be deactivated — a materially worse regression than a customer briefly seeing a filter option that currently returns zero (correctly filtered) results. Flag if `get_popular_brands()` should also exclude brands with no active products.

**Deactivate / Restore** (`services/product_service.py:deactivate_product()` / `restore_product()`, replacing `delete_product()`): each is a single-table `UPDATE` via plain `execute()`, not `transaction()` — Write Operation Pattern's transaction wrapper is for multi-table or DB+filesystem writes, and this is neither (no filesystem change happens at all, unlike the old hard delete which removed the product's upload folder). `deactivate_product(product_id, employee_id)` sets `IsActive=0, DeletedAt=NOW(), DeletedBy=%s`; `restore_product(product_id)` sets `IsActive=1` and clears both audit columns (Catalog tracks current state only — deactivation *history*, if ever needed, is a `StockHistory`-style audit table, not more columns here).

**Routes** (`routes/employee.py`): `POST /employee/products/<id>/delete` keeps its exact pre-sprint URL (no bookmark/link breaks) but is now handled by a renamed `deactivate_product()` view calling the new service function — resolves `EmployeeID` via the same `get_employee_id_for_user()` safety check Inventory Transactions already established (Sprint 5.1), refusing the action with a clear message rather than writing a `NULL DeletedBy` if the acting account has no linked `Employees` row. `POST /employee/products/<id>/restore` is a genuinely new route (Admin only, same RBAC as deactivate — Employees still only get Edit, matching the existing "Employees cannot delete products" rule extended to its soft-delete equivalent).

**Employee Products list** (Part 2/9): three pill tabs (All/Active/Inactive, `?status=`) above the existing search form, styled like `employee_nav.html`'s own `.active` link convention — not a new pattern. A hidden `status` field in the search form and an explicit `status=status` on every pagination link keep the active tab across searching and paging. New Status column (`.product-status-badge`, green *Active* / grey *Inactive* — a new page-scoped component, deliberately distinct from `.availability-badge` and `.stock-status-badge` per Component Isolation, since this describes lifecycle state, not stock). Inactive rows get `.is-inactive` (dimmed background/text, all actions still fully usable). Action column gains Deactivate (active rows) / Restore (inactive rows), Admin-only, each a plain `confirm()` dialog — the same lightweight pattern Delete Product already used, no new UI component. The confirm message is now **reason-aware** ("Deactivate this product? It will be hidden from customers but preserved for inventory history and invoices. Existing records will not be deleted.") and, per Part 8, **non-blockingly** appends a stock warning ("This product still has stock. Continue?") when `product.availability` indicates stock > 0 — computed from data the row already had, no new query.

**Product Details page**: mirrors the same status badge and Deactivate/Restore swap, plus a `.deactivation-note` banner (shown only when inactive) reading "This product was deactivated on {DeletedAt} by {DeletedByName}. It is hidden from the customer website but its history is preserved." — the first place in the app surfacing this audit trail, made possible by `get_product()`'s new `LEFT JOIN Employees`.

**Inventory Transactions block inactive products** (Part 7), enforced twice, client-side hint + server-side authority (the same split Sprint 5.1 established for negative-stock prevention):
- `get_products_for_transaction()` still returns inactive products (an employee searching for one should be told it's deactivated, not have it silently vanish as if it never existed) with a new `is_active` flag embedded per product; the searchable dropdown's label appends "(Deactivated)". Client-side, `updateStockPreview()` shows the exact required message ("This product has been deactivated. Restore it before performing inventory transactions.") and disables Review the moment an inactive product is selected.
- `apply_stock_transaction()` re-checks `IsActive` in the same `SELECT ... FOR UPDATE` row it already reads for the stock check, and raises the identical message as a `ValueError` — which already flows into the form's existing `errors.form` alert with no template change. Verified end-to-end: submitting a transaction for a deactivated product with the disabled button bypassed (direct `form.submit()`) was rejected server-side with zero `StockHistory` rows written and `stock_quantity` unchanged.
- Inventory Summary, Department/Category Summary, and the Low Stock/Out of Stock lists were deliberately left untouched — none of them go through `_build_product_filters`, so a deactivated product's stock still counts everywhere in Inventory (Part 7: "History must remain intact"). Verified: deactivating a product left the Inventory Summary's Total Products (315) and every other figure unchanged.

**Regression tested** (Part 10), all against the real dev database with an actual deactivate → verify → restore round trip, not just code inspection: Product CRUD (Add/Edit Product forms and their Department/Category comboboxes load unaffected), Department counts (customer 70→69 on deactivation, Employee Departments page stayed 70), Featured Products, Inventory Summary (unaffected by deactivation), Inventory Transactions (client + server block confirmed, zero stray writes), Product Images (Edit Product's image management section unaffected), Search (employee "All" search finds inactive products; customer search excludes them; product enquiry form shows "no longer available" for an inactive product), Pagination (customer Products page and Employee Products page both re-verified after the status/URL changes), Departments module. No console or server errors beyond the pre-existing, unrelated `/favicon.ico` 404.

**Dev-environment note, not a code change**: while testing, the local dev database's `admin` account password no longer matched what earlier sessions had used; it was reset to a new local-only value via `werkzeug.security.generate_password_hash` directly against the dev DB so testing could continue. This only affects the local development database, not any deployed environment, and is unrelated to the authentication code itself (untouched this sprint).

### Sprint 8 — Maintenance Mode & Deployment Hardening

Infrastructure/deployment sprint, not a business-feature sprint. Directly addresses the Sprint 7 deployment gap this doc already flagged under Deployment Lessons: new templates land on disk before Passenger restarts, so a stale worker can serve broken/partial pages for the gap between `git pull` and the restart actually taking effect. Maintenance Mode gives every future deploy and DB migration a safe window to close that gap. No schema change, no new table, no changes to authentication, and the independent Receipt Generator project was not touched.

**Config-based, deliberately not a database flag.** `config/maintenance.json` (`{"enabled": bool, "maintenance_key": str}`) is the single source of truth, read by `services/maintenance_service.py:get_maintenance_config()` **fresh on every call, with no in-process caching**. This was a deliberate choice, not an oversight: a DB-backed flag would itself depend on the database being reachable and schema-compatible, which is exactly the thing Maintenance Mode needs to protect against during a migration. A file also means an admin can flip maintenance state with a plain text edit, no SQL, no app code path, no risk of the flag write itself failing mid-migration. Reading fresh (rather than caching at import time) means the flag change takes effect on the very next request — verified locally by editing `maintenance.json` while `flask-dev` was already running and confirming the site flipped state without a process restart. Production still restarts Passenger as part of the documented deploy workflow (see DEPLOYMENT.md) for the same Sprint 7 stale-worker reason as everything else in a deploy, not because this flag specifically requires it.

**Committed template vs. gitignored live file.** `config/maintenance.example.json` is committed with safe defaults (`"enabled": false`, a placeholder key) as the onboarding template; the real `config/maintenance.json` is gitignored (see `.gitignore`) so that enabling/disabling maintenance directly on the server is never at risk of being overwritten by, or creating a merge conflict with, the next `git pull` — the same reasoning `.env` already follows in this codebase. `get_maintenance_config()` falls back to a safe disabled default if the file is ever missing or unparseable, so a fresh checkout that hasn't copied the template yet never accidentally locks customers out.

**Gate implemented once, in `app.py`, not per-route.** `enforce_maintenance_mode()` is a single `@app.before_request` hook — no route in `routes/customer.py` was touched. It gates on `request.blueprint != "customer"`, which is what makes "every customer-facing page returns 503" and "the Employee Portal must not be blocked" both true from one condition: `customer_bp` routes have no URL prefix and are the only blueprint that represents what a customer can reach, while `employee_bp`/`admin_bp`/`api_bp` (and `/health`, and `/static/...`, which all resolve with `request.blueprint is None`) fall straight through, untouched, regardless of maintenance state. This is also why the bypass **cannot** and does not depend on Employee login, per the sprint's explicit constraint — the check never looks at `session["Role"]`/`session["UserID"]` at all, only at `session["maintenance_verified"]`, a completely separate session key with no relation to employee authentication.

**Bypass**: `?maintenance_key=<value>` is checked via `verify_maintenance_key()` (`secrets.compare_digest`, constant-time; an empty configured key can never match anything, so a template `maintenance.json` that hasn't had a real key set can't be bypassed with an empty query string). On a match, `session["maintenance_verified"] = True` is set and every subsequent `customer_bp` request in that browser session skips the gate, matching "once verified, the entire customer site is accessible while maintenance remains enabled." Two properties fall out of the existing app config with zero new code: the session cookie is never made `permanent` anywhere in this codebase, so it's a normal browser-session cookie that already expires on browser close; and Employee `logout()` already calls `session.clear()`, which — as a side effect of clearing the whole session, not anything maintenance-specific — also drops `maintenance_verified` if it happened to be set in that same browser session.

**Banner**: `inject_maintenance_banner_state()` (`app.py`, a `@app.context_processor`) computes one boolean, `show_maintenance_banner` (true only when `request.blueprint == "customer"` AND maintenance is enabled AND the session is verified), and `templates/layout/base.html` conditionally includes `components/maintenance_banner.html` right after the navbar. Deliberately computed in Python and injected as a plain value rather than having the template read `session`/`request` itself — no other template in this codebase touches `session` directly (routes already pass explicit context variables instead, e.g. `dashboard()` passing `username=session.get("Username")`), so this keeps that convention rather than introducing a new one. Verified in-browser: the banner appears on Home and persists across a navigation to `/products` while bypassed, and is absent on `/employee/login` in the same browser session (Employee Portal pages never show it, since `request.blueprint` there is `"employee"`, not `"customer"`).

**Health endpoint**: `GET /health` (`app.py`, registered directly on `app`, not a blueprint — same pattern the existing debug-only `/routes` endpoint already uses) returns `{"status": "ok"}` via `jsonify`. Not gated by maintenance (its blueprint is `None`), and needs no database call — reaching this line only proves the WSGI process itself is up, which is exactly what "used after Passenger restarts" requires; it deliberately does not attempt a DB round-trip; that risk belongs to the smoke-test checklist (see DEPLOYMENT.md), not this endpoint.

**Branded error pages**: `templates/errors/403.html`, `404.html`, `500.html`, `503.html`, all registered via `@app.errorhandler(403/404/500/503)` in `app.py`, so they apply app-wide (Employee/Admin routes' existing `abort(403)` calls now render this page too, not Flask's default). None of the four pages render exception details, tracebacks, or any debug information — matching `FLASK_DEBUG=False` already being the production setting. 403/404/500 extend `layout/base.html` (so they carry the real navbar/footer, same as every other page in the app — "reuse the customer design system" taken literally) and share one component stylesheet, `static/css/components/error_page.css` (icon + status code + heading + message, centered white card — visually the same language as the existing `.enquiry-form-wrapper.enquiry-success` confirmation page, but its own additive classes, per Component Isolation, not a modification of that class). **503 was redesigned in Sprint 8 Review to deliberately NOT extend `layout/base.html`** — see "Sprint 8 Review" below for why and how.

**Regression tested**: Homepage, Products, Product Details, Categories, Contact, Search — all unaffected with maintenance off. With maintenance on: `/` returns HTTP 503 with the branded page (verified via `fetch('/').then(r => r.status)` in-browser, not just visually); `?maintenance_key=` with a wrong value stays on the 503 page; the correct key bypasses immediately and the bypass persists across a second customer page; `/employee/login` remains a normal 200 the entire time maintenance is on. `/health` returns `{"status":"ok"}` regardless of maintenance state. `/products/999999` (nonexistent product) renders the branded 404 page. No console or server errors beyond the pre-existing, unrelated `/favicon.ico` 404 already noted under Sprint 7.

**Deliberately not built**: no JavaScript was added anywhere in this sprint (the banner, gate, and error pages are all server-rendered); no CSRF/session-hardening work (still open under Phase 3 below, out of scope here); no automated test suite (out of scope here); no changes to `passenger_wsgi.py` beyond what DEPLOYMENT.md's workflow already assumes.

### Sprint 8 Review — Maintenance Page Redesign, Banner, Cache Headers, Health Endpoint, Dashboard Notice

A follow-up review pass on Sprint 8, not a new feature set. No schema change, no new route, no changes to `passenger_wsgi.py`, and the architecture established in Sprint 8 (config-based state, gate on `request.blueprint`, session-based bypass) is unchanged — every item below is a refinement on top of it.

**Maintenance page redesign — dedicated standalone screen, not a themed error page.** The original 503 page extended `layout/base.html` like every other error page, which meant it still carried the full customer navbar (Home/Products/Departments/Contact links, the live search bar) and footer link grid. On review, that undercuts the entire point of Maintenance Mode: a customer landing on it could still click "Products" or use the search bar, and — because every one of those links re-hits the same gate — would just land back on the identical page, which reads as "this specific link is broken," not "the whole site is down for maintenance," exactly the confusion Maintenance Mode exists to prevent.

Fixed by introducing **`templates/layout/minimal.html`**, a new, deliberately bare layout: same `<head>` boilerplate (fonts, Font Awesome, `base.css`) as `layout/base.html`, but no navbar include, no footer include, no Bootstrap JS bundle, and no `main.js` — nothing on the page can navigate anywhere or run any script. `templates/errors/503.html` now extends this instead of `layout/base.html`, and renders a full-bleed brand-gradient screen (`#1E4FA3` → `#1565A0`, the same gradient already used by `.dashboard-header` — reused, not a new brand color) with the logo, "Sridevi Enterprises," a wrench icon, "Scheduled Maintenance," the friendly message, and static (non-`tel:`/`mailto:`-styled-as-nav) contact text. New stylesheet: `static/css/components/maintenance_page.css`, intentionally **not** shared with `error_page.css` (403/404/500 keep their previous card-on-navbar look — those pages correctly imply "this one thing is missing/forbidden," a different message than "the whole site is offline," so they were deliberately left alone). **403/404/500 are unchanged by this review** — 404 was explicitly required to stay as-is and was verified pixel-for-pixel identical in-browser; 403/500 were left alone by the same reasoning, since nothing in this review asked for them to change.

`layout/minimal.html` is written as a general-purpose "dedicated screen" layout, not a 503-only file — reuse it for any future full-page, no-chrome screen (e.g. a splash/loading screen) instead of duplicating the `<head>` boilerplate again.

**Banner made deliberately louder.** The original banner was a low-key single-line notice using the same soft amber as the rest of the site's warning color. Restyled (`components/maintenance_banner.html` / `.css`) to a solid, high-contrast amber band (`#FDB022` background, dark brown text, bold uppercase "Maintenance Mode" title line via Font Awesome wrench + Poppins) with two explicit sentences — "Public visitors are currently receiving **HTTP 503**." and "You are viewing the site using the maintenance bypass." — instead of one soft-toned sentence. This is a template/CSS-only change: the underlying condition it's rendered under (`show_maintenance_banner` in `app.py`, unchanged) still guarantees customer-pages-only, bypass-session-only, never-public, never-Employee-Portal — verified again this review (see Regression Tested below), not just carried over from Sprint 8's original verification.

**No-cache headers on the 503 response.** `@app.errorhandler(503)` (`app.py`) now builds its response via `make_response()` instead of returning a bare tuple, and sets `Cache-Control: no-store`, `Pragma: no-cache`, `Expires: 0` before returning it. Scoped to this one handler only — no other route or error page was touched — so that a browser or intermediate proxy can never keep serving a cached maintenance page after an admin flips `config/maintenance.json` back to `"enabled": false`. Verified via `fetch('/').then(r => r.headers.get('Cache-Control'))` while maintenance was on: `no-store`, exactly as configured.

**`GET /health` expanded**, still with no database call (see Sprint 8's original reasoning — reaching the line only proves the WSGI process is up):

```json
{
    "status": "ok",
    "maintenance": false,
    "version": "Sprint 8"
}
```

`maintenance` calls the same `is_maintenance_enabled()` every other maintenance check already uses — no second code path. `version` is a new `Config.APP_VERSION` constant (`config.py`) — a plain string, bumped by hand per sprint/release, with no attempt to auto-derive it from Git (this app has no Git operations performed by its own tooling, per this project's own rule, and no existing version-stamping mechanism to hook into). Purpose: after a Passenger restart, a deploy can hit `/health` once and confirm both "the process is actually up" and "it's running the code/maintenance-state I expect," instead of needing a second request against a customer page just to check maintenance state.

**Maintenance configuration reload — re-verified, no code change needed.** Re-confirmed by reading `services/maintenance_service.py:get_maintenance_config()`: it opens and `json.load()`s `config/maintenance.json` fresh on every single call, with no module-level cache, no `functools.lru_cache`, and no read-once-at-import pattern anywhere in the file. Every caller (`is_maintenance_enabled()`, `verify_maintenance_key()`, the `/health` endpoint, the dashboard notice below) goes through this same function, so there is exactly one place state is ever read from and it is never stale within a running process. This was verified experimentally, not just by code reading, back in Sprint 8's original implementation (editing the file while `flask-dev` was already running flipped the site's behavior on the very next request, no restart) — this review re-ran that same check and confirmed it still holds after all of this review's other changes.

**Employee Dashboard maintenance notice.** `routes/employee.py:dashboard()` now also passes `maintenance_mode_enabled=is_maintenance_enabled()` (one new line, reusing the existing import) to the template. `templates/employee/dashboard.html` renders a `.maintenance-mode-alert` card — same amber palette as the customer-facing banner, so the two "you're in a maintenance window" signals read as one system — directly under the Welcome Card and above the Overview stats, `{% if maintenance_mode_enabled %}`-gated so it only exists in the DOM while maintenance is actually on. Reads: "Maintenance Mode Enabled / Customers currently receive HTTP 503. / The Employee Portal remains available. / Remember to disable maintenance after deployment." Deliberately dashboard-only, not added to every Employee Portal page — the dashboard is the page an employee has open by default during a deploy, and the sprint's own instruction named the Dashboard specifically.

**Regression tested (Sprint 8 Review)**: full re-run of Sprint 8's original checklist plus this review's new surfaces. Customer, with maintenance off: Homepage, Products, Categories, Contact all load unaffected. Employee, with maintenance **on**: logged in as `admin` and confirmed Dashboard, Products, Inventory Summary, Departments, Customers, and Enquiries all still load with zero server errors — the Employee Portal remaining fully usable through an entire maintenance window, not just the login page, was explicitly re-checked this time. Maintenance flow: `/` returns 503 with the new standalone page and the three no-store/no-cache/Expires headers (checked via `fetch()`, not just visually); a wrong `?maintenance_key=` stays on the 503 page; the correct key bypasses and the new louder banner renders on Home and persists across further customer pages; the banner is confirmed absent on `/employee/login` in the same bypassed browser session; `/products/999999` under an active bypass still correctly renders the **unchanged** 404 page (with the banner above it, correctly, since a 404 is still a customer page); `/health` returns the new three-field payload with `maintenance` correctly flipping between `true`/`false` as `config/maintenance.json` changes. The Employee Dashboard notice was confirmed absent with maintenance off and present with the exact required copy with maintenance on. No console or server errors beyond the pre-existing, unrelated `/favicon.ico` 404 already noted under Sprint 7.

**Dev-environment note, not a code change**: the local dev database's `admin` account password was reset to a new local-only value (same `werkzeug.security.generate_password_hash`-against-the-dev-DB approach already used and documented under Sprint 7 — Product Lifecycle Management) so this review could log in and verify the Employee Portal during an active maintenance window. Local development database only, unrelated to authentication code (untouched this review).

### Sprint 8 Bug Fix — Employee Login Was Not a Maintenance Bypass

QA testing found a real logic gap in `enforce_maintenance_mode()` (`app.py`): an already-authenticated Employee/Admin browsing the *customer* site (e.g. `/`, `/products`) while Maintenance Mode was on still received the branded HTTP 503 page, exactly like an anonymous visitor. This defeated one of Maintenance Mode's stated purposes — an employee verifying the live public site immediately after a deploy — by forcing them to also know and paste the separate `?maintenance_key=` on top of already being logged in, which the original design never intended to require.

**Root cause**: the gate's pass-through condition only ever checked `session["maintenance_verified"]` (the bypass-key session). It never looked at `session["UserID"]`, even though every Employee Portal route two lines away in `routes/employee.py` already treats that exact key as proof of a valid Employee/Admin login.

**Fix**: `enforce_maintenance_mode()` now lets a request through when **any** of three conditions hold:
1. Maintenance Mode is disabled (unchanged).
2. `session.get("UserID")` is truthy — an authenticated Employee/Admin session. **New.**
3. `session.get("maintenance_verified")` is truthy — a verified `?maintenance_key=` bypass session (unchanged).

Only a request satisfying none of the three — a fully anonymous visitor — still receives HTTP 503. This does **not** touch RBAC or the Employee Portal's own access control anywhere: `session["UserID"]` is read, never written, by this check, and no new route or session key was introduced. It only widens what an *already-authenticated* employee session is allowed to see on the customer site during a maintenance window — the Employee Portal's own routes were never gated by Maintenance Mode in the first place (see Sprint 8's original `request.blueprint != "customer"` short-circuit, unchanged).

**Banner condition updated to match.** `inject_maintenance_banner_state()` now shows the banner under the same two-condition OR (`maintenance_verified` or `UserID`), so a logged-in employee browsing the customer site without ever using a bypass key still gets the "public visitors are receiving 503" reminder — previously they'd have seen the live site with zero indication anything was unusual. The banner's second line was reworded from "You are viewing the site using the maintenance bypass" to "You are viewing the site via employee login or a maintenance bypass" (`templates/components/maintenance_banner.html`) so the copy is accurate for both paths through the gate, not just the key-based one.

**Regression tested**: anonymous visitor (logged out, no query param) → HTTP 503 with the standalone maintenance page, confirmed via `fetch('/').then(r => r.status)` → `503`. Employee login (`admin`, no `?maintenance_key=` anywhere in the session) → `/` and `/products` both return `200`, with the updated banner correctly rendering the "employee login or a maintenance bypass" copy. Anonymous + correct `?maintenance_key=` → still bypasses exactly as before, confirming the fix didn't regress the original bypass path. Employee Portal itself (`/employee/dashboard`) → unaffected, including its own Maintenance Mode notice card. No server errors in any of the four scenarios.

### Sprint 9 — UI Stabilization & Polish

A stabilization/polish pass across both portals, explicitly *not* a new-subsystem sprint — no schema change, no new route, no changed URL. Preceded by two scoped, read-only audits (general CSS/visual consistency, then a second pass targeted specifically at loading states, flash coverage, empty search results, pagination edge cases, missing feedback, mobile touch targets, and keyboard accessibility) so that only genuine, low-risk findings were implemented rather than cosmetic preference changes — most of the app (tables, modals, all five `confirm()` dialogs, theme color usage, pagination clamping on both customer and employee sides, and the searchable-combobox keyboard handling) came back from both audits already consistent and was deliberately left untouched. `templates/admin/*` and `routes/admin.py` were excluded from both audits and this sprint entirely — that blueprint is still an empty, unbuilt stub for the future administration sprint.

**Real bug fix — logout success message no longer persists on refresh/bookmark.** `routes/employee.py:logout()` previously redirected to `url_for("employee.login", logout_success=True)`, and `login()` read that query parameter to decide whether to show "You have been logged out successfully." Because it was a URL query string rather than a one-shot flash, bookmarking or refreshing `/employee/login?logout_success=True` re-showed the message indefinitely — the only message in the app that didn't behave like every other flash. Fixed by having `logout()` call `flash("You have been logged out successfully.", "success")` before its redirect, and removing the `logout_success`/`success_message` handling from `login()` and its duplicate custom `alert-success` block in `templates/employee/login.html` — the message now renders once, through the same global `components/flash_messages.html` include every other page already uses (`layout/base.html`), and is correctly gone on any subsequent request since Flask's flash queue is consumed on read. Login's own failure path (`error`, shown inline on the same POST response) was deliberately left untouched — it has no query-param/bookmark exposure, so there was no bug there to fix, and converting it too would have meant changing the route's POST→render flow to POST→redirect for no functional gain.

**Real bug fix — SQL `LIKE` search now escapes wildcard characters.** `_build_product_filters()` (`services/product_service.py`) and both `_build_enquiry_filters()`/`_build_customer_filters()` (`services/enquiry_service.py`) built their search pattern as `f"%{search}%"` with no escaping, so a literal `%` or `_` typed into any search box (Products, Enquiries, or Customers, customer-facing or employee-facing) was interpreted as a SQL wildcard and matched **every row** instead of doing a literal-text search — reproducible by pasting a stray `%` into any of these fields. Fixed with one small `_escape_like(value)` helper (backslash-escapes `\`, `%`, and `_` before the value is wrapped in `%...%`) duplicated identically in both service files, matching this codebase's established preference for a small amount of duplicated logic over a new shared module for something this size. Relies on MariaDB's default `sql_mode` (no `NO_BACKSLASH_ESCAPES`), which this project has never overridden. Verified live: searching `%` on `/products` now returns "Showing 0 products" (previously would have returned all 315+ rows); searching `_` correctly returns only the handful of products with a literal underscore in their name, brand, department, category, or model; a normal search term (`chair`) is unaffected (still 37 matches, highlighting and pagination intact).

**Loading-state gap closed on every write form that lacked one.** Before this sprint, only `product_form.html` and `inventory_transaction.html` disabled their Save/Confirm button and swapped in a `spinner-border` on submit; every other write path in the app had none. `templates/employee/department_form.html` (the only one of the three "reusable form" CRUD pages with zero `<script>` tags, despite doing a file upload), `templates/employee/login.html`, `templates/customer/enquiry_form.html`, and `templates/customer/contact.html` all gained the identical inline pattern (disable button, swap `innerHTML` to a spinner + "…ing" label) — the same convention this codebase already established, not a new one. `enquiry_form.html`'s script includes a null-check (`if (!form || !submitButton) return;`) since its form only exists in the page's `{% if product %}` branch. Verified end-to-end: a full valid Contact submission and a full valid product Enquiry submission both completed normally with no console errors; a Contact submission with an invalid email correctly showed the existing inline validation message and rendered a fresh, non-disabled button (a full-page re-render on a plain form POST naturally resets any client-side disabled state — no JS is needed to "undo" it).

**Login button now uses the standard `.btn.btn-primary` convention.** `templates/employee/login.html`'s Login button was the only primary form-submit button in the entire app using a custom gradient class (`.login-btn`) instead of Bootstrap's `.btn-primary`, which every other Save/Submit button already uses. The custom class and its hover-lift transform were removed; a small `.login-card button[type="submit"] { margin-top: 1rem }` rule preserves the original spacing.

**Empty-state consistency fixes on the two pages that had drifted from the rest of the app.** `templates/employee/products.html`'s "No matching products found" empty state was the one outlier among five sibling pages (Dashboard, Enquiries, Customers, Inventory's four lists) that all share one pattern (bare `<i>` icon, no wrapper div, optional `.empty-state-subtext` line) — it wrapped its icon in an extra `<div class="empty-state-icon">` and had no subtext. Now matches its siblings exactly, plus a subtext line ("Try adjusting your search or filters."). `templates/customer/categories.html` had the least-polished empty state on the whole customer site — both its "no departments configured yet" and "no search matches" states were bare gray `<p>` text with no icon, in contrast to the Products page's much richer empty state. Both now render an icon (`fa-shapes` / `fa-magnifying-glass`, reusing icons already used elsewhere on this same page) plus the existing message, styled via two new rules in `categories.css`. The client-side live-search toggle (`initCategorySearch()` in `main.js`) needed no change — it only ever toggles the `d-none` class on the whole element, never touches its inner markup.

**Customer-site mobile touch targets brought to the same ~44px minimum Sprint 7 already established for the Employee Portal.** That earlier sprint's audit was explicitly Employee-Portal-only; the customer site never got an equivalent pass. Three elements were found and fixed, each scoped to its existing mobile media query so desktop sizing is untouched: the homepage Featured Categories Slider's `.slider-arrow` (`categories.css`, used by `templates/components/categories.html`) shrank from its normal 44px down to 36px under `max-width: 768px` — now stays at 44px on mobile too. The Products search field's clear-× button (`.search-bar-clear`, `static/css/components/search.css`, shared globally with the navbar search) was a fixed 28px with no mobile override anywhere — now gets a new `@media (max-width: 575.98px)` block bumping it to 44px, matching the breakpoint `products.css`'s own pagination touch-target fix already uses; desktop stays 28px, confirmed via computed-style check at both viewport sizes. The mobile filter-drawer's close button (`templates/customer/products.html`, Bootstrap's unstyled default `.btn-close`, ~24px) — the primary way to dismiss the drawer on a phone — now has a scoped `.filter-drawer .offcanvas-header .btn-close { width: 44px; height: 44px; padding: 0 }` rule in `products.css`; scoped to `.filter-drawer` specifically (rather than a global `.btn-close` override) so it can't affect the flash-message dismiss button or any Bootstrap modal's close button elsewhere in the app. All three verified via computed-style checks at a 375px viewport (44×44px) and confirmed unchanged at desktop width.

**Deliberately not changed** (found during audit, judged cosmetic/low-value or already a deliberate convention, per the sprint's explicit "no architectural changes, no cosmetic preference changes" instruction): hand-rolled notice boxes (`.invoices-unavailable`, `.deactivation-note`) left as-is rather than folded into Bootstrap `alert` classes; `.action-link` vs. `.btn-sm` row-action style difference between Products/Departments and Enquiries/Customers; `.category-grid-card`'s 18px border-radius vs. the customer site's 14px norm elsewhere; `employee_nav.html`'s older `current_page`-variable active-state mechanism vs. `navbar.html`'s `request.endpoint`-based one; `main.js` loading harmlessly on employee pages that never use it; `static/css/base.css` (0 bytes, loaded on every page) — the user confirmed this is intentionally reserved for future application-wide styles and should not be repurposed or have its `<link>` removed.

**Testing note — credential entry is out of scope for automated testing in this environment.** Every fix that didn't require an authenticated Employee/Admin session was verified live via the dev server (Home, Products search — including the `%`/`_`/normal-term cases above — Product Details, Categories, Contact, product Enquiry, Login's failure path, and the `/employee/login?logout_success=True` bookmark scenario, which now correctly shows no message at all). Fixes that require a live login (Dashboard, Products, Inventory, Customers, Enquiries, Departments, Product Images, Inventory Transactions, and the successful-login/logout round trip itself) were verified by full code review and a Python syntax/compile check instead — the assistant's safety policy blocks automated credential entry into a login form even against a throwaway local dev account, so these were not exercised end-to-end in a browser this sprint. A quick manual click-through of those pages (particularly the Department form's new Save spinner and a real login → dashboard → logout round trip) is recommended before considering this sprint fully verified.

### Sprint 10 — Administration Tools

Gives an Administrator operational control over Maintenance Mode from inside the Employee Portal, replacing manual edits to `config/maintenance.json` over SSH. No schema change, no new blueprint, no new CSS file, no JavaScript. The architecture established in Sprint 8/Sprint 8 Review (config-based state, `request.blueprint` gate, session-based bypass, fresh-read-every-call) is entirely unchanged — this sprint only adds a write path and a dashboard status display on top of it.

**Not a Manager role.** The sprint brief referred to "Manager" as a permission tier, but `Users.Role` only ever has three values — Customer, Employee, Admin (see RBAC) — and "Manager" only exists as an `Employees.Designation` (job title), which this codebase explicitly forbids using for authorization (see "Authorization vs. Job Designation"). Implemented as Admin (toggle) vs. Employee (view-only) using the existing Role check, not a new role.

**`services/maintenance_service.py:set_maintenance_enabled(enabled, changed_by)`** is the single write path `config/maintenance.json` goes through. It always reads the current file first and carries `maintenance_key` forward unchanged, so toggling Enabled/Disabled can never reset or blank the configured bypass key. It also stamps `last_changed` (ISO timestamp) and `changed_by` (the acting Admin's `Username`) — two new keys added to the config schema, both `None`/absent-safe for a `maintenance.json` that predates this sprint or was hand-edited on a server. Written atomically (`tempfile.mkstemp` in the same directory + `os.replace`) so a request reading the file mid-write can never see a partially-written document. `get_maintenance_config()`'s existing fresh-read-every-call behavior (no caching) is unchanged — `is_maintenance_enabled()` and `verify_maintenance_key()`, and therefore `app.py`'s gate/bypass/banner/`/health` logic, needed zero changes. `config/maintenance.example.json` (the committed onboarding template) gained the same two keys, both `null`.

**Single endpoint, not enable/disable pairs.** `POST /employee/maintenance` (`routes/employee.py:update_maintenance()`) takes a `state` form field (`"enable"`/`"disable"`) rather than two separate routes, per the approved architecture. Admin-only via the same `session.get("Role") != "Admin"` guard already used by Deactivate/Restore Product and Delete Image — Employees get a 403 if they ever POST here directly, not just a hidden button. An unrecognized `state` value is a 400, not a silent no-op. On success: flashes through the existing global flash mechanism, redirects to the dashboard. Takes effect immediately — no Passenger restart, no reload trick — because the read side was already cache-free.

**Website Status card**, added to the Employee Dashboard's existing "Operations" → **System Status** panel (`templates/employee/dashboard.html`) — extended in place, not a new panel, reusing `.info-panel`/`.status-list`/`.status-item`. Five lines, in order: Website Status (Online / Maintenance, from `maintenance_mode_enabled`), Database Connected (unchanged `db_connected`, computed the same way it always was — reaching that line in `dashboard()` after `get_product_count()` already proves it), Health Endpoint (new `health_ok`, deliberately the *same* liveness signal `GET /health` itself reports — not a second, different check, per "avoid unnecessary complexity"), Maintenance Mode: Enabled/Disabled with a `Since <date> by <employee>` metadata line when available, and Version (`Config.APP_VERSION`, bumped to `"Sprint 10"` this sprint — the existing "bump by hand per release" convention from Sprint 8 Review; **superseded in v1.0 Sprint 11 (RC-7), which replaced the per-sprint labels with the semantic version `"v1.0.0"`** — the card itself is unchanged, it simply renders whatever `Config.APP_VERSION` holds). Status icons reuse the Inventory Overview's existing healthy/amber/red palette (`#067647`/`#B54708`/`#B42318`) via two small new modifier classes (`.status-icon-warn`, `.status-icon-bad`) rather than inventing new colors. The pre-existing "Catalog Available" and "Employee Logged In" lines were dropped — they weren't part of the required five and duplicated information already shown elsewhere (`catalog_loaded`, the now-unused twin of `db_connected`, was removed from `dashboard()` entirely rather than left as dead code).

**Admin-only toggle**, rendered `{% if role == 'Admin' %}` directly under the status list in the same panel: one form, its hidden `state` value and button label/color flipping with the current state (amber "Enable Maintenance" when disabled, outline-red "Disable Maintenance" when enabled) — a single toggle, not two always-visible buttons, matching the single-endpoint design. Same plain-`confirm()` pattern already used by Deactivate/Restore Product, with maintenance-specific wording ("Customers will immediately receive HTTP 503..." / "...immediately regain access..."). Employees see the identical five-line status list with no form at all — not a disabled/greyed-out button, the control doesn't exist in their rendered HTML.

**Audit-log foundation, not an audit log.** Every state change already funnels through the one `set_maintenance_enabled()` call, and `last_changed`/`changed_by` are already captured — a future audit-log feature only needs to add a persistence call inside that one function; no route or template changes would be needed. No log table or file was built this sprint, per the brief's explicit instruction.

**`admin_bp`/`templates/admin/*` left untouched.** This empty stub blueprint (three 0-byte templates, zero routes, no nav link) was explicitly out of scope per the approved architecture — its natural future scope (Employee CRUD, Role Management, per "Admin Permissions" → "Future system administration") is bigger than one maintenance toggle. See Future Roadmap below.

**Regression tested** against a live dev server: Customer (Home, Products, Product Details, Categories, Contact) all 200 with maintenance off; anonymous visitor gets the unchanged standalone 503 page with maintenance on; `/employee/login` stays 200 throughout; `/health` reflects live `maintenance`/`version` state. Because this sprint's writes/authenticated views can't be exercised through the login form (see the standing testing-note above), the toggle and RBAC were verified with Flask's test client, setting `session` directly in a `session_transaction()` — never touching a password field — covering: anonymous POST redirects to login; Employee POST is 403; Employee dashboard renders the status list with no toggle form; Admin enable/disable both succeed, flash, persist `changed_by`/`last_changed`, and flip the button; an invalid `state` value is 400. 27/27 automated checks passed. Employee Portal regression (Products, Inventory, Customers, Enquiries, Departments, Inventory Transactions) was not touched by this sprint's changes and was covered by the Sprint 9 audit already on file.

### Sprint 11 — Release Candidate (v1.0.0)

The final sprint before v1.0.0. **No new features.** Stability, reliability,
documentation, and production readiness only. Preceded by a full read-only audit
that classified every finding as must-fix / recommended / future, so only
approved items were implemented.

**RC-1 — Fresh-install validation.** README and DEPLOYMENT told installers to
import schema files `001` through `009`; `010_create_departmentimages.sql` and
`011_alter_catalog_add_soft_delete.sql` had shipped since. Following the docs
literally produced a database with no `DepartmentImages` table and no
`Catalog.IsActive` — against which essentially every page fails. Fixed, and §1.4
gained a per-file table plus a post-import verification step.

Rather than trusting the corrected docs, a **fresh-install simulation** was built:
create an empty database, apply all 11 files in order, compare the result against
the working database structurally (`information_schema` columns, indexes, foreign
keys), then boot the real Flask app against it. That found two further bugs no
documentation review would have:

- **Empty-catalog 500.** `get_inventory_summary()` used bare `SUM(CASE …)`. An
  unfiltered aggregate over an empty table returns one row with `COUNT(*) = 0`
  but every `SUM()` as `NULL`, so `int(None)` raised — **a brand-new install had
  a 500 on both the Employee Dashboard and Inventory Summary until the first
  product was added.** Fixed with `COALESCE(…, 0)`. `_get_inventory_group_summary()`
  needs no equivalent fix: it is a `GROUP BY`, so a group only exists if it has rows.
- **Table-name casing.** `001_create_catalog.sql` created `` `catalog` `` in
  lowercase while every other schema file uses PascalCase and every query says
  `Catalog`. Invisible on Windows/macOS (`lower_case_table_names=1` folds names);
  on Linux, the deployment target, the default is `0` and names are
  case-sensitive, so a fresh install would fail on every page. Renamed to
  `Catalog`. Affects newly created databases only.

**Rule established:** adding a `0NN_*.sql` file and updating DEPLOYMENT.md §1.4
are one change, not two — and an install is only proven by installing it.

**RC-2 — Business configuration.** The showroom's address, phone, email, website,
and hours were hardcoded in three places and had drifted apart (two different
email addresses, two different sets of business hours). They now come from
`Config.BUSINESS_*` via a new `inject_business_details()` context processor in
`app.py`, consumed by the footer, the Contact page, and the standalone 503
Maintenance screen.

A context processor rather than route context, for a concrete reason: the 503 page
is rendered by `@app.errorhandler(503)` and never passes through a view function,
while the footer is included sitewide so per-route passing would mean touching
every route. `BUSINESS_PHONE_HREF`/`BUSINESS_WEBSITE_HREF` are derived in
`config.py`, so each detail is configured once. **Every value may be empty, and
each line renders only when set** — an unconfigured deployment shows nothing
rather than plausible-looking fake contact details.

**RC-3 — `/compare` removed.** The placeholder route returned a bare
`<h2>Compare - Coming Soon</h2>` with no layout at a public URL, contradicting
this project's own "do not commit placeholder pages" testing policy. Route and
both leftover nav placeholder comments deleted; `/compare` now falls through to
the branded 404. No redirect, nothing left to reactivate.

**RC-4 — Product Details mobile overflow.** Bootstrap's `.g-5` sets
`--bs-gutter-x: 3rem`, giving `.row` a `margin: 0 -24px` against a `.container`
with only 12px of padding — so the row hung 12px past the viewport on each side
below 576px. The row has no background, so nothing looked wrong; it silently
widened `scrollWidth` and the whole page scrolled sideways. Fixed with one scoped
rule in the existing `max-width: 991.98px` block:

```css
.product-details-page .row.g-5 { --bs-gutter-x: 1.5rem; }
```

Only `--bs-gutter-x` is reset — `--bs-gutter-y` stays at 3rem, so vertical spacing
is unchanged. Scoped to the `lg` breakpoint because that is where these
`.col-lg-6` columns stop sitting side by side; once stacked, the horizontal gutter
has no visual job, which is what makes the change inert rather than cosmetic.
Verified: column content lands on identical pixels before and after, and desktop
never sees the rule.

**RC-5 — Application logging.** The application previously logged nothing at all,
and several write paths caught exceptions, showed a generic "please try again",
and discarded the error. `configure_logging()` (`app.py`) attaches one formatted
handler to the **root** logger, so `logging.getLogger(__name__)` in `routes/` and
`services/` propagates into it. Format:
`timestamp · level · [module:pid] · message`. Destination is **stderr**, which
Passenger captures into the cPanel error log — no writable directory, no rotation
story on shared hosting.

Configured **before anything touches `app.logger`**: Flask only attaches its own
default handler when it finds none up the hierarchy, so root-first is what
prevents every record being emitted twice. Level from `Config.LOG_LEVEL`
(default INFO), with an unrecognised value falling back rather than raising.

All 20 exception handlers now either log or re-raise to a caller that logs — none
are silent. Level policy: ERROR for failed writes (with traceback), WARNING for
degraded-but-handled and site-offline events, INFO for successful writes and state
changes. **Read-only page views log nothing**, so anything in the log is a write,
a failure, or a state change.

**Customer personal data is never logged.** A failed enquiry — the most
business-critical failure in the application, since it is a silently lost sales
lead — records the product id and the database error, but not the customer's name,
phone, email, or message. Server logs on shared hosting are a weaker place to hold
contact details than the database is. The trade-off is explicit: you learn that a
lead was lost and why, not who it was.

**RC-6 — Session cookie hardening.** `SESSION_COOKIE_HTTPONLY = True`,
`SESSION_COOKIE_SAMESITE = "Lax"`, and `SESSION_COOKIE_SECURE` defaulting to
`True` with an explicit `SESSION_COOKIE_SECURE` env-var opt-out.

**`SESSION_COOKIE_SECURE` is deliberately not derived from `FLASK_DEBUG`.** That
is the conventional idiom and it would be wrong here: this project runs
`FLASK_DEBUG=False` in local development too, so `not DEBUG` would look correct
and silently mean "production" on every developer machine. Secure-by-default means
a deployment that forgets the variable is secure; only an explicit opt-out is
insecure, and `app.py` logs a WARNING on every worker start while it is disabled.

`Lax` rather than `Strict`: Strict also withholds the cookie on cross-site GET
navigation, so an employee opening a bookmark or emailed link would land
apparently logged out, then appear logged in after one internal click — a
confusing failure for no extra protection. `ProxyFix` is what makes `Secure` work
behind HostyCare's TLS-terminating proxy at all.

Verified in a real browser that `http://localhost` is treated as a secure context,
so secure-by-default does **not** break local HTTP development.

**RC-7 / RC-9 — Version and documentation.** `Config.APP_VERSION` moved from the
interim per-sprint labels to `"v1.0.0"`, flowing automatically to `GET /health`
and the Dashboard System Status panel. README rewritten for the real v1.0 feature
set with a Known Limitations section; `CHANGELOG.md` and `RELEASE_NOTES.md`
created; DEPLOYMENT.md's `/health` examples genericised to `<Config.APP_VERSION>`
so they cannot go stale again.

**RC-8 — CSRF: deferred to v1.1** by explicit decision. See Planned Roadmap >
Phase 3 for the full reasoning, what mitigates it today, and what v1.1 should do.

**Deliberately not done this sprint** (recorded so a future reader does not
re-open them as oversights): branded 400/405/413 pages, customer-site touch
targets below 44px, `_escape_like` deduplication, database connection pooling,
missing indexes, and removal of `restructure_project.py` and the dead
`static/images/categories/*.jpg` stubs. All are logged under v1.1 above.

### Sprint 12 — Production Stabilization (v1.1)

First sprint after the v1.0.0 release, on the `v1.1-development` branch.
**Deliberately not a feature sprint** — no CSRF (see below), no Invoice
Generator work, no Admin Settings. Preceded by a full read-only audit against
v1.0.0's actual code (not just its documentation) that classified every
technical-debt item from RC-11 as HIGH VALUE / LOW VALUE / SAFE TO DEFER /
SHOULD NOT BE TOUCHED; only the HIGH VALUE items were implemented.

**`.env.example` business-details drift, found and fixed.** The v1.0.0 RC
commit's `.env.example` had been edited to carry what read as the real
showroom's address, phone, and email (a specific Puttur/Tirupati-district
address, a real-looking phone number, an `.in` domain) instead of the
generic placeholders DEPLOYMENT.md §7.1 already tells an operator to search
for. Not a secret leak — this is public storefront contact information,
the same category of data the footer/Contact page/503 screen already
display to every visitor — but it silently broke §7.1's own verification
step: searching for `123 Business Road` etc. could never fail, even against
a genuinely misconfigured deploy, because the "placeholder" already looked
like real, specific data. Reverted `.env.example` to the generic
placeholders §7.1 already expects (`123 Business Road`, `+91 98765 43210`,
`info@sridevienterprises.example`, `www.sridevienterprises.example`) — no
DEPLOYMENT.md change was needed, since its checklist already named exactly
those strings; the drift was one-directional. The real `.env` (gitignored,
never touched by this sprint) is unaffected.

**Favicon added**, closing the `base.html` TODO open since the project's
early days. Reuses the existing `static/images/logo.png` (1024×1024 RGBA)
directly as a PNG favicon (`<link rel="icon" type="image/png" ...>`) rather
than generating a separate `.ico` — modern browsers render a PNG favicon
natively, and this avoids adding an image-processing step or a new binary
asset for a single icon. Added to both `layout/base.html` and
`layout/minimal.html` (the 503 page's standalone layout), so the tab icon
is consistent even during a maintenance window. The SEO-meta-tags half of
the original TODO comment is untouched — still explicitly out of scope
(SAFE TO DEFER per this sprint's classification).

**Branded 413 page added**, matching 403/404/500/503's shared
`error_page.css` component and copy tone (`templates/errors/413.html`,
registered via `@app.errorhandler(413)` in `app.py`). Reachable whenever a
request exceeds `Config.MAX_CONTENT_LENGTH` (100MB) — realistically, an
employee's product/department image upload. 400 and 405 remain unbranded
(Werkzeug's default page) — explicitly out of scope this sprint, since
neither is reachable from a normal user action the way an oversized upload
is. Verified end-to-end with a real 101MB POST against the running dev
server (`POST /employee/login HTTP/1.1" 413 -` in the log) and via Flask's
test client (status 413, body contains the branded copy); confirmed 405
still returns Werkzeug's default page and 404 is unaffected.

**Confirmed-dead assets removed**: `static/images/products/placeholde.webp`
(0 bytes, a typo'd filename, unreferenced anywhere) and
`placeholder.webp.png` (also unreferenced — the real, in-use placeholder is
`static/images/placeholder.png`, one level up, untouched); and the four
0-byte `static/images/categories/{electronics,furniture,miscellaneous,utility}.jpg`
stubs already documented as superseded by Department Image Management (see
"Category Image Fallback" above) — confirmed via grep across
`.py`/`.html`/`.css`/`.js` that nothing references any of the six files
before deleting them. **`.hero-buttons` was not removed** — grepping for it
found it no longer exists anywhere in `home.css` or any template, so the
"unused dead CSS" this doc's Customer Experience Audit section flagged has
already been removed at some point since that note was written; that note
is now stale but was left as-is rather than rewriting Sprint 5's history.
`restructure_project.py` and `admin_bp`/`templates/admin/*` were
deliberately left untouched, per this sprint's explicit scope.

**Migration `012_add_performance_indexes.sql` added** — indexes on
`Catalog.Department`/`category`/`brand` and
`ProductImages`/`ProductDetails.ProductID`, the columns behind every
Products-page filter and every product-detail lookup, which had nothing but
a primary key before this file (see RELEASE_NOTES.md "Minimal indexing").
Purely additive: no new table, no column change, no data change. Verified
two ways against the local development database only (production was never
touched): applied directly against the existing ~315-row `Catalog` and
confirmed via `SHOW INDEX`; and via a full fresh-install simulation
(`DROP`/`CREATE DATABASE`, then all 12 files in order into an empty
database) confirming a brand-new install ends up with the same 9 tables,
the same `IsActive`/`DeletedAt`/`DeletedBy` columns, and all five new
indexes — the same simulation technique Sprint 11 RC-1 introduced.
README.md, DEPLOYMENT.md §1.4 (table, prose, and the `SHOW INDEX` addition
to its verification step), and `database/README.md` all updated to say
`001` through `012`.

**Full regression pass**, in place of a live login-form click-through (per
this project's standing testing-note — credential entry into a login form
stays out of scope for automated testing here). Customer pages (Home,
Products, Product Details, Categories, Contact) verified live via a running
`flask-dev` instance: 200s, no console errors, no requests to any of the
six just-deleted files. RBAC, Maintenance Mode's full state machine (anonymous
blocked with the standalone 503 + no-cache headers, employee-session bypass,
valid/invalid `?maintenance_key=`, `/health` and static assets unaffected,
Employee Portal fully usable throughout, Dashboard notice card, Admin-only
toggle reachable and correctly 403'd for a plain Employee), `/health`,
and session cookie flags (`Secure`/`HttpOnly`/`SameSite=Lax` all confirmed
`True`/`True`/`Lax`) were verified with Flask's test client and
`session_transaction()` — the same technique Sprint 10 established. The
Maintenance Mode checks used `unittest.mock.patch` on
`is_maintenance_enabled()`/`get_maintenance_config()` rather than writing
to the real `config/maintenance.json`, so the live file was never touched
(confirmed by its unchanged mtime after the run). Mobile widths 320/375/425/768/1024
checked on Products, Product Details, and Categories via
`scrollWidth`/`clientWidth` comparison — no horizontal overflow at any
width. **Screenshots could not be captured this sprint** — the Browser
pane's screenshot tool could not composite frames in this session
(environment limitation, not a rendering defect); all of the above was
verified through status codes, response bodies, and computed layout
metrics instead.

**Not done, unchanged from v1.1's existing deferral list**: CSRF protection,
`restructure_project.py` removal, SEO metadata, broad asset optimization,
`admin_bp`/Admin Settings, Invoice Generator integration. See "v1.1 —
Deferred From v1.0.0" below, updated to drop the two items this sprint
completed (branded 413, missing indexes).

### WhatsApp Click-to-Chat (Stage 1 + Stage 2)

Additive customer-contact feature using plain `wa.me` click-to-chat links.
**No WhatsApp Business/Cloud API, no token, no webhook, no database table,
no migration, no new dependency, no JavaScript.** `Config.APP_VERSION` was
deliberately left at `v1.1.0`.

- **Configuration** — `WHATSAPP_BUSINESS_NUMBER` and optional
  `WHATSAPP_DEFAULT_MESSAGE` in `.env`, read in `config.py`. The owner sets
  the number; it is never hardcoded in a template or source file and is never
  logged. `config.py:_whatsapp_number()` requires international format with a
  leading `+` (then 8-15 digits) and returns `""` otherwise.
  `Config.WHATSAPP_NUMBER == ""` is the single off switch: no button and no
  `wa.me` link is rendered anywhere. A set-but-invalid value logs a startup
  warning; the startup line reports `whatsapp=enabled|disabled`.
- **Link building** — `services/whatsapp_service.py` (`build_whatsapp_url`,
  `build_product_enquiry_url`). Messages are percent-encoded with
  `urllib.parse.quote(..., safe="")`.
- **Number kept out of page HTML** — the buttons never link to `wa.me`
  directly. They link to `customer.whatsapp_chat` (`/whatsapp`) and
  `customer.product_whatsapp` (`/products/<id>/whatsapp`) in
  `routes/customer.py`, which 302-redirect to the `wa.me` URL with
  `X-Robots-Tag: noindex, nofollow` and `Cache-Control: no-store`; anchors
  carry `rel="nofollow"`. Both routes 404 when unconfigured, and the product
  route 404s for inactive/unknown products. They are on `customer_bp`, so
  Maintenance Mode gates them too. A clicking customer still sees the number;
  this only keeps it out of page source and away from scrapers.
- **Stage 1, floating button** — `templates/components/whatsapp_button.html`
  + `static/css/components/whatsapp_button.css`, included by
  `layout/base.html` only when `whatsapp.show_floating` is true
  (`app.py:inject_whatsapp()`): a valid number is configured **and**
  `request.blueprint == "customer"`. The blueprint check is what keeps it off
  the Employee Portal, Invoice Generator, and login page, which share
  `base.html`. The 503 screen uses `layout/minimal.html` and never includes it.
  `z-index: 1030` keeps it under Bootstrap's offcanvas filter drawer and modals.
- **Stage 2, product enquiries** — `routes/customer.py:product_details()`
  passes `whatsapp_product_url`; `customer/product_details.html` renders an
  "Enquire on WhatsApp" button beside the unchanged "Send Enquiry" button.
  The existing enquiry form and `Enquiries` workflow are untouched, and a
  WhatsApp enquiry is **not** recorded in the database.
- **Public-price rule** — the product message contains the public product
  name and public product-page URL only. `build_product_enquiry_url()` takes
  two plain strings, not a product dict, so a price, stock count, or GST value
  cannot be passed in. Keep it that way.

**Out of scope until explicitly approved**: WhatsApp Business Platform /
Cloud API, automated replies, webhooks, chatbot/AI support, conversation
tracking, an employee-editable number setting.

---

# 3. Architecture & Conventions

## Layered Architecture

The project follows a layered architecture:

Routes → Services → Database Helper → MariaDB

Rules:

Routes
- Handle requests
- Return responses
- Never contain SQL

Services
- Business logic
- Validation
- SQL Queries

Database (`database/db.py`)
- Execute SQL
- Return results
- No business logic

Never bypass this architecture.

## Write Operation Pattern

Any feature that writes to more than one table, or combines a database write with a filesystem write (e.g. product images), must follow this sequence:

Validate → Begin Transaction → Database Write → Filesystem Write → Database Metadata → Commit

On any failure: Rollback Database → Delete Uploaded Files → Return Error

Use `database/db.py`'s `transaction()` context manager (yields a connection, commits on success, rolls back on any exception). Keep all SQL and orchestration in the service layer; `database/db.py` stays mechanical only.

First applied in Add Product (`services/product_service.py:create_product`, `services/image_service.py`).

Refinement used by Edit Product (`services/product_service.py:update_product`) and Delete Product (`services/product_service.py:delete_product`): when a write replaces or removes an existing file, perform the filesystem change only AFTER the transaction commits, never before. On failure, only files newly written during this request are cleaned up; existing files are untouched, so a mid-write failure can never destroy a still-referenced image.

## Role-Based Access Control (RBAC)

### Roles

Three user roles exist: Customer, Employee, Admin. No additional roles should be introduced unless explicitly approved.

Approved exception (Dec 2026): GeM access is a per-employee grant on top of the Employee role, not a new role - see "GeM Orders" below.

### Customer Permissions

Customers can: Browse website, View products, View product details, Search products, Submit enquiries.

("Compare products" was listed here historically. Product Comparison has never been implemented and its placeholder route was removed in v1.0 Sprint 11 — see Product Comparison under Customer Website. It stays out of this list until the feature actually exists, so this section describes real permissions rather than intended ones.)

Customers cannot: Access employee portal, Edit products, Manage data.

### Employee Permissions

Employees can: Login, Access dashboard, View products, Add products, Edit products, Upload product images, View customer enquiries, View/add/edit vendors (without bank details).

Employees cannot: Delete products, Delete product images, Manage users, Access admin settings.

### Admin Permissions

Admins have unrestricted access — everything an Employee can do, plus: Delete products, Delete product images, Manage employees, Manage users, Future system administration.

### Authorization Rules

Every protected route must validate user role.

- Customer Routes: Public
- Employee Routes: Employee, Admin
- Admin Routes: Admin only

Never rely on hidden navigation buttons for security. Every route must verify permissions.

### Authorization vs. Job Designation

`Users.Role` represents permission groups only. Allowed values: Customer, Employee, Admin.

`Employees.Designation` represents the employee's job title (examples: Administrator, Manager, Sales Executive, Accountant, Warehouse Staff) — for display and business information only. Designation must never be used for authorization. RBAC is based solely on `Users.Role`.

## Password Management

Added in the Password Management cycle (unreleased; `APP_VERSION` unchanged). Code: `services/password_service.py`, `services/csrf_service.py`, `services/email_service.py`, routes in `routes/employee.py` / `routes/admin.py`, tests in `tests/test_password_management.py`.

- **Storage**: Werkzeug `generate_password_hash` / `check_password_hash` only. All accounts were already hashed (`scripts/migrate_password_hashes.py`); there is **no plaintext fallback** — a plaintext row cannot log in. Check a server with the read-only `scripts/check_password_storage.py` (counts only). Never bulk-convert or reset passwords without explicit approval.
- **Login identifier**: username OR registered email (`services/auth_service.py: find_login_account`). Username is matched first, exactly as before; an email is matched trimmed and case-insensitively, and an email shared by more than one account matches nothing (those users log in by username). Failed-login limits count against the resolved account, so username and email guesses share one limit.
- **Policy**: 12–128 characters; not only spaces; not one repeated character; not on a small common-password list; must not contain the username; must differ from the current password (on change).
- **Pages**: `/employee/account/password` (Change Password, Employee + Admin), `/employee/forgot-password`, `/employee/reset-password/<token>` (landing; moves the token into the session and redirects) → `/employee/reset-password`, and Admin-only `/admin/employees` with "Send reset link".
- **Reset tokens** (`PasswordResetTokens`, migration 016): `secrets.token_urlsafe(32)`, SHA-256 stored, 30-minute expiry (`Config.PASSWORD_RESET_TOKEN_MINUTES`), single use (`SELECT … FOR UPDATE` + guarded `UPDATE`), a new token revokes older unused ones, and redemption requires `Users.Role` to still equal the token's `UserRole` — Employee and Admin tokens are not interchangeable. `InitiatedByUserID` is the audit trail for Admin-assisted resets.
- **Enumeration**: Forgot Password always shows the same message; email is sent on a background thread so response time does not reveal whether an address exists. An address shared by several accounts sends nothing (logged as a warning).
- **Admin-assisted reset**: only Employee-role targets, never self; refused with a reason shown to the Admin when the employee has no employee record, no email, an invalid email, or an email shared with another account. Admins never see or set a password or the link.
- **Add Employee** (`/admin/employees/add`, `services/employee_account_service.py`): Admin-only. Creates `Users` (Role always `Employee`) + `Employees` rows with a random, never-revealed password hash, then emails a "welcome" set-password link (same 30-minute single-use token, `InitiatedByUserID` = the Admin). No password field exists. Requires email to be configured (refuses otherwise, creating nothing). Username: 3–50 chars of letters/digits/`._-` (no `@`, so it can't be confused with an email at login), unique case-insensitively. Email: required, valid, unique across Employees and not equal to any username. If the welcome email fails, the account is kept, the link revoked, and the Admin told to use "Send reset link" later.
- **Session invalidation** (`Users.SessionEpoch`, migration 015): stored in the session at login, checked by `app.py: enforce_session_epoch()` on every request; a password change or reset increments it, ending every existing session for that account. Missing epoch in an old session counts as 0.
- **Rate limits** (`AuthThrottle`, migration 017; DB-backed because Passenger runs several workers): failed login 10/15 min per username and 30/15 min per IP; reset request 3/h per email and 10/h per IP; reset submit 10/15 min per IP; wrong current password 5/15 min per user; Admin-initiated reset 3/h per target; wrong Admin password on Invoice Number Settings 5/15 min per Admin.
- **CSRF**: `csrf_service.csrf_protect` on login and every password form; `{{ csrf_token() }}` is a global template function. To extend app-wide later, add the hidden field to the remaining forms and call `validate_csrf()` from an app-level `before_request` for POSTs. Keep `SameSite=Lax` as well.
- **Email**: stdlib `smtplib`; `SMTP_*` + `PUBLIC_BASE_URL` in `.env`. Links are built from `PUBLIC_BASE_URL` (never the Host header) and must be `https://` outside DEBUG. If not configured, recovery reports "unavailable" and no token is created or shown. Reset tokens and passwords are never logged.

## Admin Invoice Number Configuration

Added after Password Management (unreleased; `APP_VERSION` unchanged). Code: `services/invoice_number_service.py`, `services/invoice_service.py: create_invoice()`, route `routes/admin.py: invoice_numbering()` (`/admin/invoice-numbering`), template `templates/admin/invoice_numbering.html`, tests `tests/test_invoice_numbering.py`. Migrations 018–020; emergency rollback `database/rollback/018_020_invoice_numbering_rollback.sql` (outside `schema/` on purpose).

- **Two numbers**: `Invoices.InvoiceID` is the internal `AUTO_INCREMENT` primary key — URLs (`/employee/invoices/<InvoiceID>`), `InvoiceItems.InvoiceID` FK, logs. `Invoices.InvoiceNumber` (INT NOT NULL, UNIQUE `uq_invoices_invoicenumber`) is the customer-visible number: PDF "Invoice No", view page, History list, History search, success flash, PDF filename — always formatted `%05d`. Never print `InvoiceID` to a customer.
- **Existing invoices**: migration 018 backfilled `InvoiceNumber = InvoiceID`, so every earlier invoice prints exactly what it printed before. Nothing ever rewrites an issued `InvoiceNumber`; PDFs are re-rendered from the row, so they are unchanged too. `AUTO_INCREMENT` is never reset.
- **Allocation**: `InvoiceNumberSequence` (one row, `SequenceID = 1`, `NextNumber`). `create_invoice()` calls `allocate_invoice_number(cursor)` inside its `transaction()` — `SELECT … FOR UPDATE`, then `NextNumber + 1` — after all validation/Catalog checks, before the inserts. Concurrent invoices queue on the row lock; a rollback (any DB error, any exception) also rolls the number back, so failures leave no gap. UNIQUE is the backstop. Sequence seeded by 019 from `MAX(InvoiceNumber) + 1`. Above 99,999,999 the invoice is refused (INV-02).
- **Admin setting**: Admin-only (`_admin_only` runs before `@csrf_protect`, so an Employee always gets 403, even on a token-less POST). Requires the confirm checkbox, the Admin's own password (`check_password_hash` on `Users.Password`; role re-checked in the service; rate-limited `invoice_number_reauth` 5/15 min) and CSRF. The new value must be a plain whole number 1–99,999,999 (commas tolerated), **strictly greater than the current next number** (increase only; equal = "no change") **and greater than the highest issued number** — checked under the same row lock plus a locking read of `MAX(InvoiceNumber)`. Each accepted change writes `InvoiceNumberAudit` (AdminUserID, OldNextNumber, NewNextNumber, HighestIssued, `ChangedAt` UTC) in the same transaction and logs a WARNING. The page lists the 10 most recent changes. Not reachable from the public site.
- **Tests** (`tests/test_invoice_numbering.py`, local DB only): set 1001 → next invoice 1001, then 1002; reject used/lower/unchanged; invalid input, confirm/password/CSRF, reauth throttle; Employee 403 / anonymous redirect; 8 concurrent threads get unique contiguous numbers; existing invoices and their PDF numbers unchanged; DB error / injected failure after allocation leaves the sequence untouched; GST, round-off, words and row price overrides unchanged; 99,999,999 upper limit. Test rows are deleted and `NextNumber` restored afterwards (dev `AUTO_INCREMENT` values advance — internal only).

## Showroom Map Integration

Added after Admin Invoice Number Configuration (unreleased; `APP_VERSION` unchanged). Replaces the Contact page's "Find Our Showroom" placeholder. Code: `config.py` (`_map_query`, `SHOWROOM_MAP_QUERY`, `SHOWROOM_MAP_EMBED_URL`, `SHOWROOM_DIRECTIONS_URL`), `app.py: inject_business_details()` (`business.map_embed_url`, `business.directions_url`), `templates/customer/contact.html`, `static/css/products.css` (`.contact-map-*`), tests `tests/test_showroom_map.py`.

- **No API key**: the key-less embed `https://www.google.com/maps?q=<query>&output=embed` in a lazy-loaded iframe, plus a "Get Directions" link to the official Maps URL `https://www.google.com/maps/dir/?api=1&destination=<query>` (new tab, `noopener noreferrer`). No Maps JavaScript API, billing account or new dependency.
- **Query**: `SHOWROOM_MAP_QUERY` (optional), else `BUSINESS_ADDRESS`; whitespace collapsed, capped at 200 chars, URL-encoded with `quote_plus`. Both blank → the whole map section is not rendered. A postal address may resolve to a nearby street rather than the shop, so production should use `latitude,longitude` or the exact Google Maps listing name.
- No database change. The map appears on `/contact` and in the home page's "Visit Us" section (`templates/customer/home.html`, reusing `.contact-map-frame` from `products.css`); not in the footer.

## Portal Layout

Supersedes every earlier description in this file of the portal's horizontal nav bar and of the dashboard's Welcome Card / Statistics / Quick Actions / Operations sections.

- **Layout**: every logged-in page extends `layout/portal.html` (itself extending `layout/base.html`, whose `site_header`, `site_footer`, `layout_css` and `body_class` blocks it overrides). It includes `components/employee_nav.html` once; pages no longer include the nav or its CSS themselves. Login, forgot and reset pages still extend `base.html` and keep the public navbar.
- **Menu**: one `nav_groups` list in `employee_nav.html` builds both the sidebar (≥769px) and the phone bottom bar with Bootstrap Collapse sheets (≤768px). Pages must pass `role` and `current_page`. Counts come from `services/portal_service.py: get_nav_counts()`, one query per page; a database error there hides the counts, not the page.
- **Dashboard** (`employee/dashboard.html`, `css/dashboard.css`): both roles get quick actions and Stock health. Recent enquiries, System status and the Maintenance control are Admin only, and their data is not loaded for Employees. The "Maintenance Mode is on" notice shows to both.
- `POST /employee/maintenance` checks the role first (403), then CSRF.
- Tests: `tests/test_portal_layout.py`.

## Vendor List

Vendor Management stage 1. Code: `routes/vendors.py`, `services/vendor_service.py`, `services/vendor_import_service.py`, `templates/employee/vendor*.html`, `templates/admin/vendor_import.html`, `static/css/vendors.css`, tests `tests/test_vendors.py`. Migrations 021 and 022 (`BankName`); rollbacks `021_vendors_rollback.sql`, `022_vendors_bankname_rollback.sql`.

- **Permissions**: Admins and Employees can view, add and edit vendors. Bank name, account, IFSC and UPI ID, and the Excel import, are Admin only. `vendor_service` functions take `include_payment`; without it those columns are never selected, validated or updated, so an Employee's save cannot reveal or erase them.
- **Required**: name and phone only. Other missing details are listed as missing (payment details only to Admins). "No GSTIN" (`HasNoGSTIN`) counts as complete.
- **Bank name** is free text; `vendor_service.BANK_NAMES` only feeds the form's suggestions, so banks not listed are accepted.
- **Duplicates**: same GSTIN, or same name and phone, is refused.
- **Import** (`.xlsx`, 2 MB, 1000 vendors, first sheet): read in memory, never stored. Adds only; duplicates and invalid rows are skipped and reported by row number; the rest save in one transaction. Numeric account numbers over 15 digits are refused because Excel alters them.
- **No delete**, by design: vendor bills reference vendors (real FK).
- **Later stages, not built**: payments against bills (amount owed per vendor), reports.

## Vendor Bills

Vendor Management stage 2. Code: `services/vendor_bill_service.py`, routes in `routes/vendors.py` (`/employee/vendor-bills...`), `templates/admin/vendor_bill*.html`, `templates/admin/_vendor_bill_rows.html` (also included on the vendor details page), styles in `static/css/vendors.css` (`bills-*`), tests `tests/test_vendor_bills.py`. Migration 025; rollback `025_vendorbills_rollback.sql`.

- **Admin only** (user decision, Dec 2026): bills hold purchase cost, which Business Rules keep from Employees. Employees get 403 on every bill URL, see no menu link and no Bills section on a vendor page. They do see the stock change in Inventory; its `StockHistory.Reason` holds only the bill number and vendor name, never an amount - keep it that way.
- **Stock in on save**: saving a bill adds every product line to `Catalog.stock_quantity` in the same transaction, one `StockHistory` row per product (lines for the same product are summed): `TransactionType 'STOCK_IN'`, `ReferenceType 'VENDOR_BILL'`, `ReferenceID = BillID`. Product rows are locked `FOR UPDATE` in id order. A product deactivated between form and save stops the whole save. There are no drafts.
- **No edits, no deletes**: a wrong bill is cancelled (Admin, reason required) and entered again; the details page's "Enter again, corrected" button copies it into a new form. Cancelling writes `STOCK_OUT` rows with the same reference and is refused, with nothing changed, if any product has less stock now than the bill added (it was sold or moved: fix stock in Inventory first). Cancelling works for deactivated products. A cancelled bill's number can be posted again (`ActiveBillNumber` + UNIQUE per vendor); a posted one cannot.
- **Employee record**: like Inventory transactions, saving or cancelling needs the Admin's `Employees` row (`StockHistory.EmployeeID` FK); without one the page says so and nothing is written.
- **Amounts**: `UnitPrice` is per unit before GST, as vendor tax invoices print it (unlike sales invoices and GeM, which are GST-inclusive). Per line: taxable = qty × rate, GST = taxable × rate%, each rounded half up to the paisa; CGST is half the GST rounded and SGST the remainder. `TaxType` is chosen per bill (CGST_SGST / IGST / NONE); the form suggests it from the vendor's GSTIN state vs `SELLER_GSTIN`, NONE for vendors marked "No GSTIN". With NONE, GST rates are stored as 0. Optional round off, ±₹10. Totals are computed, not stored; the list's SQL total (`_BILL_TOTAL_SQL`) uses the same rounding, and a test checks they agree.
- **Lines**: `Product` lines must pick an active catalog product (`[#id]` reference, shared helpers `product_service.catalog_reference` / `get_catalog_choices`, also used by GeM); `Charge` lines (freight, packing...) need a description, default to quantity 1 and never touch stock. Up to 100 lines.
- **Next (not built)**: payments against bills and amount owed per vendor; reports; purchase cost per product (for margin) - Admin/Accounts only when it comes.

## GeM Orders

GeM module stage 1, built from the client's GeM requirements questionnaire (Dec 2026). Code: `routes/gem.py`, `services/gem_access_service.py`, `services/gem_order_service.py`, `services/gem_buyer_service.py`, `templates/employee/gem_order*.html`, `templates/employee/gem_buyer*.html`, `templates/employee/gem_stock.html`, `templates/employee/gem_orders.html`, `templates/admin/gem_access.html`, `static/css/gem.css`, tests `tests/test_gem.py`. Migrations 023 (`GemAccess`) and 024 (orders), 026 (contract import), 027 (buyers), 028 (stock reservations); rollbacks `023_024_gem_rollback.sql`, `026_...`, `027_gem_buyers_rollback.sql`.

- **No GeM portal integration.** The business has no official GeM API credentials or documentation (GeM's published APIs serve buyers' ERP systems, not sellers - checked Dec 2026), and the client ruled out scraping and automated logins. Orders are read from the contract PDF staff download from GeM (see Contract import below) or typed in. `GemOrders.Source` is `'Manual'` or `'Contract PDF'`; an official API import would add another value, and `OrderNumber` being UNIQUE is what will stop a synchronised order from duplicating a typed one. Do not build an API settings page or sync log until real API access exists (no placeholder pages).
- **Access (approved exception to "no additional roles")**: roles stay Customer/Employee/Admin. An Admin grants GeM to individual Employees on `/admin/gem-access`, plus any of four areas: Purchase, Logistics, Service, Accounts. Without a `GemAccess` row an Employee gets 403 on every GeM URL and sees no menu link. Admins always have everything. Access is read from the database on every request (`gem_access_service.current_access()`, cached on `flask.g` only), so revoking takes effect immediately. Designation is still never used for authorisation.
- **Statuses** (`gem_order_service.FLOW` + `EXCEPTIONS`, 25 in all, stored as text): each belongs to an area, and moving an order *into* a status needs that area. Order steps and On Hold / Dispute: anyone with GeM access. Procurement steps: Purchase. Dispatch to Delivered, and Returned / Rejected: Logistics. Installation and acceptance: Service. Invoice and payment steps: Accounts. Completed / Closed and Cancelled: Admin only. Any open status can be chosen (steps can be skipped); a reason is required to go back along the normal path or into any exception status. The form posts the status it was opened with, and a change is refused if the order moved since.
- **Closed orders** (Completed / Closed, Cancelled) are read-only: no edit, no status change. Only an Admin can reopen one, to a chosen step, with a reason. Notes can still be added.
- **History**: `GemOrderActivity` gets one row per create, edit (with a field-by-field "old → new" summary), status change and reopen, written in the same transaction as the change, with user and IP. It and `GemOrderNotes` are append-only; there is no edit or delete anywhere. Times are UTC.
- **Edits** refuse to save if `UpdatedAt` changed since the form was opened (someone else saved, or changed the status). Consignees and items are replaced as a whole on save - fine now because nothing references them; **the stage that links invoices, dispatches or stock to order items must switch this to in-place updates first.**
- **Prices**: `UnitPrice` is per unit including GST, as GeM contracts show it. Totals reuse `gst_service.calculate_line_item()` (GST-inclusive), with CGST+SGST when a line's consignee is in the seller's state (`SELLER_GSTIN`) and IGST otherwise. Order values are visible to everyone with GeM access: they are the government buyer's contract prices, which the GeM team needs to check the order. Purchase cost and margin are not stored yet; when they are (a later stage), show them only to the Accounts area and Admins, in line with Business Rules below.
- **Catalog link**: a line may name an active Sridevi product (datalist; the server reads the trailing `[#id]` and re-checks it is active). Inactive products cannot be picked for new lines; existing lines keep showing theirs, marked inactive.
- **Contract import** (user decision Dec 2026: GeM work is driven by the contract PDF). Code: `services/gem_contract_parser.py` (pure, PDF bytes -> fields; `pdfplumber`), `services/gem_contract_service.py` (files, review form), routes `/employee/gem/contracts/upload`, `/<token>/review`, `/<token>/file`, `/employee/gem/orders/<id>/documents/<doc>`, template `gem_contract_upload.html`; migration 026; tests `tests/test_gem_contracts.py` with the synthetic `tests/gem_contract_fixture.py`.
  - **Parsing**: GeM contracts are system-generated text PDFs with "Hindi|English Label : value" labels; only the English labels are used (the Hindi extracts as garbage; bold text is doubled, hence `dedupe_chars()`). Boxes are found by their English headings and split into label/value columns by position; a value line belongs to the vertically nearest label (labels are centred against multi-line values). Product and consignee rows come from `find_tables()`; the "View Product" link gives GeM's product id (`p-<n>-<n>`, stored in `GemCatalogueID`); the specification table gives warranty and installation. Dates are read with whitespace removed (narrow columns wrap them).
  - **Not on the contract**: buyer's name (the designation is used, with a note), GST rate (prices are GST-inclusive, "Tax Bifurcation" is NA), usually HSN. The GST rate comes from the linked Sridevi product when `GemProductLinks` knows the GeM product id; otherwise the user enters it. Each consignee row becomes one order line (product x consignee) with its own delivery window; the order's delivery due date is the latest one.
  - **Flow**: upload (PDF, 5 MB) -> parsed -> refused unless the contract's seller GSTIN equals `SELLER_GSTIN` -> kept as `<instance>/gem_documents/<uuid4 hex>.pdf`, token remembered in the uploader's session -> review page = the normal order form filled in, with "Check these" notes, a duplicate warning, and a link to the PDF -> save through `add_order` with `contract_token` -> `create_order(source='Contract PDF', document=...)` records `GemOrderDocuments` in the same transaction. Nothing is saved before the user confirms. Unsaved uploads are deleted after 2 days (on the next upload). Only the uploader can open an unsaved upload; saved documents are served to anyone with GeM access, never from `static/`.
  - **Real contracts are personal data and the repository is public**: never commit one (`.gitignore` has `GEMC-*.pdf`). Tests use the synthetic fixture; to check real samples locally, set `GEM_SAMPLE_DIR` to a folder of PDFs and run `tests.test_gem_contracts` - it checks shape only and prints no personal details. Only one real sample (Direct Purchase, one product, one consignee) had been seen when this was built; multi-product, bid/RA and amended contracts still need checking as samples arrive.
- **Buyers register** (user decisions Dec 2026: match by official email; anyone with GeM access edits buyers, merging is Admin only). Code: `services/gem_buyer_service.py`, routes `/employee/gem/buyers`, `/<id>`, `/add`, `/<id>/edit`, `/<id>/emails/forget`, `/<id>/merge` (Admin), templates `gem_buyers.html`, `gem_buyer_details.html`, `gem_buyer_form.html`; migration 027; tests `tests/test_gem_buyers.py`.
  - **Matching**: every order has a `BuyerID`. On save the order form's "Buyer in the buyers register" field (datalist, trailing `[#id]`) wins; if it is empty the order goes to the buyer owning its buyer email in `GemBuyerEmails` (lower-cased), else the one buyer with its GSTIN (two or more with the same GSTIN = no match), else a new buyer is created from the order. An unknown email with a known GSTIN therefore joins that buyer and its email is learned. The contract review page fills the field with the match and says how it was found.
  - **Two copies on purpose**: the `Buyer*` columns on `GemOrders` are what that contract said and never change when the register changes; `GemBuyers` is the current record. Linking an order fills only the buyer's *empty* fields and adds the order's email to the buyer (unless another buyer owns it), so register edits are never overwritten by a later contract. Picking a buyer on the order form fills the form's empty buyer boxes (JS only).
  - **Emails**: an email belongs to one buyer (PRIMARY KEY). The buyer form refuses an email another buyer owns and points to a merge. Old emails can be "forgotten" (not the current one) so new orders from them stop matching.
  - **Merge** (Admin): moves the other buyer's orders (one `GemOrderActivity` line each, "Buyer: X -> Y (buyers merged)") and emails, appends its notes, fills empty fields, then deletes it. Buyer edits themselves have no history table yet (UpdatedBy/UpdatedAt only); add one if the client asks who changed a buyer.
  - **Totals** on the register: order count, open orders, value incl. GST of all non-cancelled orders, first/last order date; the details page adds products bought (by linked Sridevi product, else product name) and delivery points. Values are visible to everyone with GeM access, like order values.
- **Stock** (user decisions Dec 2026: a reservation is a hold, not a deduction; staff reserve per order; shortfall list leads to a prefilled vendor bill; other stock-outs below the reserved amount only warn). Code: `services/gem_stock_service.py`, routes `/employee/gem/orders/<id>/stock/reserve` and `/release` (Purchase area), `/employee/gem/stock` (anyone with GeM access), `/employee/vendor-bills/add?gem_shortfall=1` (Admin); template `gem_stock.html` plus the Stock card on `gem_order_details.html`; migration 028; tests `tests/test_gem_stock.py`.
  - **Model**: `GemStockReservations` has one row per (order, Sridevi product), not per line, because `update_order` replaces lines as a whole; a line's share is worked out on screen in position order. `Catalog.stock_quantity` and `StockHistory` are never touched by reserving or releasing. Free = stock − all reservations; to buy = needed (open, undispatched orders) − stock.
  - **Which orders**: `gem_order_service.NEEDS_STOCK` = flow steps before "Dispatched" plus On Hold and Dispute / Issue. Only these can reserve, and `change_status` releases (same transaction, 'stock' activity) when an order leaves them. Edits trim holds to the new quantities (`trim_after_edit`, logged in the edit entry).
  - **Reserving** (`reserve_order`): locks the order, then its Catalog rows in id order `FOR UPDATE`, so two reservations cannot hand out the same unit; takes min(needed, stock − other orders' holds), so it also lowers a hold when stock fell; deactivated products are skipped. Nothing is reserved automatically when stock arrives.
  - **Warnings**: `stock_warning()` after a manual Stock Out / Adjustment (`routes/employee.py`, plus `gem_reserved` in the form's product JSON for the confirm dialog) and after cancelling a vendor bill. Never a block.
  - **Next stage (dispatch)** should turn an order's reservation into a real Stock Out (`StockHistory`, `ReferenceType = 'GemOrder'`) at "Dispatched"; until then staff record the Stock Out by hand, and the status flash says so.
- **Planned next stages (not built)** - reordered by the contract-driven roadmap (Dec 2026): ~~product mapping + stock reservation and shortfall -> vendor bills~~ (built v1.4.0), dispatch/delivery with stock out, invoices and payments, amended/cancelled contracts, alerts and reports. Earlier list: documents with versions, bids (L1/L2/L3, bid-to-order), invoices and payments from an order (partial invoicing, no over-billing), stock reservation through `StockHistory` (`ReferenceType = 'GemOrder'`), GeM product / OEM / MAF records with expiry, dashboard, alerts and reports, Excel import of historical orders, Admin-configurable statuses.

## Business Rules

Financial information must never appear in the customer website or the employee portal.

Do NOT expose: Purchase Cost, Selling Price, GST, Profit, Margins, Supplier Cost.

The website is a digital showroom, not an e-commerce website.

## Data & Storage Conventions

### Primary Tables

Users, Catalog, ProductImages, Enquiries, StockHistory, DepartmentImages. Additional tables should follow existing naming conventions.

### Product-to-Image Relationship

Images are NOT stored inside Catalog.

Catalog.ProductID → ProductImages (ImageID, ProductID, ImageURL, UploadDate). One Product → Many Images.

### Inventory Audit Table (StockHistory)

`StockHistory` (`database/schema/008_create_stockhistory.sql`) is the **permanent** inventory audit/history table for v1.0 — do not create a separate inventory log table, and do not rename it. It existed since v0.9 but had never been written to or read from by any route or service (verified by grep before extending it) - it was pure unused schema until v1.0 Sprint 5.

**Extended in `009_alter_stockhistory_add_transaction_columns.sql`** (v1.0 Sprint 5 foundation, applied before any Stock In/Stock Out logic was written) with four new columns, added additively - no existing column, data, or the table's name was touched:
- `TransactionType` (`VARCHAR(50)`, nullable) - the kind of movement (e.g. Stock In / Stock Out / Adjustment); exact values are a future sprint's decision, not fixed here.
- `QuantityChanged` (`INT`, nullable) - signed net change, complementing the existing `OldStock`/`NewStock` snapshot pair. **Not backfilled** for any historical row (there were none - table was empty) and won't be computed retroactively from `OldStock`/`NewStock` either, per "do not modify existing data."
- `ReferenceType` / `ReferenceID` (`VARCHAR(50)` / `INT`, both nullable) - a polymorphic pointer back to whatever business event caused the change (e.g. a future PurchaseOrder or SalesInvoice row). Deliberately has no foreign key, since which table `ReferenceID` points to depends on `ReferenceType` - a single FK constraint can't target more than one table.

**Indexes added**: `idx_stockhistory_productid` (ProductID), `idx_stockhistory_employeeid` (EmployeeID), `idx_stockhistory_reference` (ReferenceType, ReferenceID) - one for each query shape future Stock In/Stock Out screens will need (history for one product, one employee, or one originating reference). Verified none of these existed before adding them (the table only had its PRIMARY KEY).

**Foreign key added on EmployeeID only, deliberately NOT on ProductID.** `StockHistory.EmployeeID` now has `FOREIGN KEY ... REFERENCES Employees (EmployeeID)`. `ProductID` intentionally does **not** get a foreign key to `Catalog.id`, to stay consistent with an existing, deliberate pattern already followed by `ProductImages`, `ProductDetails`, and `Enquiries`: none of those reference `Catalog.id` with a real constraint either, because `Catalog` is shared with the independently-deployed Receipt Generator project (see Employee Invoice Generator Bridge) and this project doesn't own it exclusively. Employees is fully internal, and `Employees.UserID → Users.UserID` already establishes FK usage as the norm for internal-only relationships, so the new `EmployeeID` FK extends that convention rather than introducing a new one. **Follow this same asymmetry (FK to internal-only tables, no FK to Catalog) for any future table that also references both.**

Migration convention used: a new numbered file appended to `database/schema/` (`009_...`), following the same sequential-file convention as `001`-`008`, applied directly against the target database (same process already used for the original schema - see Deployment Lessons above) rather than introducing a new migration-runner tool. `README.md`/`DEPLOYMENT.md`'s "import 001 through NNN" instructions were updated to reference `009`.

**Update (v1.0 Sprint 5.1):** implemented. `StockHistory` is now actively written to by `services/product_service.py:apply_stock_transaction()` (Stock In/Stock Out/Adjustment) — see the Sprint 5.1 write-up under Employee Inventory Summary Module below for the full detail, including a schema-drift discovery (the live column defaults for `TransactionType`/`QuantityChanged`/`ReferenceType` no longer matched this migration file, and the file was updated to match reality rather than the drift being reverted).

### Category Images

Categories should never have dedicated images. Instead, each category automatically displays one representative image from a product belonging to that category. No CategoryImages table should be created.

**Still true, and distinct from Department Images below — do not conflate the two.** This rule is about `Catalog.category` (the finer-grained field, e.g. "Counter Chair (Bar / Pub)") and remains unimplemented/unneeded as stated. `DepartmentImages` (Department Image Management, new) is about the coarser `Catalog.Department` field (e.g. "Furniture") and is a deliberate exception created for the customer site's department showcase section - the two fields, and their image conventions, are independent decisions.

### Department Images

`DepartmentImages` (`database/schema/010_create_departmentimages.sql`, Department Image Management) is presentation-only data for `Catalog.Department` values — one row per department, matched by `DepartmentName` (`UNIQUE`), never a foreign key (`Catalog.Department` is free text with no id of its own).

```
DepartmentImages
----------------
DepartmentID      INT AUTO_INCREMENT PRIMARY KEY
DepartmentName    VARCHAR(100) NOT NULL UNIQUE
ImageFilename     VARCHAR(255) NOT NULL
DisplayOrder      INT NOT NULL DEFAULT 0
IsActive          BOOLEAN NOT NULL DEFAULT TRUE
```

One table only — no separate `Departments` table, no per-department image history. `Catalog.Department` remains the sole source of truth for product classification; a department can exist in `Catalog` with no `DepartmentImages` row (shows as "Not Configured" in the Employee Departments module, not shown at all on the customer site), but a `DepartmentImages` row can never exist for a department that isn't in `Catalog` (enforced by the edit route validating against `get_catalog_department_names()`, not by a DB constraint). See Department Image Management above for the full service/route/template detail.

### Image Storage

Images should be stored inside `static/uploads/products/`.

Recommended structure: `static/uploads/products/<ProductID>/image1.jpg`, `image2.jpg`, ...

**Department images are the one exception**: `static/uploads/departments/<filename>` — flat, not per-department subfolders, since each department has exactly one image (no gallery), and `DepartmentImages.ImageFilename` stores a bare filename rather than a relative path (unlike `ProductImages.ImageURL`).

Database stores only relative paths.

## UI Guidelines

Theme: Primary `#1E4FA3`, Secondary `#1565A0`.

Keep UI clean. Keep Bootstrap consistent. Avoid unnecessary custom CSS.

## Coding Standards

Keep functions small. Reuse existing services. Avoid duplicate SQL. Avoid duplicate templates. Reuse components whenever possible. Prefer extending existing code instead of rewriting it. Preserve backward compatibility. Do not introduce breaking changes without approval.

## Component Isolation

Shared UI components must never be modified directly if they are reused across multiple pages with different design goals.

Instead:

- extend with modifier classes

- keep shared base styles stable

- scope page-specific styling to additive classes

Example:

.catalog-product-card

↓

.product-grid-card

## Implementation Note

Fragment identifiers (#product-grid) are intentionally used instead of JavaScript scrolling.

Reason:

- Works without JavaScript.
- Preserves browser behavior.
- Improves accessibility.
- Easier to maintain.

## Shared Design Language

Availability badges are the canonical visual indicator of product status.

Use the same badge component consistently across:

- Product Cards
- Product Details

Future pages should reuse this component instead of introducing new status styles.

## Gallery Pattern

Product galleries intentionally use native HTML buttons.

Reasons:

- keyboard accessibility
- browser semantics
- screen reader compatibility
- minimal JavaScript

## Customer Module Data Source

Current implementation intentionally derives customers from the Enquiries
table because the Customers table exists in schema but has no write path.

Current flow:

Customer Enquiry
        │
        ▼
 Enquiries Table
        │
        ▼
 Employee Customers Module

Future milestone:

When customer registration/account creation or automatic customer creation
is implemented, migrate the Employee Customers Module to use the Customers
table as the authoritative data source.

Future architecture:

Customers
    │
    ├── Employee Customers Module
    ├── Customer Login
    └── Enquiries (linked via CustomerID)

This migration should only affect the service layer.
Dashboard, UI, pagination, search, and modal should remain unchanged.


## HostyCare Compatibility

Passenger on HostyCare passes PATH_INFO still percent-encoded.
passenger_wsgi.py contains a small middleware that decodes PATH_INFO
before Flask routing.

This workaround is production-only and does not affect local
development.

---

# 4. Development Workflow

## Testing Policy

Every feature must be fully functional before starting the next one.

Do not commit: Placeholder pages, Dummy buttons, Half implemented features.

Every completed milestone should be manually testable.

## Git Workflow

The AI must never execute or assume Git commits.

At the end of each completed milestone:
- Summarize all changes.
- Suggest a commit title.
- Suggest a detailed commit description.
- Wait for user approval.

The user performs all Git operations manually.

---

# 5. Deployment Notes

Deployment target: HostCare, Passenger WSGI.

## Deployment Preparation (v0.8.0)

`.env.example` added, `ProxyFix` applied in `app.py` for HostyCare's TLS-terminating proxy, the unauthenticated `/routes` debug endpoint gated behind `Config.DEBUG`, and `DEPLOYMENT.md` written.

## Deployment Lessons (v0.8.0)

Production deployment uncovered schema drift between the local development database and HostyCare.

Root cause: Production database created from an outdated schema.

Resolution: Updated HostyCare database to match the canonical local schema. Verified all customer routes successfully.

Rule: The canonical database schema is the schema stored under `database/schema/`. Any deployment must create the database from these schema files. Never manually modify production schema without reflecting the changes back into version control.

HostyCare's Passenger/LiteSpeed hands Flask a still percent-encoded `PATH_INFO` (e.g. `Computer%20&%20IT` instead of `Computer & IT`) instead of decoding it first, as WSGI/PEP 3333 requires (a known Passenger bug, [phusion/passenger#1828](https://github.com/phusion/passenger/issues/1828)). Route segments containing spaces or other percent-encoded characters therefore arrive at view functions still encoded, breaking lookups like `get_department_for_edit()`. `passenger_wsgi.py` wraps the app in a small `PassengerPathFix` middleware that decodes `PATH_INFO` once before Flask routing runs. This is production-only: `passenger_wsgi.py` is never executed by the Flask development server, which already receives correctly-decoded paths.

---

# 6. Planned Roadmap

Current focus: deploy a fully functional standalone system to HostCare (v0.8.0 Phase 1) with both the Customer Website and Employee Portal operating reliably, then improve the customer experience and harden for production (Phases 2–3), followed by Employee Customer Management (v0.9.0) and Employee Enquiry Management (v0.9.5).

## v0.7.0 — ✅ COMPLETE

Employee Product Management. See Implemented Features for full detail.

## v0.8.0 — Deployment & Customer Website

### Phase 1 – Production Deployment

□ HostCare Deployment
□ Passenger Configuration Validation
□ Production Environment Validation
□ Static File Validation
□ Upload Directory Validation
□ HTTPS Configuration
✓ Deployment Documentation

Remaining Phase 1 items require an actual HostyCare deployment and live verification (see Milestone 1.5 in the v0.8.0 plan) before they can be checked off. See Deployment Notes for what's already been prepared.

### Phase 2 – Customer Experience

#### Homepage
✓ Featured Categories Slider
✓ Featured Products
✓ View All Products CTA
✓ Popular Brands
✓ Responsive Homepage Polish

#### Categories
✓ Premium Categories Page
✓ Live Category Search
✓ Responsive Category Grid

#### Products
✓ Filtering Experience
✓ Search Experience
✓ Product Card Polish
✓ Pagination Polish
✓ Product Details Improvements
✓ Product Image Gallery

### Phase 3 – Production Hardening

✓ Logging (v1.0 Sprint 11 RC-5 — stderr, levelled, no PII; see "Sprint 11 — Release Candidate")
✓ Custom 403 / 404 / 500 / 503 Pages (Sprint 8 — see "Sprint 8 — Maintenance Mode & Deployment Hardening")
✓ Maintenance Mode (Sprint 8, config-based — same section)
✓ Health Endpoint (`/health`, Sprint 8 — same section)
□ **CSRF Protection — DEFERRED TO v1.1** (v1.0 Sprint 11 RC-8, explicit decision — see below)
✓ Session Hardening (v1.0 Sprint 11 RC-6 — HttpOnly, SameSite=Lax, Secure-by-default)
□ Automated Test Suite
✓ Deployment Verification (v1.0 Sprint 11 RC-1 — fresh-install simulation; see that section)

**CSRF deferral decision (v1.0 Sprint 11, RC-8).** Token-based CSRF protection is
**not** implemented in v1.0.0. This was a deliberate, approved decision, not an
oversight:

- **What is at risk.** Every write endpoint — product create/edit, image delete,
  product deactivate/restore, inventory transactions, and the Admin Maintenance
  Mode toggle — could in principle be triggered cross-site from an
  already-authenticated Admin's browser.
- **What mitigates it today.** `SESSION_COOKIE_SAMESITE = "Lax"` (RC-6) causes
  browsers to withhold the session cookie on cross-site POST/PUT/DELETE, which is
  the exact shape such an attack takes. Every write endpoint is POST-only and
  behind authentication, and all destructive actions are additionally Admin-only.
  This is a mitigation, not equivalent protection: it depends on browser
  behaviour rather than on the application verifying anything.
- **Why deferred.** Adding tokens touches every form in the application. Doing
  that during a release-candidate freeze would have meant re-verifying every write
  path at exactly the point the sprint existed to stabilise them.
- **What v1.1 should do.** Add a session-derived CSRF token, validated in a single
  `before_request` hook for state-changing methods, plus a hidden field in each
  form. Do not remove `SameSite=Lax` when this ships — keep both.

## v0.9.0 — Employee Customer Management

✓ Customer List
✓ Customer Details
✓ Customer Search
□ Customer Notes
□ Customer Management Dashboard

## v0.9.5 — Employee Enquiry Management

Customer:
✓ Submit Product Enquiry
✓ Contact Form
□ Enquiry Tracking

Employee:
✓ View Enquiries
□ Update Status
✓ Search (Filters not built — Enquiries has no dedicated filter dropdowns, only text search)
□ Dashboard Widgets (the Dashboard's Operations panel shows a static "Recent Enquiries" empty state, not real widget data — see Employee Enquiries Module)

## v1.0.0 — Sridevi Enterprises Demonstration Release ✅ COMPLETE

Customer Website:
✓ Complete Product Experience
✓ Search
✓ Categories (customer-facing label: Departments)
✓ Product Gallery
✓ Product Details
✓ Enquiry System

Employee Portal:
✓ Product Management (incl. Product Lifecycle / soft delete, Sprint 7)
✓ Customer Management (read-only, derived from Enquiries — see Customer Module Data Source)
✓ Enquiry Management (read-only; status updates deferred, see v1.1 below)
✓ Inventory Dashboard Foundation (Sprints 1–3, read-only — see Employee Inventory Summary Module)
✓ Inventory Transactions (Sprint 5.1, write-capable — Stock In/Stock Out/Adjustment, see Employee Inventory Summary Module)
✓ Department Image Management
✓ Administrator Maintenance Controls (Sprint 10)

System:
✓ Responsive UI (Employee Portal — Sprint 7, see Sprint 7 — Mobile Responsive Polish; Customer Website responsive work was covered earlier under Phase 2 — Customer Experience, and re-verified 320–1024px in Sprint 11)
✓ Production Security (session hardening, Sprint 11 RC-6 — **except CSRF, deferred to v1.1**, see Phase 3 above)
□ Automated Testing — **deferred to v1.1.** Sprint 11's verification suites live outside the repository; no test suite ships with the application.
✓ Documentation (README, AI_CONTEXT, DEPLOYMENT, CHANGELOG, RELEASE_NOTES — Sprint 11 RC-9)
✓ Stable Deployment (fresh-install simulation verified end-to-end, Sprint 11 RC-1)

## v1.1 — Deferred From v1.0.0

Carried forward deliberately, each with its reasoning recorded above or in
RELEASE_NOTES.md:

□ **CSRF Protection** (RC-8 — see the deferral decision under Phase 3 above; the
  highest-priority item in this list). A full audit (affected routes/templates,
  recommended strategy, migration impact) was produced in Sprint 12 and approved
  in scope, but implementation itself is deliberately a separate task — see
  Sprint 12 above.
□ Automated Test Suite
□ Enquiry status updates (`Enquiries.Status` is displayed but never written)
□ Employee CRUD and Role Management (see Administration Roadmap below)
□ Branded 400 / 405 error pages (403/404/413/500/503 are branded as of Sprint 12;
  these two still fall through to Werkzeug's default page — low value, neither is
  reachable from a normal user action)
□ Customer-site touch targets below the project's own 44px standard
□ Database connection pooling (`database/db.py` opens one connection per query)
✓ ~~Indexes on `Catalog.Department`/`category`/`brand`, `ProductImages.ProductID`,
  and `ProductDetails.ProductID`~~ — added in Sprint 12,
  `database/schema/012_add_performance_indexes.sql`

## Future Roadmap (Post v1.0.0)

**Invoice Generator Integration — DONE, ahead of the plan below.** The SSO/trusted-launch-token roadmap this section originally described (kept just underneath, struck through, for the record) assumed the two systems would stay separate indefinitely. That assumption was revisited and reversed: see "Invoice Generator Module (Merge)" above. The module is not a launch target reached via a token any more - it runs inside this application, behind this application's own session, with no second login step to eliminate because there was never a second login to begin with.

~~Current state:~~

~~Employee Portal launches the independent invoice-generation project
through a configurable URL.~~

~~Future state (v1.0+):~~

~~Single Sign-On (SSO)~~

~~↓~~

~~Employee Portal authentication~~

~~↓~~

~~Trusted launch token~~

~~↓~~

~~Invoice Generator automatically authenticates
the employee.~~

~~Goal:~~

~~Employees should never have to log in twice.~~ (Achieved a different way: there is no second system to log into.)

## Administration Roadmap (Post Sprint 10)

Sprint 10 (Administration Tools) deliberately scoped to Maintenance Mode control only — see "Sprint 10 — Administration Tools" above. The empty `admin_bp` blueprint (`routes/admin.py`) and its three 0-byte stub templates (`templates/admin/dashboard.html`, `employees.html`, `settings.html`) were left untouched and are reserved for a future, larger Admin Settings sprint, covering the items this sprint's brief explicitly listed as out of scope:

□ Employee CRUD
□ Role Management
□ Backup / Restore
□ Activity Logs (a real audit log — Sprint 10 only made the maintenance toggle audit-log-*ready*, see above)
□ Notifications
□ Analytics
✓ ~~Invoice Generator Integration (deeper than the existing launch-only bridge)~~ — done, see "Invoice Generator Module (Merge)" above
□ REST API

## Product Management Roadmap

✓ **Soft Delete Product** (added during the Department Image Management sprint; implemented in v1.0 Sprint 7 — Product Lifecycle Management, see that section above and "Product Deactivation (Soft Delete)" under Employee Portal). `Catalog.IsActive`/`DeletedAt`/`DeletedBy` replaced `delete_product()`'s hard `DELETE FROM ProductDetails/ProductImages/Catalog`. Confirmed preserved: Product history (the Catalog row itself, never removed), Inventory history (`StockHistory` rows untouched — Inventory Summary's totals are unaffected by deactivation), Customer enquiries (`Enquiries.ProductID` rows untouched). Invoice references: now real (`InvoiceItems.ProductID`, added by the Invoice Generator Module merge - see above) - deactivating a product does not touch or hide any invoice that already references it, matching every other reference table's behavior here.

  No hard `DELETE` operation exists anywhere in this codebase anymore.

## Future Improvements

□ Recent invoices
□ Invoice search
□ Open last invoice
□ Sales summary
□ Invoice history
□ Launch with selected customer
□ Launch with selected products

## Future Scalability Improvements

These enhancements are intentionally deferred until the product catalog grows significantly. The current implementation is appropriate for the existing catalog size.

### Product Discovery

#### Searchable Brand Filter

Current implementation:
- Standard dropdown containing all brands.

Future enhancement:
- Replace with a searchable filter component.
- Support type-to-filter behavior.
- Consider checkbox-based multi-select for large brand catalogs.

Reason:
Standard dropdowns become difficult to use when the catalog contains hundreds of brands.

Priority:
Post-v0.8


---

#### Searchable Category Filter

Implement only if the number of categories grows enough to justify replacing the current dropdown.

Priority:
Post-v0.8

---

#### Filter Result Counts

Examples:

- HP (42)
- Epson (18)
- Furniture (86)

Allow customers to see how many products each filter will return before selecting it.

Priority:
Post-v0.8

---

#### Advanced Search

Future enhancements:

- Live autocomplete
- Product suggestions while typing
- Highlight matching search terms
- Recent searches

Priority:
Post-v0.8

---

#### Performance

Evaluate when the catalog exceeds approximately 1,000–1,500 products.

Potential improvements:

- Lazy image loading
- Filter caching
- Query optimization
- Optional infinite scrolling

Priority:
Post-v0.8

---

#### Technical Debt (Post-v0.9)

The following are intentional architectural conventions and should be
revisited only if they become maintenance burdens:

- Per-page inline CSS for Employee modules
- Repeated authentication guards in employee routes
- Customer module currently derived from Enquiries until the Customers
  table receives a write path

~~Standalone Invoice Generator integration (bridge architecture)~~ — reversed by the Invoice Generator Module merge (see above): the Receipt Generator project no longer exists as a separate deployment, so there is no longer a bridge to list as debt.

----

#### Search Ranking

Future enhancement:

Improve result ordering by relevance.

Possible ranking:

1. Exact product name
2. Product name prefix
3. Brand
4. Partial match

Reason:

Simple LIKE searches become less useful as the catalog grows.

Priority:
Post-v1.0
