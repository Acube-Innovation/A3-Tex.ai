# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The shop portal: who may sign in, and where they land.

Shop staff are Website Users, not desk users. The app at /tex is their only
door — which is what `desk_access = 0` on their roles enforces, and what this
module keeps true on every migrate.
"""

import frappe

PORTAL_ROLE = "A3 Tex Staff"
HOME_PAGE = "/tex/dashboard"

# The roles that work behind the counter rather than in the desk.
COUNTER_ROLES = (
	"Tex Branch Manager",
	"Tex Cashier",
	"Tex Salesperson",
	"Tex Purchase Officer",
	"Tex Store Keeper",
)

# The roles that belong in the desk. Converting one of these accounts to a
# Website User would take away the very roles it needs.
DESK_ROLES = ("A3 Tex Admin", "Tex Accounts", "System Manager")


def current_employee():
	"""The Employee row for the signed-in user. The portal's whole gate."""
	from a3_tex.api.staff import current_employee as _current

	return _current()


def ensure_role() -> str:
	"""The role that says 'this account belongs to the shop app'."""
	if not frappe.db.exists("Role", PORTAL_ROLE):
		role = frappe.new_doc("Role")
		role.role_name = PORTAL_ROLE
		role.desk_access = 0
		role.is_custom = 1
		role.flags.ignore_permissions = True
		role.insert(ignore_permissions=True)

	# `Role.home_page` is what sends a website user somewhere after login.
	frappe.db.set_value("Role", PORTAL_ROLE, {"desk_access": 0, "home_page": HOME_PAGE},
	                    update_modified=False)
	return PORTAL_ROLE


def close_desk_for_counter_roles(verbose: bool = False) -> list[str]:
	"""Take desk access off the counter roles.

	While any of these keeps `desk_access`, Frappe promotes its holders back to
	System User and /app opens for them again.
	"""
	changed = []
	for role in COUNTER_ROLES:
		if not frappe.db.exists("Role", role):
			continue
		if frappe.db.get_value("Role", role, "desk_access"):
			frappe.db.set_value("Role", role, "desk_access", 0, update_modified=False)
			changed.append(role)

	if verbose and changed:
		print(f"desk access removed from: {', '.join(changed)}")
	return changed


@frappe.whitelist()
def provision(branch: str | None = None, password: str | None = None,
              verbose: bool = True) -> list[dict]:
	"""Turn shop employees into portal accounts. Idempotent.

	`password` is for demo and UAT sites only — on a live tenant leave it out and
	let each person set their own through the reset-password mail.
	"""
	from a3_tex.api import require_role

	require_role("A3 Tex Admin", "Tex Branch Manager")

	ensure_role()
	close_desk_for_counter_roles()

	filters = {"status": "Active", "user_id": ["!=", ""]}
	if branch:
		filters["branch"] = branch

	done = []
	for row in frappe.get_all(
		"Employee", filters=filters,
		fields=["name", "employee_name", "user_id", "branch", "designation"],
	):
		if not frappe.db.exists("User", row.user_id):
			continue
		if not _is_counter_staff(row.user_id):
			continue
		_convert(row.user_id, password)
		ensure_sales_person(row.name, row.employee_name)
		done.append({"employee": row.name, "user": row.user_id, "branch": row.branch})
		if verbose:
			print(f"  {row.employee_name} -> {row.user_id} ({row.branch})")

	frappe.db.commit()
	return done


def ensure_sales_person(employee: str, employee_name: str) -> str:
	"""Everybody who can ring up a sale is a Sales Person to ERPNext.

	A counter sale with nobody credited is a sale nobody can be paid for: the
	Sales Person record is what puts the person into ERPNext's sales-person and
	incentive reports, and what the counter names on the invoice.
	"""
	found = frappe.db.get_value("Sales Person", {"employee": employee}, "name")
	if found:
		return found

	doc = frappe.new_doc("Sales Person")
	doc.sales_person_name = employee_name
	doc.employee = employee
	doc.enabled = 1
	doc.is_group = 0
	parent = frappe.db.get_value("Sales Person", {"is_group": 1, "parent_sales_person": ""}, "name")
	if parent:
		doc.parent_sales_person = parent
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name


def _is_counter_staff(user: str) -> bool:
	"""Somebody who works at the counter rather than in the desk."""
	roles = set(frappe.get_roles(user))
	if set(DESK_ROLES) & roles:
		return False
	return bool(set(COUNTER_ROLES) & roles)


def _convert(user: str, password: str | None):
	"""Make one account a shop portal account."""
	doc = frappe.get_doc("User", user)
	if not any(role.role == PORTAL_ROLE for role in doc.roles):
		doc.append("roles", {"role": PORTAL_ROLE})

	_drop_desk_roles(doc)

	doc.user_type = "Website User"
	if password:
		doc.new_password = password
		doc.flags.ignore_password_policy = True
	doc.flags.ignore_permissions = True
	doc.save(ignore_permissions=True)


def _drop_desk_roles(doc):
	"""Take off any role that would drag this account back into the desk.

	ERPNext adds the `Employee` role to anyone with an Employee record, and that
	role carries desk access — which makes Frappe promote a Website User back to
	a System User on the next save, and /app opens for a counter that should only
	ever see /tex. Shop staff keep the roles they work in and nothing else.
	"""
	keep = []
	for row in doc.roles:
		if row.role == PORTAL_ROLE or row.role in COUNTER_ROLES:
			keep.append(row)
			continue
		if not frappe.db.get_value("Role", row.role, "desk_access"):
			keep.append(row)

	if len(keep) != len(doc.roles):
		doc.set("roles", [{"role": row.role} for row in keep])
