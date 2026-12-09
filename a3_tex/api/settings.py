# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The shop's own rules, and its tills.

Everything here is a manager's job, so every write opens with a role check. The
reads are open to any staff member because the screens use them — a cashier
needs to know the return window before they can explain it to somebody.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from a3_tex.api import has_role, parse_payload, require_permission, require_role
from a3_tex.api.staff import _me

# What a manager may change from the shop app. Anything not on this list is a
# decision for the desk — deliberately, because the rest of A3 Tex Settings
# points at accounts and price lists.
EDITABLE = {
	"require_open_session": "check",
	"one_session_per_counter": "check",
	"require_denominations": "check",
	"auto_close_after_hours": "int",
	"max_unapproved_variance": "money",
	"post_variance_journal": "check",
	"max_discount_percent": "money",
	"cart_line_limit": "int",
	"show_item_images": "check",
	"apparel_slab_threshold": "money",
	"warn_on_slab_boundary": "check",
	"return_window_days": "int",
	"exchange_window_days": "int",
	"require_return_reason": "check",
	"allow_cash_refund": "check",
	"cash_refund_limit": "money",
	"purchase_flow": "select",
	"capture_mrp_at_purchase": "check",
	"default_markup_percent": "money",
	"low_stock_floor": "int",
}

GROUPS = [
	("The till", ["require_open_session", "one_session_per_counter",
	              "require_denominations", "auto_close_after_hours",
	              "max_unapproved_variance", "post_variance_journal"]),
	("Selling", ["max_discount_percent", "cart_line_limit", "show_item_images",
	             "apparel_slab_threshold", "warn_on_slab_boundary"]),
	("Returns", ["return_window_days", "exchange_window_days",
	             "require_return_reason", "allow_cash_refund", "cash_refund_limit"]),
	("Buying", ["purchase_flow", "capture_mrp_at_purchase",
	            "default_markup_percent", "low_stock_floor"]),
]


@frappe.whitelist()
def get_settings() -> dict:
	"""The rules, the shop's own details, and its tills."""
	employee = _me()
	settings = frappe.get_single("A3 Tex Settings")
	meta = frappe.get_meta("A3 Tex Settings")

	fields = {}
	for fieldname, kind in EDITABLE.items():
		field = meta.get_field(fieldname)
		fields[fieldname] = {
			"value": settings.get(fieldname),
			"label": field.label if field else fieldname,
			"kind": kind,
			"help": (field.description if field else None),
			"options": [o for o in (field.options or "").split("\n") if o]
			           if (field and field.fieldtype == "Select") else None,
		}

	return {
		"branch": employee.branch,
		"can_edit": has_role("Tex Branch Manager"),
		"groups": [{"label": label, "fields": names} for label, names in GROUPS],
		"fields": fields,
		"shop": _shop(employee.branch),
		"shelves": _shelves(employee.branch),
		"counters": counters(),
	}


def _shelves(branch: str) -> list[str]:
	"""Which shelves a new till could sell from — this shop's, and only its."""
	from a3_tex.utils.branch import get_branch_warehouses

	return get_branch_warehouses(branch)


@frappe.whitelist()
def save_settings(payload) -> dict:
	"""Change the shop's rules. A manager's job, and only these fields."""
	_me()
	require_role("Tex Branch Manager")
	require_permission("A3 Tex Settings", "write")

	data = parse_payload(payload)
	settings = frappe.get_single("A3 Tex Settings")

	changed = []
	for fieldname, kind in EDITABLE.items():
		if fieldname not in data:
			continue

		value = data[fieldname]
		if kind == "check":
			value = 1 if cint(value) else 0
		elif kind == "int":
			value = cint(value)
		elif kind == "money":
			value = flt(value)

		if settings.get(fieldname) != value:
			settings.set(fieldname, value)
			changed.append(fieldname)

	if changed:
		settings.flags.ignore_permissions = True
		settings.save(ignore_permissions=True)

	return {"changed": changed}


