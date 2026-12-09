# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""A shop with a day behind it, for demos and UAT.

    bench --site <site> execute a3_tex.demo.install.run

Never runs on a customer's site. Everything it makes is prefixed or obviously
sample data, and `wipe.run()` takes it all out again.
"""

import frappe

from a3_tex.utils import parties
from frappe.utils import flt, nowdate

COMPANY = "Anjali Textiles"
ABBR = "ANJ"
BRANCH = "Kochi"
BRANCH_CODE = "KCH"
COUNTERS = [("TEX-KCH-C1", "C1"), ("TEX-KCH-C2", "C2")]
PRICE_LIST = "Anjali Selling"
BUYING_LIST = "Anjali Buying"

HSN_APPAREL = "61091000"
HSN_SAREE = "62114300"
HSN_FABRIC = "52081110"
HSN_HOME = "63022110"

STAFF = [
	("meera@anjalitextiles.test", "Meera Nair", "Tex Branch Manager"),
	("rahul@anjalitextiles.test", "Rahul Menon", "Tex Cashier"),
	("anju@anjalitextiles.test", "Anju Thomas", "Tex Salesperson"),
	("sabu@anjalitextiles.test", "Sabu Varghese", "Tex Purchase Officer"),
	# A second pair of hands on the floor, so the tablet's leaderboard and its
	# "whole shop" list have more than one name in them.
	("deepa@anjalitextiles.test", "Deepa Krishnan", "Tex Salesperson"),
]

# (code, name, group, hsn, mrp, cost, sizes, colours)
STYLES = [
	("KRT-2201", "Cotton Kurta", "Kurtis & Kurtas", HSN_APPAREL, 1299, 620,
	 ["S", "M", "L", "XL"], ["Maroon", "Navy Blue", "Mustard"]),
	("SHT-4410", "Formal Shirt", "Shirts", HSN_APPAREL, 899, 430,
	 ["M", "L", "XL"], ["White", "Sky Blue"]),
	("TSH-1180", "Round Neck T-Shirt", "T-Shirts", HSN_APPAREL, 499, 210,
	 ["S", "M", "L", "XL"], ["Black", "Olive", "White"]),
	("SAR-7702", "Kanchipuram Silk Saree", "Sarees", HSN_SAREE, 6500, 3900,
	 None, ["Maroon", "Bottle Green", "Gold"]),
]

# (code, name, group, hsn, per-metre MRP, cost, width, gsm)
FABRICS = [
	("FAB-COT-60", "Cotton Shirting 60\"", "Shirting", HSN_FABRIC, 260, 145, 60, 140),
	("FAB-SLK-44", "Raw Silk 44\"", "Silk Fabric", HSN_FABRIC, 780, 480, 44, 90),
	("FAB-SUI-58", "Poly-Viscose Suiting 58\"", "Suiting", HSN_FABRIC, 540, 320, 58, 220),
]

HOME = [
	("BED-DBL-01", "Double Bedsheet Set", "Bedsheets", HSN_HOME, 1450, 780),
	("TWL-BTH-02", "Bath Towel", "Towels", HSN_HOME, 349, 165),
]

CUSTOMERS = [
	("Lakshmi Pillai", "9847012345"),
	("Joseph Mathew", "9895067890"),
	("Fathima Rasheed", "9744055512"),
	("Anjali Menon", "9847112233"),
	("Rajesh Nair", "9995443321"),
	("Sameera Beevi", "9846778890"),
	("Thomas Varghese", "9744332210"),
	("Devika Suresh", "9061225577"),
	("Walk-in Customer", None),
]


# Who the shop buys from. The GSTINs are real in shape — the check digit is the
# one india_compliance computes — because the state code in the first two digits
# is what decides IGST against CGST/SGST, and a demo with invalid numbers cannot
# show the difference. 32 is Kerala, 33 Tamil Nadu, 24 Gujarat.
#
# (name, category, gstin, mobile, credit days, lead days, takes returns, window)
SUPPLIERS = [
	("Erode Cotton Mills", "Mill", "33AAACT5678K1ZZ", "9443012233", 45, 12, 1, 30),
	("Karur Home Textiles", "Mill", "33AAGCT7890P1ZH", "9345567788", 30, 10, 1, 21),
	("Surat Silk House", "Wholesaler / Distributor", "24AAFCS9012M1Z6",
	 "9825443311", 30, 8, 1, 15),
	("Kalamassery Knitwear", "Mill", "32AAECK3456L1ZG", "9847667755", 21, 5, 1, 30),
	("Kochi Trims & Accessories", "Accessory Vendor", "32AABCE1234F1ZE",
	 "9895223344", 15, 3, 0, 0),
	("P.K. Ravindran & Sons", "Commission Agent", None, "9744889900", 0, 4, 1, 10),
]

# A season's buying, in all three shapes the screen makes: an order still out
# with the mill, goods received against no bill yet, and bills that came with
# the goods. `bill_no` is the supplier's own number and is how the returns below
# find what they are coming off.
DELIVERIES = [
	{
		"supplier": "Erode Cotton Mills", "stage": "Purchase Invoice",
		"bill_no": "ECM/2609/118",
		"rows": [
			{"template": "KRT-2201", "colour": "Maroon",
			 "run": {"S": 4, "M": 8, "L": 8, "XL": 4}, "rate": 620, "mrp": 1299},
			{"template": "KRT-2201", "colour": "Navy Blue",
			 "run": {"M": 6, "L": 6, "XL": 3}, "rate": 620, "mrp": 1299},
		],
	},
	{
		"supplier": "Erode Cotton Mills", "stage": "Purchase Order",
		"bill_no": None,
		"rows": [
			{"template": "SHT-4410", "colour": "White",
			 "run": {"M": 6, "L": 8, "XL": 4}, "rate": 430, "mrp": 899},
			{"template": "SHT-4410", "colour": "Sky Blue",
			 "run": {"M": 4, "L": 6, "XL": 3}, "rate": 430, "mrp": 899},
		],
	},
	{
		"supplier": "Kalamassery Knitwear", "stage": "Purchase Receipt",
		"bill_no": "KKW/26/0771",
		"rows": [
			{"template": "TSH-1180", "colour": "Black",
			 "run": {"S": 6, "M": 10, "L": 10, "XL": 6}, "rate": 210, "mrp": 499},
			{"template": "TSH-1180", "colour": "Olive",
			 "run": {"M": 6, "L": 6}, "rate": 210, "mrp": 499},
		],
	},
	{
		"supplier": "Surat Silk House", "stage": "Purchase Invoice",
		"bill_no": "SSH/26/0442",
		"rows": [
			# A saree has a colour and no size, so its run is one unsized cell.
			{"template": "SAR-7702", "colour": "Maroon", "run": {"": 4},
			 "rate": 3900, "mrp": 6500},
			{"template": "SAR-7702", "colour": "Bottle Green", "run": {"": 3},
			 "rate": 3900, "mrp": 6500},
			{"item_code": "FAB-SLK-44", "qty": 40, "rate": 480, "mrp": 780},
		],
	},
	{
		"supplier": "Karur Home Textiles", "stage": "Purchase Receipt",
		"bill_no": "KHT/26-27/091",
		"rows": [
			{"item_code": "BED-DBL-01", "qty": 12, "rate": 780, "mrp": 1450},
			{"item_code": "TWL-BTH-02", "qty": 24, "rate": 165, "mrp": 349},
		],
	},
	{
		"supplier": "P.K. Ravindran & Sons", "stage": "Purchase Invoice",
		"bill_no": "PKR/0312",
		"rows": [
			{"item_code": "FAB-COT-60", "qty": 90, "rate": 145, "mrp": 260},
			{"item_code": "FAB-SUI-58", "qty": 60, "rate": 320, "mrp": 540},
		],
	},
]

# What went back, and why. Each comes off the delivery with that bill number, so
# a return is always against goods the shop actually took in.
#
# (their bill number, reason, remark, [(item hint, qty going back)])
RETURNS = [
	("ECM/2609/118", "Quality Rejection",
	 "Side seams open on three kurtas. Photographed before packing.",
	 [("KRT-2201", 3)]),
	("SSH/26/0442", "Damaged in Transit",
	 "One saree water-marked along the fold. Transporter informed.",
	 [("SAR-7702", 1)]),
	("KHT/26-27/091", "Excess Supply",
	 "Six bath towels over what was ordered. Going back with their van.",
	 [("TWL-BTH-02", 6)]),
]


def run(with_shift: bool = True):
	"""Seed the shop. Safe to re-run."""
	company = _company()
	_mode_accounts(company)
	warehouses = _warehouses(company)
	_branch()
	_price_lists()
	profile = _branch_profile(company, warehouses)
	counters = _counters(company, warehouses["selling"])
	staff = _staff()
	_catalogue()
	_stock(warehouses["selling"])
	_customers()
	_suppliers()

	frappe.db.commit()
	print(f"\n  shop      : {COMPANY} · {BRANCH}")
	print(f"  counters  : {', '.join(name for name, _ in COUNTERS)}")
	print(f"  staff     : {len(staff)}")
	print(f"  items     : {frappe.db.count('Item', {'tex_item_kind': ['!=', '']})}")
	print(f"  suppliers : {len(SUPPLIERS)}")

	_a_season_of_buying(staff)

	if with_shift:
		_a_days_trade(counters[0], staff)
		floor()

	frappe.db.commit()
	print("\n  Sign in at /tex/login as rahul@anjalitextiles.test / tex1234")
	print("  Tablets at /texmobile/login as anju@anjalitextiles.test / tex1234\n")
	return {"company": company, "branch": BRANCH, "profile": profile}


# ---------------------------------------------------------------------------
def _company() -> str:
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

	if not frappe.db.get_single_value("Global Defaults", "default_company"):
		frappe.db.set_single_value("Global Defaults", "default_company", doc.name)
	return doc.name


def _mode_accounts(company: str):
	from a3_tex.setup.install_defaults import ensure_mode_accounts

	ensure_mode_accounts(company)


def _warehouses(company: str) -> dict:
	made = {}
	for key, label in (("selling", "Shop Floor"), ("damaged", "Damaged"),
	                   ("transit", "In Transit")):
		full = f"{label} - {ABBR}"
		if not frappe.db.exists("Warehouse", full):
			doc = frappe.new_doc("Warehouse")
			doc.warehouse_name = label
			doc.company = company
			doc.is_group = 0
			doc.flags.ignore_permissions = True
			doc.flags.ignore_mandatory = True
			doc.insert(ignore_permissions=True)
			full = doc.name
		made[key] = full
	return made


def _branch() -> str:
	if not frappe.db.exists("Branch", BRANCH):
		doc = frappe.new_doc("Branch")
		doc.branch = BRANCH
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
	return BRANCH


def _price_lists():
	for name, buying in ((PRICE_LIST, 0), (BUYING_LIST, 1)):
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


def _branch_profile(company: str, warehouses: dict) -> str:
	if frappe.db.exists("Tex Branch Profile", BRANCH):
		return BRANCH

	doc = frappe.new_doc("Tex Branch Profile")
	doc.branch = BRANCH
	doc.branch_code = BRANCH_CODE
	# Only claim it if nothing else has — a chain has one head office, and a
	# leftover shop from another exercise should not block seeding this one.
	doc.is_head_office = 0 if frappe.db.exists("Tex Branch Profile", {"is_head_office": 1}) else 1
	doc.is_active = 1
	doc.company = company
	doc.address = "M G Road, Ernakulam, Kochi 682035"
	doc.contact_no = "0484 2345678"
	doc.state_code = "32"
	doc.default_warehouse = warehouses["selling"]
	doc.return_warehouse = warehouses["selling"]
	doc.damaged_warehouse = warehouses["damaged"]
	doc.transit_warehouse = warehouses["transit"]
	doc.default_price_list = PRICE_LIST
	doc.buying_price_list = BUYING_LIST
	doc.working_hours_from = "09:30:00"
	doc.working_hours_to = "21:00:00"
	doc.monthly_sales_target = 1800000
	doc.daily_footfall_target = 120
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return doc.name


def _counters(company: str, warehouse: str) -> list[str]:
	made = []
	for name, code in COUNTERS:
		if not frappe.db.exists("POS Profile", name):
			doc = frappe.new_doc("POS Profile")
			doc.name = name
			doc.company = company
			doc.warehouse = warehouse
			doc.selling_price_list = PRICE_LIST
			doc.currency = "INR"
			doc.custom_branch = BRANCH
			doc.tex_is_tex_counter = 1
			doc.tex_counter_code = code
			doc.tex_require_session = 1
			doc.tex_max_cash_in_drawer = 40000
			for mode in ("Cash", "UPI", "Credit Card", "Debit Card"):
				if frappe.db.exists("Mode of Payment", mode):
					doc.append("payments", {"mode_of_payment": mode,
					                        "default": 1 if mode == "Cash" else 0,
					                        "allow_in_returns": 1})
			doc.flags.ignore_permissions = True
			doc.flags.ignore_mandatory = True
			doc.insert(ignore_permissions=True)
		made.append(name)
	return made


def _staff() -> list[dict]:
	from a3_tex.setup.staff_portal import ensure_sales_person

	people = []
	for email, name, role in STAFF:
		if not frappe.db.exists("User", email):
			user = frappe.new_doc("User")
			user.email = email
			user.first_name = name.split()[0]
			user.last_name = " ".join(name.split()[1:])
			user.send_welcome_email = 0
			user.new_password = "tex1234"
			user.flags.ignore_password_policy = True
			user.flags.ignore_permissions = True
			user.insert(ignore_permissions=True)

		user = frappe.get_doc("User", email)
		held = {row.role for row in user.roles}
		for wanted in (role, "A3 Tex Staff"):
			if wanted not in held and frappe.db.exists("Role", wanted):
				user.append("roles", {"role": wanted})
		user.flags.ignore_permissions = True
		user.save(ignore_permissions=True)

		employee = frappe.db.get_value("Employee", {"user_id": email}, "name")
		if not employee:
			doc = frappe.new_doc("Employee")
			doc.first_name = name.split()[0]
			doc.last_name = " ".join(name.split()[1:])
			doc.employee_name = name
			doc.user_id = email
			doc.company = COMPANY
			doc.branch = BRANCH
			doc.status = "Active"
			doc.date_of_joining = "2024-06-01"
			doc.date_of_birth = "1994-03-15"
			doc.gender = "Female" if name.split()[0] in ("Meera", "Anju", "Fathima") else "Male"
			doc.flags.ignore_permissions = True
			doc.flags.ignore_mandatory = True
			doc.insert(ignore_permissions=True)
			employee = doc.name

		ensure_sales_person(employee, name)
		people.append({"user": email, "employee": employee, "name": name, "role": role})

	from a3_tex.setup.staff_portal import _convert

	for person in people:
		if person["role"] != "Tex Branch Manager":
			_convert(person["user"], None)
	return people


# ---------------------------------------------------------------------------
def _catalogue():
	from erpnext.controllers.item_variant import create_variant, get_variant

	for code, name, group, hsn, mrp, _cost, sizes, colours in STYLES:
		if not frappe.db.exists("Item", code):
			item = frappe.new_doc("Item")
			item.item_code = code
			item.item_name = name
			item.item_group = group if frappe.db.exists("Item Group", group) else "Textile"
			item.stock_uom = "Nos"
			item.is_stock_item = 1
			item.tex_item_kind = "Garment"
			item.tex_sold_by = "Piece"
			item.tex_style_code = code
			item.tex_mrp = mrp
			item.tex_composition = "100% Cotton" if "Cotton" in name else None
			item.gst_hsn_code = hsn
			item.has_variants = 1
			item.variant_based_on = "Item Attribute"
			if sizes:
				item.append("attributes", {"attribute": "Tex Size"})
			item.append("attributes", {"attribute": "Tex Colour"})
			item.flags.ignore_permissions = True
			item.flags.ignore_mandatory = True
			item.insert(ignore_permissions=True)

		for colour in colours:
			for size in (sizes or [None]):
				args = {"Tex Colour": colour}
				if size:
					args["Tex Size"] = size
				if get_variant(code, args=args):
					continue
				variant = create_variant(code, args=args)
				variant.flags.ignore_permissions = True
				variant.flags.ignore_mandatory = True
				variant.insert(ignore_permissions=True)

	for code, name, group, hsn, mrp, _cost, width, gsm in FABRICS:
		if frappe.db.exists("Item", code):
			continue
		item = frappe.new_doc("Item")
		item.item_code = code
		item.item_name = name
		item.item_group = group if frappe.db.exists("Item Group", group) else "Fabric"
		item.stock_uom = "Meter"
		item.is_stock_item = 1
		item.tex_item_kind = "Fabric"
		item.tex_sold_by = "Metre"
		item.tex_width_inch = width
		item.tex_gsm = gsm
		item.tex_mrp = mrp
		item.gst_hsn_code = hsn
		item.has_batch_no = 1
		item.create_new_batch = 1
		item.batch_number_series = "LOT-.YYYY.-.####"
		item.flags.ignore_permissions = True
		item.flags.ignore_mandatory = True
		item.insert(ignore_permissions=True)

	for code, name, group, hsn, mrp, _cost in HOME:
		if frappe.db.exists("Item", code):
			continue
		item = frappe.new_doc("Item")
		item.item_code = code
		item.item_name = name
		item.item_group = group if frappe.db.exists("Item Group", group) else "Home Textiles"
		item.stock_uom = "Nos"
		item.is_stock_item = 1
		item.tex_item_kind = "Made-up"
		item.tex_sold_by = "Piece"
		item.tex_mrp = mrp
		item.gst_hsn_code = hsn
		item.flags.ignore_permissions = True
		item.flags.ignore_mandatory = True
		item.insert(ignore_permissions=True)


def _stock(warehouse: str):
	"""Put the shelves up. One Stock Entry, never a Bin write."""
	from a3_tex.api.labels import _ensure

	wanted = []
	for code, _n, _g, _h, mrp, cost, _s, _c in STYLES:
		for variant in frappe.get_all("Item", filters={"variant_of": code}, pluck="name"):
			wanted.append((variant, 8, cost, mrp))
	for code, _n, _g, _h, mrp, cost, _w, _gsm in FABRICS:
		wanted.append((code, 120, cost, mrp))
	for code, _n, _g, _h, mrp, cost in HOME:
		wanted.append((code, 15, cost, mrp))

	# Top the shelf up to the target rather than skipping anything that already
	# has a Bin row. A part-seeded shop can hold a *negative* quantity — a bin
	# exists but the goods were sold before they were received — and "skip if a
	# bin exists" leaves it there, which then fails the next sale with a message
	# about negative stock rather than about seeding.
	needed = []
	for code, qty, cost, mrp in wanted:
		on_hand = flt(frappe.db.get_value(
			"Bin", {"item_code": code, "warehouse": warehouse}, "actual_qty"))
		short = flt(qty) - on_hand
		if short > 0:
			needed.append((code, short, cost, mrp))

	for code, _qty, _cost, mrp in wanted:
		_ensure(code)
		if not frappe.db.exists("Item Price",
		                        {"item_code": code, "price_list": PRICE_LIST}):
			price = frappe.new_doc("Item Price")
			price.item_code = code
			price.price_list = PRICE_LIST
			price.price_list_rate = flt(mrp)
			price.flags.ignore_permissions = True
			price.insert(ignore_permissions=True)

	if not needed:
		return

	entry = frappe.new_doc("Stock Entry")
	entry.stock_entry_type = "Material Receipt"
	entry.company = COMPANY
	for code, qty, cost, _mrp in needed:
		entry.append("items", {"item_code": code, "qty": qty,
		                       "t_warehouse": warehouse, "basic_rate": flt(cost)})
	entry.flags.ignore_permissions = True
	entry.insert(ignore_permissions=True)
	entry.submit()


def _customers():
	for name, mobile in CUSTOMERS:
		if frappe.db.exists("Customer", name):
			continue
		doc = frappe.new_doc("Customer")
		doc.customer_name = name
		doc.customer_type = "Individual"
		doc.customer_group = parties.customer_group()
		doc.territory = parties.territory()
		if mobile and doc.meta.has_field("tex_mobile_no"):
			doc.tex_mobile_no = mobile
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)


# ---------------------------------------------------------------------------
# A day at the counter
def _suppliers():
	"""The mills and wholesalers the shop buys from.

	`supplier_group` is left as the site has it — this bench's Supplier Groups
	were never seeded and the field is not mandatory, so inventing a group here
	would be a master the app does not own showing up out of nowhere.
	"""
	for name, category, gstin, mobile, credit, lead, returns, window in SUPPLIERS:
		if frappe.db.exists("Supplier", name):
			# A number is worth backfilling onto a supplier seeded before there
			# was anywhere to show one.
			if mobile and frappe.db.has_column("Supplier", "mobile_no") and not \
					frappe.db.get_value("Supplier", name, "mobile_no"):
				frappe.db.set_value("Supplier", name, "mobile_no", mobile,
				                    update_modified=False)
			continue

		doc = frappe.new_doc("Supplier")
		doc.supplier_name = name
		doc.supplier_type = "Company"
		if doc.meta.has_field("mobile_no"):
			doc.mobile_no = mobile
		if doc.meta.has_field("gstin"):
			doc.gstin = gstin
			doc.gst_category = "Registered Regular" if gstin else "Unregistered"
		doc.tex_supplier_category = category
		doc.tex_credit_days = credit
		doc.tex_lead_time_days = lead
		doc.tex_accepts_returns = returns
		doc.tex_return_window_days = window
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)


def _a_season_of_buying(staff: list[dict]):
	"""What came in from the mills, and what went back.

	Posted through `api.purchase` and `api.purchase_return` as the shop's own
	purchase officer rather than written here by hand, so the demo proves the
	same path the screens use — the size run expanded into SKUs, the retail
	prices published, and the stock and GST posted by ERPNext.

	Re-runnable a delivery at a time. A shop part-way through seeding should
	gain what it is missing, not a second copy of what it already has.
	"""
	officer = next(p for p in staff if p["role"] == "Tex Purchase Officer")
	original = frappe.session.user
	try:
		frappe.set_user(officer["user"])

		from a3_tex.api.purchase import save_purchase, submit_purchase

		posted, made = {}, 0
		for delivery in DELIVERIES:
			already = _bought_before(delivery)
			if already:
				posted[delivery["bill_no"]] = already
				continue

			saved = save_purchase({
				"doctype": delivery["stage"],
				"supplier": delivery["supplier"],
				"bill_no": delivery["bill_no"],
				"bill_date": nowdate(),
				"rows": delivery["rows"],
			})
			submit_purchase(saved["doctype"], saved["name"], print_labels=0)
			# An order is out with the mill and nothing has arrived against it,
			# so it is not something goods can be sent back off.
			if delivery["stage"] != "Purchase Order":
				posted[delivery["bill_no"]] = saved
			frappe.db.commit()
			made += 1

		print(f"  bought    : {made} new of {len(DELIVERIES)} deliveries, from "
		      f"{len({d['supplier'] for d in DELIVERIES})} suppliers")
		_goods_going_back(posted)
	finally:
		frappe.set_user(original)


def _bought_before(delivery: dict) -> dict | None:
	"""The document this delivery already made, if the demo has run before.

	A supplier's own bill number identifies it; an order has none, so that one
	is recognised by being the only order this demo raises on that mill.
	"""
	from a3_tex.api.purchase import their_number_field

	doctype = delivery["stage"]
	filters = {"company": COMPANY, "docstatus": ["<", 2]}
	# A return carries its original's number and supplier, so without this the
	# debit note raised against a delivery looks like the delivery itself.
	if frappe.db.has_column(doctype, "is_return"):
		filters["is_return"] = 0
	# Which column holds their number differs by doctype — a receipt keeps it as
	# the supplier's delivery note — and an order has none at all.
	field = their_number_field(doctype) if delivery["bill_no"] else None
	if field:
		filters[field] = delivery["bill_no"]
	else:
		filters["supplier"] = delivery["supplier"]

	name = frappe.db.get_value(doctype, filters, "name")
	return {"doctype": doctype, "name": name} if name else None


def _goods_going_back(posted: dict):
	"""A few returns to the supplier, off deliveries the shop actually took in."""
	from a3_tex.api.purchase_return import returnable_lines, save_return, submit_return

	made = 0
	for bill_no, reason, remark, wanted in RETURNS:
		source = posted.get(bill_no)
		if not source or frappe.db.exists(
			"Tex Purchase Return", {"return_against": source["name"], "docstatus": ["<", 2]}
		):
			continue

		available = returnable_lines(source["doctype"], source["name"])["lines"]
		lines = []
		for hint, qty in wanted:
			for row in available:
				if row["item_code"].startswith(hint) and flt(row["returnable"]) >= qty:
					lines.append({"row": row["row"], "qty": qty})
					break

		if not lines:
			continue

		doc = save_return({
			"against_doctype": source["doctype"], "against": source["name"],
			"reason": reason, "remarks": remark, "lines": lines,
		})
		submit_return(doc["name"])
		frappe.db.commit()
		made += 1

	print(f"  sent back : {made} new return(s) to suppliers")


# ---------------------------------------------------------------------------
def _a_days_trade(counter: str, staff: list[dict]):
	"""Open a till, sell a few things, take one back, and close it short.

	Phase 7's POS builds these bills properly. Until then this writes the same
	document the counter will: a Sales Invoice, `is_pos`, stock updated, stamped
	with the session — so the day-close has something real to count.
	"""
	cashier = next(p for p in staff if p["role"] == "Tex Cashier")

	if frappe.db.exists("POS Opening Entry",
	                    {"user": cashier["user"], "status": "Open", "docstatus": 1}):
		print("  a till is already open — leaving the day as it is")
		return

	if frappe.db.count("Sales Invoice", {"company": COMPANY, "docstatus": 1}):
		print("  this shop has already traded — leaving its books alone")
		return

	original = frappe.session.user
	try:
		frappe.set_user(cashier["user"])

		from a3_tex.api.counter import close_session, open_session, session_totals

		session = open_session(counter, {"Cash": 3000})["session"]

		kurta = _a_variant("KRT-2201", "M", "Maroon")
		shirt = _a_variant("SHT-4410", "L", "White")
		tshirt = _a_variant("TSH-1180", "M", "Black")

		bills = [
			# (lines, tenders, customer)
			([(kurta, 1, 1299)], [("Cash", 1500)], "Lakshmi Pillai"),
			([(shirt, 2, 899), (tshirt, 1, 499)], [("UPI", 2297)], "Joseph Mathew"),
			([("FAB-COT-60", 3.5, 260)], [("Cash", 1000)], "Fathima Rasheed"),
			([(tshirt, 2, 499)], [("Cash", 500), ("Credit Card", 498)], "Walk-in Customer"),
			([("BED-DBL-01", 1, 1450)], [("Cash", 1450)], "Walk-in Customer"),
		]

		made = []
		for lines, tenders, customer in bills:
			made.append(_bill(session, counter, lines, tenders, customer))

		# One shirt comes back — the size was wrong.
		_bill(session, counter, [(shirt, -1, 899)], [("Cash", -899)],
		      "Joseph Mathew", is_return_of=made[1])

		totals = session_totals()
		expected = flt(totals["expected_cash"])
		# Twenty rupees light, so the variance journal is worth looking at.
		close_session({"counted_cash": expected - 20})

		print(f"  a day's trade: {len(made)} bills, 1 return, "
		      f"till closed Rs 20 short of {expected:,.2f}")
	finally:
		frappe.set_user(original)


def _a_variant(template: str, size: str | None, colour: str) -> str:
	from erpnext.controllers.item_variant import get_variant

	args = {"Tex Colour": colour}
	if size:
		args["Tex Size"] = size
	return get_variant(template, args=args)


def _bill(session: str, counter: str, lines, tenders, customer: str,
          is_return_of: str | None = None) -> str:
	entry = frappe.get_doc("POS Opening Entry", session)
	profile = frappe.get_doc("POS Profile", counter)

	doc = frappe.new_doc("Sales Invoice")
	doc.customer = customer
	doc.company = entry.company
	doc.is_pos = 1
	doc.update_stock = 1
	doc.pos_profile = counter
	doc.selling_price_list = profile.selling_price_list
	if is_return_of:
		doc.is_return = 1
		doc.return_against = is_return_of

	for item_code, qty, rate in lines:
		doc.append("items", {"item_code": item_code, "qty": flt(qty), "rate": flt(rate),
		                     "warehouse": profile.warehouse})
	for mode, amount in tenders:
		doc.append("payments", {"mode_of_payment": mode, "amount": flt(amount)})

	doc.tex_pos_opening_entry = session
	doc.tex_counter = counter
	doc.tex_cashier = frappe.db.get_value(
		"Employee", {"user_id": entry.user, "status": "Active"}, "name")
	if doc.meta.has_field("branch"):
		doc.branch = BRANCH

	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc.name


# ---------------------------------------------------------------------------
# The floor: customers being served on the tablets
# ---------------------------------------------------------------------------
# A morning on the shop floor, in every state a floor session can be in, so the
# tablet's lists and the counter's Floor popup both have something to show.
#
# (customer, mobile, salesperson, basket, what happened, note)
#   basket: (style or item, size, colour, qty) — size and colour None for flat items
#   what happened: "open", "sent", "at counter", "billed", or ("lost", reason)
FLOOR = [
	("Lakshmi Pillai", "9847012345", "anju@anjalitextiles.test",
	 [("KRT-2201", "M", "Maroon", 1), ("FAB-COT-60", None, None, 2.25)],
	 "billed", "Looking for: Kurta\nLining for the kurta"),
	("Arun Kumar", "9895011223", "anju@anjalitextiles.test",
	 [("SHT-4410", "L", "White", 2), ("FAB-SUI-58", None, None, 3.25)],
	 "sent", "Looking for: Shirt, Suiting\nSuit to be stitched outside"),
	("Divya Pillai", "9539077889", "deepa@anjalitextiles.test",
	 [("TSH-1180", "M", "Black", 2), ("TWL-BTH-02", None, None, 2)],
	 "sent", "Looking for: Kids"),
	("Ramesh Nair", "9961022334", "anju@anjalitextiles.test",
	 [("BED-DBL-01", None, None, 1), ("TWL-BTH-02", None, None, 4)],
	 "at counter", "Looking for: Home linen"),
	("Sneha Menon", "9744055667", "meera@anjalitextiles.test",
	 [("FAB-SLK-44", None, None, 5.5), ("SAR-7702", None, "Maroon", 1)],
	 "open", "Looking for: Bridal\nWants a matching blouse piece"),
	("Fathima Rasheed", "9744055512", "deepa@anjalitextiles.test",
	 [("KRT-2201", "L", "Navy Blue", 2)],
	 "open", "Looking for: Kurta, Saree\nWedding next week"),
	("Joseph Mathew", "9895067890", "anju@anjalitextiles.test",
	 [("TSH-1180", "L", "Black", 1)],
	 ("lost", "Size not available"), "Wanted 3XL in navy"),
	("Priyanka Das", "9447001122", "deepa@anjalitextiles.test",
	 [("SAR-7702", None, "Maroon", 1)],
	 ("lost", "Price"), "Will compare and come back"),
]


def floor() -> dict:
	"""Put a morning's customers on the floor tablets — and one through the till.

	    bench --site <site> execute a3_tex.demo.install.floor

	Built through the same endpoints the tablet and the counter call, as the
	people who would call them: a salesperson starts and fills each basket, the
	cashier takes one to the till and bills it, and picks up another. A till is
	opened for the cashier if none is, so the counter's Floor list can be tried
	straight away. Safe to re-run: a shop that already has floor customers today
	is left as it is.
	"""
	from a3_tex.api import floor as tablet
	from a3_tex.api.pos import take_floor_session

	if frappe.db.count("Tex Sales Session", {"branch": BRANCH, "opened_at": [">=", nowdate()]}):
		print("  floor     : customers already on the floor today — leaving them be")
		return {}

	staff = _staff()
	cashier = next(p for p in staff if p["role"] == "Tex Cashier")["user"]
	original = frappe.session.user
	made = {}
	till = None
	try:
		for customer, mobile, seller, basket, outcome, note in FLOOR:
			_as(seller)
			tablet.choose_branch(BRANCH)
			started = tablet.start({"customer_name": customer, "mobile_no": mobile, "notes": note})
			if "session" not in started:
				continue
			name = started["session"]["name"]
			tablet.add(name, [_floor_line(*line) for line in basket])

			if outcome in ("sent", "at counter", "billed"):
				tablet.send_to_counter(name)
			elif isinstance(outcome, tuple):
				tablet.cancel(name, reason=outcome[1], note=note.split("\n")[-1])
			made[name] = outcome

		_as(cashier)
		till = _open_till_for_the_floor()
		if till:
			for name, outcome in made.items():
				if outcome == "at counter":
					take_floor_session(name)
				elif outcome == "billed":
					_bill_from_the_floor(name)
	finally:
		_as(original)

	frappe.db.commit()
	counts = {}
	for status in frappe.get_all("Tex Sales Session", filters={"name": ["in", list(made) or [""]]},
	                             pluck="status"):
		counts[status] = counts.get(status, 0) + 1
	print(f"  floor     : {len(made)} customers on the tablets — "
	      + ", ".join(f"{n} {status.lower()}" for status, n in sorted(counts.items()))
	      + (f"; till {till} open for the counter" if till else ""))
	return {"sessions": list(made), "till": till}


def _as(user: str):
	"""Act as somebody else — and forget whom `_me()` remembered last."""
	frappe.set_user(user)
	if hasattr(frappe.local, "a3_tex_employee"):
		del frappe.local.a3_tex_employee


def _floor_line(code: str, size: str | None, colour: str | None, qty: float) -> dict:
	"""One line as the tablet would send it: a real SKU, and a dye lot for cloth."""
	from a3_tex.api.catalogue import _warehouses
	from a3_tex.api.pos import _batches

	item_code = _a_variant(code, size, colour) if (size or colour) else code
	line = {"item_code": item_code, "qty": qty, "source": "Stock"}
	if frappe.db.get_value("Item", item_code, "has_batch_no"):
		lots = _batches(item_code, _warehouses(BRANCH))
		if lots:
			line["batch_no"] = lots[0]["batch_no"]
	return line


def _open_till_for_the_floor() -> str | None:
	"""The signed-in cashier's open till, opening one with a float if there is none."""
	from a3_tex.api.counter import _session, open_session

	session = _session(required=False)
	if session:
		return session.pos_profile
	try:
		open_session(COUNTERS[0][0], {"Cash": 2000})
	except frappe.ValidationError as error:
		print(f"  floor     : could not open a till for the counter ({error})")
		return None
	return COUNTERS[0][0]


