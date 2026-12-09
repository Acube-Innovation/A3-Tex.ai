# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The shop's front page — /tex/dashboard.

A shell. Everything on it arrives from `api/dashboard.py` once the page is up.
"""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.www.tex import page_context

	return page_context(context, "dashboard")