@frappe.whitelist()
def counters() -> list[dict]:
	"""This shop's tills, and who is allowed to stand at each."""
	employee = _me()

	rows = frappe.get_all(
		"POS Profile",
		filters={"tex_is_tex_counter": 1, "custom_branch": employee.branch},
		fields=["name", "tex_counter_code as code", "warehouse", "disabled",
		        "selling_price_list", "tex_require_session as requires_session",
		        "tex_cash_account as cash_account",
		        "tex_variance_account as variance_account",
		        "tex_max_cash_in_drawer as drawer_ceiling"],
		order_by="tex_counter_code asc")

	for row in rows:
		row["users"] = frappe.get_all(
			"POS Profile User",
			filters={"parent": row.name, "parenttype": "POS Profile"}, pluck="user")
		row["modes"] = frappe.get_all(
			"POS Payment Method",
			filters={"parent": row.name, "parenttype": "POS Profile"},
			pluck="mode_of_payment")
		row["open_now"] = bool(frappe.db.exists(
			"POS Opening Entry",
			{"pos_profile": row.name, "status": "Open", "docstatus": 1}))
	return rows


@frappe.whitelist()
def create_counter(payload) -> dict:
	"""Put another till on the shop floor.

	This used to be a back-office job, on the grounds that a till needs a
	warehouse, a price list and payment accounts, and none of those are a
	manager's vocabulary. True — but none of them are a *decision* either. Every
	one is already settled for the shop, on its own profile and on the tills it
	is already running. So the manager gives the till a code and says who may
	stand at it, and everything else is taken from the shop it belongs to.

	What is still refused is anything the manager cannot see the consequence of:
	another shop's counter, a code already in use, or a set of payment methods
	that bank nowhere — that last one caught here rather than at nine o'clock on
	a Monday when somebody tries to open the drawer.
	"""
	employee = _me()
	require_role("Tex Branch Manager")
	require_permission("POS Profile", "create")

	data = parse_payload(payload)
	shop = _shop(employee.branch)
	if not (shop.get("company") and shop.get("selling_shelf")):
		frappe.throw(
			_("This shop has no profile yet, so a new till would have no shelf to sell "
			  "from and no company to bill under. Ask the back office to set the shop up "
			  "first."),
			title=_("The shop is not set up"),
		)

	code = (data.get("code") or "").strip().upper()
	if not code:
		frappe.throw(_("Give the till a code — C3, or whatever the shop calls it."))
	if len(code) > 6:
		frappe.throw(_("A till code is something staff say out loud. Keep it to six "
		               "characters."))

	clash = frappe.db.get_value(
		"POS Profile",
		{"custom_branch": employee.branch, "tex_counter_code": code,
		 "tex_is_tex_counter": 1},
		"name")
	if clash:
		frappe.throw(_("{0} is already {1} in this shop. Pick another code.")
		             .format(code, clash))

	warehouse = data.get("warehouse") or shop["selling_shelf"]
	_check_shelf(warehouse, employee.branch)

	modes = _modes_for_a_new_till(employee.branch, shop["company"])

	doc = frappe.new_doc("POS Profile")
	doc.name = _counter_name(shop, code)
	doc.company = shop["company"]
	doc.warehouse = warehouse
	doc.currency = frappe.get_cached_value("Company", shop["company"], "default_currency")
	doc.custom_branch = employee.branch
	doc.tex_is_tex_counter = 1
	doc.tex_counter_code = code
	doc.tex_require_session = 1
	doc.tex_max_cash_in_drawer = flt(data.get("drawer_ceiling")) or 0
	if shop.get("price_list"):
		doc.selling_price_list = shop["price_list"]

	for mode in modes:
		doc.append("payments", {
			"mode_of_payment": mode["mode"],
			"default": 1 if mode["is_default"] else 0,
			"allow_in_returns": 1,
		})

	for user in data.get("users") or []:
		doc.append("applicable_for_users", {"user": user})

	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)

	return {"counter": doc.name, "code": code, "warehouse": warehouse,
	        "modes": [mode["mode"] for mode in modes]}


def _counter_name(shop: dict, code: str) -> str:
	"""TEX-KCH-C3 — the shop's code, then the till's, the way the others read."""
	parts = ["TEX", (shop.get("code") or "").strip().upper(), code]
	name = "-".join(part for part in parts if part)

	if not frappe.db.exists("POS Profile", name):
		return name
	# A disabled till of the same name from before: number past it rather than
	# quietly write over somebody's history.
	for suffix in range(2, 50):
		candidate = f"{name}-{suffix}"
		if not frappe.db.exists("POS Profile", candidate):
			return candidate
	frappe.throw(_("There are too many tills called {0} already.").format(name))


def _check_shelf(warehouse: str, branch: str):
	from a3_tex.utils.branch import get_branch_warehouses

	if warehouse not in get_branch_warehouses(branch):
		frappe.throw(_("{0} is not one of this shop's shelves.").format(warehouse),
		             frappe.PermissionError)


