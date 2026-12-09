# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Reports — /tex/reports. A shell; the register comes from api/reports.py."""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.www.tex import page_context

	return page_context(context, "reports")
