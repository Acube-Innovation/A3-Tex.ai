# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Shared guards for every whitelisted endpoint.

`frappe.whitelist()` proves only that somebody is logged in. Every endpoint in
this app opens with one of these, and `setup/audit.py` reads the source at test
time and fails the build if one does not.
"""

import frappe
from frappe import _

# The role that can do anything, so it never has to be repeated in a call.
ADMIN_ROLES = {"System Manager", "A3 Tex Admin"}


def require_permission(doctype: str, ptype: str = "read", doc=None):
	"""Frappe's own check, raised as a refusal rather than a silent False."""
	if not frappe.has_permission(doctype, ptype, doc=doc):
		frappe.throw(
			_("You are not allowed to {0} {1}.").format(_(ptype), _(doctype)),
			frappe.PermissionError,
		)


def require_role(*roles: str):
	held = set(frappe.get_roles())
	if not ({*roles, *ADMIN_ROLES} & held):
		frappe.throw(
			_("Only {0} can do that.").format(", ".join(roles)),
			frappe.PermissionError,
		)


def has_role(*roles: str) -> bool:
	"""The same question asked without throwing — for shaping a screen."""
	return bool(({*roles, *ADMIN_ROLES}) & set(frappe.get_roles()))


def require_branch_access(branch: str | None):
	"""Refuse a document belonging to a shop this user does not work at."""
	from a3_tex.utils.permissions import get_permitted_branches

	if not branch:
		return

	permitted = get_permitted_branches()
	if permitted and branch not in permitted:
		frappe.throw(
			_("That belongs to {0}, which is not your shop.").format(branch),
			frappe.PermissionError,
		)


def parse_payload(payload) -> dict:
	"""A page posts JSON; a test passes a dict."""
	if isinstance(payload, str):
		return frappe.parse_json(payload) or {}
	return payload or {}


def stamp_cost_center(doc, cost_center: str | None):
	"""Put the shop's cost center on the parent and every child row that has one.

	`apply_strict_user_permissions` rejects a blank Cost Center as firmly as a
	foreign one, so this runs after `set_missing_values` — which is where a blank
	one comes from — and before insert.
	"""
	if not cost_center:
		return doc

	if doc.meta.has_field("cost_center"):
		doc.cost_center = cost_center

	for table in doc.meta.get_table_fields():
		for row in doc.get(table.fieldname) or []:
			if row.meta.has_field("cost_center"):
				row.cost_center = cost_center
	return doc
