# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The floor — /texmobile/home. Today's customers, and a new one.

A shell. Everything on it arrives from `api/floor.py` once the page is up.
"""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.www.texmobile import floor_context

	return floor_context(context, "home")