def _bill_from_the_floor(name: str) -> str:
	"""Exactly what the counter does: take the basket, draft it, take the money."""
	from a3_tex.api.pos import checkout, save_draft, take_floor_session

	cart = take_floor_session(name)
	items = []
	for row in cart["items"]:
		line = {"item_code": row["item_code"], "qty": row["qty"], "rate": row["rate"], "uom": row["uom"]}
		if row.get("batch_no"):
			line["batch_no"] = row["batch_no"]
		items.append(line)

	payload = {"customer": cart["customer"], "sales_session": name, "items": items}
	draft = save_draft(payload)
	paid = checkout({**payload, "invoice": draft["invoice"],
	                 "tenders": [{"mode": "Cash", "amount": draft["rounded_total"]}]})
	return paid["invoice"]


# ---------------------------------------------------------------------------
# A second shop
# ---------------------------------------------------------------------------
# One Company, two shops. Everything the app claims about keeping them apart —
# a cashier seeing only their own till, a report narrowing itself, a counter
# refusing another shop's document — is only worth believing if there is a
# second shop to be kept apart from.
SECOND = {
	"branch": "Kozhikode",
	"code": "KZD",
	"address": "Mavoor Road, Kozhikode 673004",
	"phone": "0495 2765432",
	"counter": ("TEX-KZD-C1", "C1"),
	"staff": [
		("priya@anjalitextiles.test", "Priya Menon", "Tex Branch Manager"),
		("vinod@anjalitextiles.test", "Vinod Kumar", "Tex Cashier"),
	],
}


