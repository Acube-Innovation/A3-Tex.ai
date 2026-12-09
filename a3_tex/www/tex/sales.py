# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Counter billing — /tex/sales.

`counter_context` is `page_context` plus one thing: no open till, no POS. A
cashier who has not opened their drawer lands on the counter screen rather than
on a till that throws on the first click.
"""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.www.tex import counter_context

	return counter_context(context, "sales")
