# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Shop resolution and default stamping.

One Company, many shops. A shop is an HRMS/ERPNext `Branch` plus a
`Tex Branch Profile` carrying its warehouses, counters, cost centers and GSTIN.
Branch is registered as an Accounting Dimension so shop-wise P&L works, and
every shop-scoped document is stamped here so the rest of the app never has to
resolve the shop itself.
"""

import frappe
from frappe import _


def get_user_branch(user: str | None = None) -> str | None:
	"""Resolve the Branch for a user through their Employee record.

	Falls back to the user's Branch User Permission, then to the only active
	shop when a single-shop tenant is in play.
	"""
	user = user or frappe.session.user
	if user in ("Administrator", "Guest"):
		return _single_branch()

	branch = frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "branch")
	if branch:
		return branch

	permitted = frappe.db.get_value("User Permission", {"user": user, "allow": "Branch"}, "for_value")
	if permitted:
		return permitted

	return _single_branch()


def _single_branch() -> str | None:
	branches = frappe.get_all("Tex Branch Profile", filters={"is_active": 1}, pluck="branch", limit=2)
	return branches[0] if len(branches) == 1 else None


def get_branch_profile(branch: str | None):
	"""The Tex Branch Profile document for a Branch, or None."""
	if not branch:
		return None
	name = frappe.db.get_value("Tex Branch Profile", {"branch": branch}, "name")
	if not name:
		return None
	return frappe.get_cached_doc("Tex Branch Profile", name)


def get_branch_profile_value(branch: str | None, fieldname: str):
	"""Single-field read from a Tex Branch Profile without loading the whole doc."""
	if not branch:
		return None
	return frappe.db.get_value("Tex Branch Profile", {"branch": branch}, fieldname)


def get_branch_code(branch: str | None) -> str | None:
	return get_branch_profile_value(branch, "branch_code")


def get_branch_warehouses(branch: str | None) -> list[str]:
	"""Every warehouse this shop holds stock in.

	The join key is `Warehouse.custom_branch`, so a warehouse created outside a
	branch profile still counts as long as it is tagged. The profile's own five
	are added in case one was tagged to a different shop by mistake — the
	profile is the more deliberate statement of the two.
	"""
	if not branch:
		return []

	names = set(frappe.get_all("Warehouse", filters={"custom_branch": branch}, pluck="name"))

	profile = get_branch_profile(branch)
	if profile:
		for field in (
			"default_warehouse",
			"return_warehouse",
			"damaged_warehouse",
			"alteration_warehouse",
			"transit_warehouse",
		):
			if profile.get(field):
				names.add(profile.get(field))

	return sorted(names)


def set_branch_defaults(doc, throw_if_missing: bool = False):
	"""Stamp branch, branch_code, company and cost center on a document.

	Called from `before_validate` of every shop-scoped doctype, directly or
	through TexBranchMixin. Existing values are never overwritten.
	"""
	meta = doc.meta

	if meta.has_field("branch") and not doc.get("branch"):
		doc.branch = get_user_branch()

	branch = doc.get("branch")
	if not branch:
		if throw_if_missing:
			frappe.throw(
				_("There is no shop on this document, and none could be worked out from your account. "
				  "Ask a manager to link your employee record to a shop.")
			)
		return doc

	profile = get_branch_profile(branch)
	if not profile:
		if throw_if_missing:
			frappe.throw(_("{0} has no shop profile yet. A manager has to set one up.").format(branch))
		return doc

	if meta.has_field("branch_code") and not doc.get("branch_code"):
		doc.branch_code = profile.branch_code

	if meta.has_field("company") and not doc.get("company"):
		doc.company = profile.company

	if meta.has_field("cost_center") and not doc.get("cost_center"):
		doc.cost_center = profile.cost_center

	return doc


class TexBranchMixin:
	"""Mixin for shop-scoped controllers.

	Controllers that subclass it get shop stamping for free; those that define
	their own `before_validate` should call `self.set_branch_defaults()`.
	"""

	def before_validate(self):
		self.set_branch_defaults()

	def set_branch_defaults(self):
		set_branch_defaults(self)

	@property
	def branch_profile(self):
		return get_branch_profile(self.get("branch"))