def add_second_shop(with_trade: bool = True) -> dict:
	"""Open Kozhikode.

	    bench --site <site> execute a3_tex.demo.install.add_second_shop
	"""
	company = _company()
	shelf = _second_warehouse(company)
	_second_branch()
	profile = _second_profile(company, shelf)
	counter = _second_counter(company, shelf)
	staff = _second_staff()
	_second_stock(shelf)

	frappe.db.commit()
	print(f"\n  shop     : {SECOND['branch']} ({SECOND['code']})")
	print(f"  counter  : {counter}")
	print(f"  staff    : {', '.join(p['user'] for p in staff)}")

	if with_trade:
		_a_days_trade_at(counter, staff, shelf)

	frappe.db.commit()
	print(f"\n  Sign in at /tex/login as {SECOND['staff'][1][0]} / tex1234\n")
	return {"branch": SECOND["branch"], "profile": profile, "counter": counter}


def _second_warehouse(company: str) -> str:
	name = f"Kozhikode Floor - {ABBR}"
	if frappe.db.exists("Warehouse", name):
		return name

	doc = frappe.new_doc("Warehouse")
	doc.warehouse_name = "Kozhikode Floor"
	doc.company = company
	doc.is_group = 0
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name


def _second_branch() -> str:
	if not frappe.db.exists("Branch", SECOND["branch"]):
		doc = frappe.new_doc("Branch")
		doc.branch = SECOND["branch"]
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
	return SECOND["branch"]


