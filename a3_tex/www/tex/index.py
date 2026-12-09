# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The public landing page — /tex.

The only page in this app that a guest may see, and the only thing on it is the
way in.
"""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.api.staff import HOME_PAGE, portal_employee
	from a3_tex.www.tex import APP_NAME, asset_version

	context.no_cache = 1
	context.asset_v = asset_version()
	context.app_name = APP_NAME
	context.company = frappe.db.get_single_value("Global Defaults", "default_company") or APP_NAME
	context.signed_out = bool(frappe.form_dict.get("bye"))

	if frappe.session.user != "Guest" and portal_employee():
		frappe.local.flags.redirect_location = HOME_PAGE
		raise frappe.Redirect

	return context
