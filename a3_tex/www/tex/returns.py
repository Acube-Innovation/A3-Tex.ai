# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Taking something back — /tex/returns.

Needs an open till, because a refund comes out of today's drawer.
"""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.www.tex import counter_context

	return counter_context(context, "returns")