def _second_profile(company: str, shelf: str) -> str:
	if frappe.db.exists("Tex Branch Profile", SECOND["branch"]):
		return SECOND["branch"]

	doc = frappe.new_doc("Tex Branch Profile")
	doc.branch = SECOND["branch"]
	doc.branch_code = SECOND["code"]
	doc.is_head_office = 0          # Kochi already is
	doc.is_active = 1
	doc.company = company
	doc.address = SECOND["address"]
	doc.contact_no = SECOND["phone"]
	doc.state_code = "32"
	doc.default_warehouse = shelf
	doc.return_warehouse = shelf
	doc.default_price_list = PRICE_LIST
	doc.buying_price_list = BUYING_LIST
	doc.working_hours_from = "09:30:00"
	doc.working_hours_to = "20:30:00"
	doc.monthly_sales_target = 900000
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return doc.name


def _second_counter(company: str, shelf: str) -> str:
	name, code = SECOND["counter"]
	if frappe.db.exists("POS Profile", name):
		return name

	doc = frappe.new_doc("POS Profile")
	doc.name = name
	doc.company = company
	doc.warehouse = shelf
	doc.selling_price_list = PRICE_LIST
	doc.currency = "INR"
	doc.custom_branch = SECOND["branch"]
	doc.tex_is_tex_counter = 1
	doc.tex_counter_code = code
	doc.tex_require_session = 1
	for mode in ("Cash", "UPI", "Credit Card"):
		if frappe.db.exists("Mode of Payment", mode):
			doc.append("payments", {"mode_of_payment": mode,
			                        "default": 1 if mode == "Cash" else 0,
			                        "allow_in_returns": 1})
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name


