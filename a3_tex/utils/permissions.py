# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Row-level shop isolation.

Frappe asks a `permission_query_conditions` hook for a SQL fragment before it
lists anything. One closure is generated per shop-scoped doctype and registered
in `hooks.py`, so a list view, a report and a link search all narrow the same
way without any of them remembering to.

Reports are Script Reports rather than Query Reports for exactly this reason: a
static query cannot narrow itself to the caller's User Permissions.
"""

import frappe

# Doctype -> the fieldname holding the shop.
BRANCH_SCOPED_DOCTYPES = {
	"Tex Branch Profile": "branch",
	"Tex Counter Closing": "branch",
	"Tex Held Bill": "branch",
	"Tex Purchase Return": "branch",
	"Tex Sales Session": "branch",
}

# Head office sees every shop.
UNRESTRICTED_ROLES = {
	"System Manager",
	"A3 Tex Admin",
	"Tex Accounts",
}


def get_permitted_branches(user: str | None = None) -> list[str]:
	"""Every shop the user may see. An empty list means unrestricted."""
	user = user or frappe.session.user
	if user == "Administrator":
		return []

	if UNRESTRICTED_ROLES & set(frappe.get_roles(user)):
		return []

	# One User Permission row exists per applicable doctype, so the same shop
	# repeats; dedupe while keeping a stable order for readable SQL conditions.
	rows = frappe.get_all(
		"User Permission",
		filters={"user": user, "allow": "Branch"},
		pluck="for_value",
		order_by="for_value asc",
	)
	branches = list(dict.fromkeys(rows))
	if branches:
		return branches

	from a3_tex.utils.branch import get_user_branch

	branch = get_user_branch(user)
	return [branch] if branch else []


def build_branch_condition(doctype: str, branch_field: str, user: str | None = None) -> str:
	"""The SQL fragment Frappe appends to a list query.

	A blank shop is always visible. A document that has not been stamped yet is
	a bug to fix, not a row to hide from the person who just created it.
	"""
	branches = get_permitted_branches(user)
	if not branches:
		return ""

	table = f"`tab{doctype}`"
	values = ", ".join(frappe.db.escape(branch) for branch in branches)
	return f"({table}.`{branch_field}` in ({values}) or ifnull({table}.`{branch_field}`, '') = '')"


def _register_conditions():
	"""Generate one module-level query function per shop-scoped doctype.

	`hooks.permission_query_conditions` names these by dotted path, so they have
	to exist as attributes of this module by the time hooks are read.
	"""
	for doctype, branch_field in BRANCH_SCOPED_DOCTYPES.items():
		name = frappe.scrub(doctype) + "_query"

		def condition(user=None, doctype=doctype, branch_field=branch_field):
			return build_branch_condition(doctype, branch_field, user)

		condition.__name__ = name
		globals()[name] = condition


_register_conditions()
