# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Who is at the counter.

The shop app's gate. `_me()` refuses a guest, refuses an account not linked to
an active Employee, refuses an employee with no shop — because every question
this app answers is "at which shop?" — and then refuses anyone whose shop is not
an A3-Tex shop or whose account carries no A3-Tex role.

Those last two checks are what make `/tex` a front door rather than a corridor.
Being signed into ERPNext, or into a sibling app on the same bench, does not by
itself open this one.
"""

import frappe
from frappe import _

PORTAL_ROLE = "A3 Tex Staff"
HOME_PAGE = "/tex/dashboard"

# Anyone holding one of these belongs in the shop app.
TEX_ROLES = {
	"A3 Tex Admin",
	"Tex Accounts",
	"Tex Branch Manager",
	"Tex Cashier",
	"Tex Salesperson",
	"Tex Purchase Officer",
	"Tex Store Keeper",
	PORTAL_ROLE,
}

MANAGER_ROLES = {"Tex Branch Manager", "A3 Tex Admin", "Tex Accounts"}

EMPLOYEE_FIELDS = ["name", "employee_name", "designation", "department", "branch", "user_id"]


def _me() -> dict:
	"""The employee making the request. Throws unless they are A3-Tex shop staff."""
	if frappe.session.user == "Guest":
		frappe.throw(_("Please sign in."), frappe.PermissionError)

	employee = current_employee()
	if not employee:
		frappe.throw(
			_("This account is not linked to an employee record, so there is no way to tell "
			  "which shop it belongs to."),
			frappe.PermissionError,
		)
	if not employee.branch:
		frappe.throw(
			_("Your employee record has no shop on it. Ask a manager to set one."),
			frappe.PermissionError,
		)
	if not _is_tex_branch(employee.branch):
		frappe.throw(
			_("You work at {0}, which is not one of the A3-Tex shops.").format(employee.branch),
			frappe.PermissionError,
		)
	if not (TEX_ROLES & set(frappe.get_roles())):
		frappe.throw(
			_("Your account is not set up for the A3-Tex counter. Ask a manager to add you."),
			frappe.PermissionError,
		)
	return employee


def _is_tex_branch(branch: str | None) -> bool:
	if not branch:
		return False
	return bool(frappe.db.exists("Tex Branch Profile", {"branch": branch, "is_active": 1}))


def current_employee():
	"""The Employee row for the signed-in user, cached for the request."""
	if frappe.session.user in ("Guest", "Administrator"):
		if frappe.session.user == "Administrator":
			# An administrator poking at the app gets the head office, so the
			# pages render instead of erroring during setup.
			branch = frappe.db.get_value("Tex Branch Profile", {"is_head_office": 1}, "branch") \
				or frappe.db.get_value("Tex Branch Profile", {"is_active": 1}, "branch")
			return frappe._dict({
				"name": "Administrator", "employee_name": "Administrator",
				"designation": "System", "department": None,
				"branch": branch, "user_id": "Administrator",
			}) if branch else None
		return None

	if not hasattr(frappe.local, "a3_tex_employee"):
		frappe.local.a3_tex_employee = frappe.db.get_value(
			"Employee",
			{"user_id": frappe.session.user, "status": "Active"},
			EMPLOYEE_FIELDS,
			as_dict=True,
		)
	return frappe.local.a3_tex_employee


def portal_employee():
	"""The Employee behind a *genuine* shop login — and only that.

	Unlike `current_employee`, this never hands back the Administrator's
	synthetic head-office stand-in, and it insists on both an A3-Tex shop and an
	A3-Tex role. The page guard uses it so that being signed into ERPNext (the
	desk, or as Administrator) does not by itself open the shop app.
	`current_employee` keeps its Administrator fallback for API and setup use.
	"""
	user = frappe.session.user
	if user in ("Guest", "Administrator"):
		return None

	employee = frappe.db.get_value(
		"Employee",
		{"user_id": user, "status": "Active"},
		EMPLOYEE_FIELDS,
		as_dict=True,
	)
	if not employee or not employee.branch:
		return None
	if not _is_tex_branch(employee.branch):
		return None
	if not (TEX_ROLES & set(frappe.get_roles(user))):
		return None
	return employee


@frappe.whitelist()
def session_context() -> dict:
	"""Who is signed in, and what the shop app should show them."""
	employee = _me()
	roles = [role for role in frappe.get_roles() if role not in ("All", "Guest", PORTAL_ROLE)]
	held = set(roles)

	return {
		"user": frappe.session.user,
		"employee": employee.name,
		"employee_name": employee.employee_name,
		"designation": employee.designation,
		"branch": employee.branch,
		"roles": roles,
		"is_manager": bool(MANAGER_ROLES & held),
		"can_open_counter": bool({"Tex Cashier", *MANAGER_ROLES} & held),
		"can_sell": bool({"Tex Cashier", "Tex Salesperson", *MANAGER_ROLES} & held),
		"can_refund": bool({"Tex Cashier", *MANAGER_ROLES} & held),
		"can_force_close": bool({"Tex Branch Manager", "Tex Accounts", "A3 Tex Admin"} & held),
		"can_buy": bool({"Tex Purchase Officer", *MANAGER_ROLES} & held),
		"can_move_stock": bool({"Tex Store Keeper", "Tex Purchase Officer", *MANAGER_ROLES} & held),
	}