def _second_staff() -> list[dict]:
	from a3_tex.setup.staff_portal import _convert, ensure_sales_person

	people = []
	for email, name, role in SECOND["staff"]:
		if not frappe.db.exists("User", email):
			user = frappe.new_doc("User")
			user.email = email
			user.first_name = name.split()[0]
			user.last_name = " ".join(name.split()[1:])
			user.send_welcome_email = 0
			user.new_password = "tex1234"
			user.flags.ignore_password_policy = True
			user.flags.ignore_permissions = True
			user.insert(ignore_permissions=True)

		user = frappe.get_doc("User", email)
		held = {row.role for row in user.roles}
		for wanted in (role, "A3 Tex Staff"):
			if wanted not in held and frappe.db.exists("Role", wanted):
				user.append("roles", {"role": wanted})
		user.flags.ignore_permissions = True
		user.save(ignore_permissions=True)

		employee = frappe.db.get_value("Employee", {"user_id": email}, "name")
		if not employee:
			doc = frappe.new_doc("Employee")
			doc.first_name = name.split()[0]
			doc.last_name = " ".join(name.split()[1:])
			doc.employee_name = name
			doc.user_id = email
			doc.company = COMPANY
			doc.branch = SECOND["branch"]
			doc.status = "Active"
			doc.date_of_joining = "2025-02-01"
			doc.date_of_birth = "1996-07-20"
			doc.gender = "Female" if name.split()[0] == "Priya" else "Male"
			doc.flags.ignore_permissions = True
			doc.flags.ignore_mandatory = True
			doc.insert(ignore_permissions=True)
			employee = doc.name

		ensure_sales_person(employee, name)
		if role != "Tex Branch Manager":
			_convert(email, None)
		people.append({"user": email, "employee": employee, "name": name, "role": role})
	return people


