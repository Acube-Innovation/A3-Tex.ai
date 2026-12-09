# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Price check — /texmobile/lookup. Scan anything; no customer needed.

A shell. Answers come from `api/floor.lookup` and `api/floor.item`.
"""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.www.texmobile import floor_context

	context = floor_context(context, "lookup")
	context.code = (frappe.form_dict.get("code") or "").strip()
	return context
