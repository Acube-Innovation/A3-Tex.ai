# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The till — /tex/counter.

Open a shift with a float, watch the drawer through the day, count it and close.
A shell: everything on it comes from `api/counter.py`.
"""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.www.tex import page_context

	context = page_context(context, "counter")
	context.open_now = bool(frappe.form_dict.get("open"))
	return context
