# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""One customer on the floor — /texmobile/session?name=TEX-SS-….

A shell. The session is loaded by `api/floor.get`, which refuses another
shop's by name; the page only carries the name through.
"""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.www.texmobile import HOME, floor_context, go

	context = floor_context(context, "session")
	context.session_name = (frappe.form_dict.get("name") or "").strip()
	if not context.session_name:
		go(HOME)
	return context