def _second_stock(shelf: str):
	"""Its own shelf, deliberately holding different quantities from Kochi's."""
	wanted = []
	for code, _n, _g, _h, _mrp, cost, _s, _c in STYLES:
		for variant in frappe.get_all("Item", filters={"variant_of": code},
		                              pluck="name")[:6]:
			wanted.append((variant, 5, cost))
	for code, _n, _g, _h, _mrp, cost, _w, _gsm in FABRICS[:2]:
		wanted.append((code, 60, cost))

	needed = []
	for code, qty, cost in wanted:
		on_hand = flt(frappe.db.get_value(
			"Bin", {"item_code": code, "warehouse": shelf}, "actual_qty"))
		if flt(qty) - on_hand > 0:
			needed.append((code, flt(qty) - on_hand, cost))

	if not needed:
		return

	entry = frappe.new_doc("Stock Entry")
	entry.stock_entry_type = "Material Receipt"
	entry.company = COMPANY
	for code, qty, cost in needed:
		entry.append("items", {"item_code": code, "qty": qty,
		                       "t_warehouse": shelf, "basic_rate": flt(cost)})
	entry.flags.ignore_permissions = True
	entry.insert(ignore_permissions=True)
	entry.submit()


def _a_days_trade_at(counter: str, staff: list[dict], shelf: str):
	"""A smaller day than Kochi's, so the two shops are never confusable."""
	cashier = next(p for p in staff if p["role"] == "Tex Cashier")

	if frappe.db.exists("POS Opening Entry",
	                    {"user": cashier["user"], "status": "Open", "docstatus": 1}):
		print("  a till is already open at Kozhikode — leaving the day as it is")
		return

	original = frappe.session.user
	try:
		frappe.set_user(cashier["user"])
		from a3_tex.api.counter import close_session, open_session, session_totals

		session = open_session(counter, {"Cash": 1500})["session"]

		shirt = _a_variant("SHT-4410", "M", "White")
		tshirt = _a_variant("TSH-1180", "L", "Olive")

		# The shelf was stocked with a sample of each style, which may not include
		# what this particular day sells. Top up what is about to go out rather
		# than hope — a seeder that fails on negative stock teaches nothing.
		frappe.set_user("Administrator")
		_top_up(shelf, [(shirt, 6), (tshirt, 8)])
		frappe.set_user(cashier["user"])

		for lines, tenders, customer in (
			([(shirt, 1, 899)], [("Cash", 900)], "Walk-in Customer"),
			([(tshirt, 3, 499)], [("UPI", 1497)], "Lakshmi Pillai"),
		):
			_bill_at(session, counter, lines, tenders, customer, shelf)

		expected = flt(session_totals()["expected_cash"])
		close_session({"counted_cash": expected})
		print(f"  a day's trade: 2 bills, till closed level at Rs {expected:,.2f}")
	finally:
		frappe.set_user(original)