def _modes_for_a_new_till(branch: str, company: str) -> list[dict]:
	"""However the shop's other tills take money, this one takes it too.

	A till that accepts a different set of tenders from the one beside it is a
	day-close that will not reconcile, so the sibling counter is the answer
	rather than a fresh list somebody has to remember to fill in.
	"""
	sibling = frappe.db.get_value(
		"POS Profile",
		{"custom_branch": branch, "tex_is_tex_counter": 1, "disabled": 0},
		"name", order_by="creation asc")

	rows = []
	if sibling:
		rows = [
			{"mode": row.mode_of_payment, "is_default": bool(row.default)}
			for row in frappe.get_all(
				"POS Payment Method",
				filters={"parent": sibling, "parenttype": "POS Profile"},
				fields=["mode_of_payment", "`default`"], order_by="idx asc")
		]

	if not rows:
		rows = [{"mode": name, "is_default": name == "Cash"} for name in frappe.get_all(
			"Mode of Payment", filters={"enabled": 1}, pluck="name")]

	banked = {
		row.parent for row in frappe.get_all(
			"Mode of Payment Account",
			filters={"company": company,
			         "parent": ["in", [row["mode"] for row in rows]]},
			fields=["parent", "default_account"])
		if row.get("default_account")
	}
	homeless = [row["mode"] for row in rows if row["mode"] not in banked]
	if homeless:
		frappe.throw(
			_("{0} has no account set up for {1}, so money taken that way could not be "
			  "banked. Ask your accountant to set it up, then add this till.").format(
				", ".join(homeless), company),
			title=_("A payment method is not set up"),
		)

	if rows and not any(row["is_default"] for row in rows):
		rows[0]["is_default"] = True
	return rows


@frappe.whitelist()
def save_counter(payload) -> dict:
	"""Rename a till, switch it off, or change who may use it.

	Not create one: a new till needs a warehouse, accounts and a price list, and
	those belong in the desk where somebody can see what they are choosing.
	"""
	employee = _me()
	require_role("Tex Branch Manager")
	require_permission("POS Profile", "write")

	data = parse_payload(payload)
	name = data.get("counter")
	profile = frappe.db.get_value(
		"POS Profile", name, ["name", "custom_branch"], as_dict=True)
	if not profile:
		frappe.throw(_("There is no counter called {0}.").format(name))
	if profile.custom_branch != employee.branch:
		frappe.throw(_("{0} belongs to another shop.").format(name),
		             frappe.PermissionError)

	if frappe.db.exists("POS Opening Entry",
	                    {"pos_profile": name, "status": "Open", "docstatus": 1}):
		frappe.throw(
			_("{0} has a till open on it. Close it before changing the counter.")
			.format(name))

	doc = frappe.get_doc("POS Profile", name)
	if "code" in data:
		doc.tex_counter_code = (data.get("code") or "").strip().upper()
	if "disabled" in data:
		doc.disabled = 1 if cint(data["disabled"]) else 0
	if "requires_session" in data:
		doc.tex_require_session = 1 if cint(data["requires_session"]) else 0
	if "drawer_ceiling" in data:
		doc.tex_max_cash_in_drawer = flt(data["drawer_ceiling"])

	if "users" in data:
		doc.set("applicable_for_users", [])
		for user in data["users"] or []:
			doc.append("applicable_for_users", {"user": user})

	doc.flags.ignore_permissions = True
	doc.save(ignore_permissions=True)
	return {"counter": doc.name}


@frappe.whitelist()
def staff() -> list[dict]:
	"""Who works here, for the counter's user list."""
	employee = _me()
	require_permission("Employee", "read")

	return frappe.get_all(
		"Employee",
		filters={"branch": employee.branch, "status": "Active", "user_id": ["!=", ""]},
		fields=["name", "employee_name", "user_id", "designation"],
		order_by="employee_name")


def _shop(branch: str) -> dict:
	from a3_tex.utils.branch import get_branch_profile

	profile = get_branch_profile(branch)
	if not profile:
		return {}

	return {
		"branch": profile.branch,
		"code": profile.branch_code,
		"company": profile.company,
		"address": profile.address,
		"gstin": profile.gstin,
		"phone": profile.contact_no,
		"selling_shelf": profile.default_warehouse,
		"damaged_shelf": profile.damaged_warehouse,
		"price_list": profile.default_price_list,
		"opens": str(profile.working_hours_from or ""),
		"closes": str(profile.working_hours_to or ""),
	}
