# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""One shop, wired up, for the tests to work in.

Frappe's own test records cannot build this: a counter needs a Company with a
chart of accounts, a Branch with a profile, warehouses tagged to it, a price
list, a till, and an employee whose user account is a real portal login. All of
it is created once and reused, because raising a Company is the slow part.

Nothing here runs on a customer's site — `demo/` is for seeding a shop somebody
will actually use, and this is only ever reached from `run-tests`.
"""

import frappe
from frappe.utils import flt

COMPANY = "A3 Tex Test"
ABBR = "ATT"
BRANCH = "Test Shop"
BRANCH_CODE = "TST"
COUNTER = "TEX-TST-C1"
COUNTER_2 = "TEX-TST-C2"
PRICE_LIST = "A3 Tex Test Selling"
BUYING_PRICE_LIST = "A3 Tex Test Buying"

CASHIER_EMAIL = "tex-cashier@example.com"
MANAGER_EMAIL = "tex-manager@example.com"
SELLER_EMAIL = "tex-seller@example.com"
SELLER_2_EMAIL = "tex-seller-2@example.com"

# A style with a real size run, so the grid has something to draw.
STYLE = "TEST-KURTA"
STYLE_SIZES = ["S", "M", "L"]
STYLE_COLOURS = ["Maroon", "Navy Blue"]
FABRIC = "TEST-COTTON-60"

# Real textile HSNs. india_compliance makes one mandatory on every Item, and the
# apparel slab (5% at or below Rs 1,000 a piece, 12% above) is declared against
# these codes.
# india_compliance insists on 6 or 8 digits, so the chapter heading alone
# ("6109") is refused — these are the full codes.
HSN_GARMENT = "61091000"   # T-shirts and singlets, of cotton — apparel, so slabbed
HSN_FABRIC = "52081110"    # woven cotton fabric, unbleached plain weave


def setup() -> dict:
	"""Build the shop once. Returns the names the tests need."""
	company = ensure_company()
	ensure_mode_accounts(company)
	warehouses = ensure_warehouses(company)
	branch = ensure_branch()
	ensure_price_lists()
	profile = ensure_branch_profile(company, branch, warehouses)
	counter = ensure_counter(company, warehouses["selling"], branch)
	# A second till, so a test can have two people billing at once — which is
	# also the only way to exercise "one cashier per counter".
	ensure_counter(company, warehouses["selling"], branch, name=COUNTER_2, code="C2")
	cashier = ensure_staff(CASHIER_EMAIL, "Test Cashier", branch, "Tex Cashier")
	manager = ensure_staff(MANAGER_EMAIL, "Test Manager", branch, "Tex Branch Manager")
	# Two people on the floor, so "only the salesperson who served them" can be
	# tested against somebody else who is allowed on the floor too.
	seller = ensure_staff(SELLER_EMAIL, "Test Seller", branch, "Tex Salesperson")
	seller_2 = ensure_staff(SELLER_2_EMAIL, "Test Seller Two", branch, "Tex Salesperson")
	style = ensure_style()
	fabric = ensure_fabric()

	frappe.db.commit()
	return {
		"company": company, "branch": branch, "profile": profile,
		"warehouses": warehouses, "counter": counter,
		"cashier": cashier, "manager": manager, "seller": seller, "seller_2": seller_2,
		"style": style, "fabric": fabric,
		"price_list": PRICE_LIST,
	}


# ---------------------------------------------------------------------------
def ensure_company() -> str:
	if frappe.db.exists("Company", COMPANY):
		return COMPANY

	doc = frappe.new_doc("Company")
	doc.company_name = COMPANY
	doc.abbr = ABBR
	doc.default_currency = "INR"
	doc.country = "India"
	doc.create_chart_of_accounts_based_on = "Standard Template"
	doc.chart_of_accounts = "Standard"
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name


def ensure_mode_accounts(company: str):
	"""A till cannot open a float in a mode that banks nowhere."""
	from a3_tex.setup.install_defaults import ensure_mode_accounts as wire

	wire(company)


def ensure_warehouses(company: str) -> dict:
	"""One shelf per purpose, each tagged to the shop."""
	wanted = {
		"selling": "Test Shop Shelf",
		"damaged": "Test Shop Damaged",
		"transit": "Test Shop Transit",
	}
	made = {}
	for key, name in wanted.items():
		full = f"{name} - {ABBR}"
		if frappe.db.exists("Warehouse", full):
			made[key] = full
			continue

		doc = frappe.new_doc("Warehouse")
		doc.warehouse_name = name
		doc.company = company
		doc.is_group = 0
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)
		made[key] = doc.name
	return made


def ensure_branch() -> str:
	if not frappe.db.exists("Branch", BRANCH):
		doc = frappe.new_doc("Branch")
		doc.branch = BRANCH
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
	return BRANCH


def ensure_price_lists():
	for name, buying in ((PRICE_LIST, 0), (BUYING_PRICE_LIST, 1)):
		if frappe.db.exists("Price List", name):
			continue
		doc = frappe.new_doc("Price List")
		doc.price_list_name = name
		doc.currency = "INR"
		doc.selling = 0 if buying else 1
		doc.buying = 1 if buying else 0
		doc.enabled = 1
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)


def ensure_branch_profile(company: str, branch: str, warehouses: dict) -> str:
	if frappe.db.exists("Tex Branch Profile", branch):
		return branch

	doc = frappe.new_doc("Tex Branch Profile")
	doc.branch = branch
	doc.branch_code = BRANCH_CODE
	doc.is_head_office = 1
	doc.is_active = 1
	doc.company = company
	doc.default_warehouse = warehouses["selling"]
	doc.return_warehouse = warehouses["selling"]
	doc.damaged_warehouse = warehouses["damaged"]
	doc.transit_warehouse = warehouses["transit"]
	doc.default_price_list = PRICE_LIST
	doc.buying_price_list = BUYING_PRICE_LIST
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return doc.name


def ensure_counter(company: str, warehouse: str, branch: str,
                   name: str = COUNTER, code: str = "C1") -> str:
	"""A till. It is a POS Profile, because a POS Profile already is one."""
	if frappe.db.exists("POS Profile", name):
		return name

	doc = frappe.new_doc("POS Profile")
	doc.name = name
	doc.company = company
	doc.warehouse = warehouse
	doc.selling_price_list = PRICE_LIST
	doc.currency = "INR"
	doc.custom_branch = branch
	doc.tex_is_tex_counter = 1
	doc.tex_counter_code = code
	doc.tex_require_session = 1

	for mode in ("Cash", "Credit Card", "UPI"):
		if frappe.db.exists("Mode of Payment", mode):
			doc.append("payments", {"mode_of_payment": mode,
			                        "default": 1 if mode == "Cash" else 0,
			                        "allow_in_returns": 1})

	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name


def ensure_staff(email: str, full_name: str, branch: str, role: str) -> dict:
	"""A user, an employee behind it, and the roles that let them in."""
	if not frappe.db.exists("User", email):
		user = frappe.new_doc("User")
		user.email = email
		user.first_name = full_name
		user.send_welcome_email = 0
		user.flags.ignore_permissions = True
		user.insert(ignore_permissions=True)

	# Save only when a role is actually missing. Signing in bumps the User row's
	# `modified` behind whatever copy the document cache is holding, so an
	# unconditional save here fails the next class with "Document has been
	# modified after you have opened it" — and the whole class errors in
	# setUpClass, which reads as a broken feature rather than a stale fixture.
	user = frappe.get_doc("User", email)
	held = {row.role for row in user.roles}
	missing = [wanted for wanted in (role, "A3 Tex Staff")
	           if wanted not in held and frappe.db.exists("Role", wanted)]
	if missing:
		user.reload()
		for wanted in missing:
			user.append("roles", {"role": wanted})
		user.flags.ignore_permissions = True
		user.save(ignore_permissions=True)

	employee = frappe.db.get_value("Employee", {"user_id": email}, "name")
	if not employee:
		doc = frappe.new_doc("Employee")
		doc.first_name = full_name
		doc.employee_name = full_name
		doc.user_id = email
		doc.company = COMPANY
		doc.branch = branch
		doc.status = "Active"
		doc.date_of_joining = "2026-01-01"
		doc.date_of_birth = "1995-01-01"
		doc.gender = frappe.db.get_value("Gender", {}, "name") or "Male"
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)
		employee = doc.name

	from a3_tex.setup.staff_portal import ensure_sales_person

	ensure_sales_person(employee, full_name)
	return {"user": email, "employee": employee, "name": full_name}


# ---------------------------------------------------------------------------
def ensure_style() -> str:
	"""A garment template plus its size × colour variants."""
	if not frappe.db.exists("Item", STYLE):
		item = frappe.new_doc("Item")
		item.item_code = STYLE
		item.item_name = "Test Cotton Kurta"
		item.item_group = "Kurtis & Kurtas" if frappe.db.exists("Item Group", "Kurtis & Kurtas") else "Textile"
		item.stock_uom = "Nos"
		item.is_stock_item = 1
		item.tex_item_kind = "Garment"
		item.tex_sold_by = "Piece"
		item.tex_style_code = "KRT-TEST"
		item.tex_mrp = 1200
		if item.meta.has_field("gst_hsn_code"):
			item.gst_hsn_code = HSN_GARMENT
		item.has_variants = 1
		item.variant_based_on = "Item Attribute"
		item.append("attributes", {"attribute": "Tex Size"})
		item.append("attributes", {"attribute": "Tex Colour"})
		item.flags.ignore_permissions = True
		item.flags.ignore_mandatory = True
		item.insert(ignore_permissions=True)

	from erpnext.controllers.item_variant import create_variant, get_variant

	for size in STYLE_SIZES:
		for colour in STYLE_COLOURS:
			args = {"Tex Size": size, "Tex Colour": colour}
			if get_variant(STYLE, args=args):
				continue
			variant = create_variant(STYLE, args=args)
			variant.flags.ignore_permissions = True
			variant.flags.ignore_mandatory = True
			variant.insert(ignore_permissions=True)

	return STYLE


def ensure_fabric() -> str:
	"""Cloth: flat, by the metre, with a dye lot."""
	if frappe.db.exists("Item", FABRIC):
		return FABRIC

	item = frappe.new_doc("Item")
	item.item_code = FABRIC
	item.item_name = "Test Cotton 60 inch"
	item.item_group = "Cotton Fabric" if frappe.db.exists("Item Group", "Cotton Fabric") else "Textile"
	item.stock_uom = "Meter"
	item.is_stock_item = 1
	item.tex_item_kind = "Fabric"
	item.tex_sold_by = "Metre"
	item.tex_width_inch = 60
	item.tex_gsm = 140
	item.tex_mrp = 260
	if item.meta.has_field("gst_hsn_code"):
		item.gst_hsn_code = HSN_FABRIC
	item.has_batch_no = 1
	item.create_new_batch = 1
	item.batch_number_series = "LOT-.YYYY.-.####"
	item.flags.ignore_permissions = True
	item.flags.ignore_mandatory = True
	item.insert(ignore_permissions=True)
	return item.name


def set_price(item_code: str, rate: float, price_list: str = PRICE_LIST):
	existing = frappe.db.get_value("Item Price",
	                               {"item_code": item_code, "price_list": price_list}, "name")
	if existing:
		frappe.db.set_value("Item Price", existing, "price_list_rate", flt(rate))
		return existing

	doc = frappe.new_doc("Item Price")
	doc.item_code = item_code
	doc.price_list = price_list
	doc.price_list_rate = flt(rate)
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return doc.name


def receive_stock(item_code: str, qty: float, warehouse: str, rate: float = 100,
                  batch_no: str | None = None) -> str:
	"""Put stock on a shelf the way ERPNext does — a Stock Entry, never a Bin write."""
	doc = frappe.new_doc("Stock Entry")
	doc.stock_entry_type = "Material Receipt"
	doc.company = COMPANY
	row = doc.append("items", {
		"item_code": item_code,
		"qty": flt(qty),
		"t_warehouse": warehouse,
		"basic_rate": flt(rate),
		"allow_zero_valuation_rate": 0,
	})
	if batch_no:
		row.use_serial_batch_fields = 1
		row.batch_no = batch_no
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc.name


# ---------------------------------------------------------------------------
# Counter helpers
# ---------------------------------------------------------------------------
WALK_IN = "Test Walk-in"


def ensure_customer(name: str = WALK_IN) -> str:
	if frappe.db.exists("Customer", name):
		return name

	doc = frappe.new_doc("Customer")
	doc.customer_name = name
	doc.customer_type = "Individual"
	doc.customer_group = frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
	doc.territory = frappe.db.get_value("Territory", {"is_group": 0}, "name")
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name


def open_till(user: str, counter: str = COUNTER, cash_float: float = 2000.0) -> str:
	"""Open a session as `user`, the way the counter screen does."""
	from a3_tex.api.counter import open_session

	original = frappe.session.user
	try:
		frappe.set_user(user)
		result = open_session(counter, {"Cash": cash_float})
		return result["session"]
	finally:
		frappe.set_user(original)


def bill(session: str, lines: list[dict], tenders: list[dict],
         customer: str | None = None, is_return_of: str | None = None) -> str:
	"""A counter bill: Sales Invoice, is_pos, stock updated, stamped with the till.

	Phase 7's POS builds these properly; this is the minimum a counter-session
	test needs, and it stamps the same three fields the real one does.
	"""
	entry = frappe.get_doc("POS Opening Entry", session)
	profile = frappe.get_doc("POS Profile", entry.pos_profile)

	doc = frappe.new_doc("Sales Invoice")
	doc.customer = customer or ensure_customer()
	doc.company = entry.company
	doc.is_pos = 1
	doc.update_stock = 1
	doc.pos_profile = profile.name
	doc.selling_price_list = profile.selling_price_list
	doc.set_posting_time = 0

	if is_return_of:
		doc.is_return = 1
		doc.return_against = is_return_of

	for line in lines:
		doc.append("items", {
			"item_code": line["item_code"],
			"qty": flt(line["qty"]),
			"rate": flt(line["rate"]),
			"warehouse": line.get("warehouse") or profile.warehouse,
		})

	for tender in tenders:
		doc.append("payments", {
			"mode_of_payment": tender["mode"],
			"amount": flt(tender["amount"]),
		})

	doc.tex_pos_opening_entry = session
	doc.tex_counter = profile.name
	doc.tex_cashier = frappe.db.get_value(
		"Employee", {"user_id": entry.user, "status": "Active"}, "name")
	if doc.meta.has_field("branch"):
		doc.branch = frappe.db.get_value("POS Profile", profile.name, "custom_branch")

	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc.name


# ---------------------------------------------------------------------------
# Buying
# ---------------------------------------------------------------------------
SUPPLIER = "Test Mills"


def ensure_supplier(name: str = SUPPLIER) -> str:
	if frappe.db.exists("Supplier", name):
		return name

	doc = frappe.new_doc("Supplier")
	doc.supplier_name = name
	doc.supplier_group = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
	doc.tex_supplier_category = "Mill"
	doc.tex_credit_days = 30
	doc.tex_accepts_returns = 1
	doc.tex_return_window_days = 15
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name
