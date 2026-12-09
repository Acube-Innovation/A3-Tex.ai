# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Sign out — /tex/logout.

`?to=` lets a manager land on the desk sign-in instead of the shop's, which
Frappe's own /login will not do for an account that is still signed in.
"""

import frappe

no_cache = 1

DEFAULT_DESTINATION = "/tex?bye=1"


def get_context(context):
	target = safe_destination(frappe.form_dict.get("to"))

	if frappe.session.user != "Guest":
		frappe.local.login_manager.logout()
		frappe.db.commit()

	frappe.local.flags.redirect_location = target
	raise frappe.Redirect


def safe_destination(target: str | None) -> str:
	"""Only a path on this site. Never somewhere else on the internet."""
	if not target:
		return DEFAULT_DESTINATION
	target = target.strip()
	if not target.startswith("/") or target.startswith("//") or "\\" in target:
		return DEFAULT_DESTINATION
	return target
