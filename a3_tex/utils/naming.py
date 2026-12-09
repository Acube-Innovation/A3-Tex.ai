# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Naming series that carry the shop code.

A bill from Kochi and a bill from Kozhikode should not be told apart only by
their number. Doctypes whose `autoname` contains `{branch_code}` get it filled
in `before_naming`, so `TEX-KCH-25-00041` reads as itself on a printed slip.
"""

import frappe


def set_branch_code(doc, method=None):
	"""Fill `branch_code` before the naming series is expanded."""
	if not doc.meta.has_field("branch_code") or doc.get("branch_code"):
		return

	from a3_tex.utils.branch import get_branch_code, get_user_branch

	branch = doc.get("branch") or get_user_branch()
	doc.branch_code = get_branch_code(branch) or "HO"


def counter_code(pos_profile: str | None) -> str:
	"""The short code printed on a receipt, falling back to the profile name."""
	if not pos_profile:
		return ""
	return frappe.db.get_value("POS Profile", pos_profile, "tex_counter_code") or pos_profile