def _top_up(shelf: str, wanted: list) -> str | None:
	"""Bring a shelf up to a quantity, receiving only the shortfall."""
	needed = []
	for item_code, qty in wanted:
		on_hand = flt(frappe.db.get_value(
			"Bin", {"item_code": item_code, "warehouse": shelf}, "actual_qty"))
		if flt(qty) - on_hand > 0:
			cost = flt(frappe.db.get_value("Item", item_code, "valuation_rate")) or 250
			needed.append((item_code, flt(qty) - on_hand, cost))

	if not needed:
		return None

	entry = frappe.new_doc("Stock Entry")
	entry.stock_entry_type = "Material Receipt"
	entry.company = COMPANY
	for item_code, qty, cost in needed:
		entry.append("items", {"item_code": item_code, "qty": qty,
		                       "t_warehouse": shelf, "basic_rate": cost})
	entry.flags.ignore_permissions = True
	entry.insert(ignore_permissions=True)
	entry.submit()
	return entry.name


def _bill_at(session: str, counter: str, lines, tenders, customer: str, shelf: str) -> str:
	entry = frappe.get_doc("POS Opening Entry", session)
	profile = frappe.get_doc("POS Profile", counter)

	doc = frappe.new_doc("Sales Invoice")
	doc.customer = customer
	doc.company = entry.company
	doc.is_pos = 1
	doc.update_stock = 1
	doc.pos_profile = counter
	doc.selling_price_list = profile.selling_price_list
	for item_code, qty, rate in lines:
		doc.append("items", {"item_code": item_code, "qty": flt(qty), "rate": flt(rate),
		                     "warehouse": shelf})
	for mode, amount in tenders:
		doc.append("payments", {"mode_of_payment": mode, "amount": flt(amount)})

	doc.tex_pos_opening_entry = session
	doc.tex_counter = counter
	doc.tex_cashier = frappe.db.get_value(
		"Employee", {"user_id": entry.user, "status": "Active"}, "name")
	if doc.meta.has_field("branch"):
		doc.branch = SECOND["branch"]

	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	doc.submit()
	return doc.name
