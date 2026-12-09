# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Hooks on the buying documents.

The margin is worked out here rather than where a line is typed, because a
purchase document is very often not typed at all: `make_purchase_receipt` and
`make_purchase_invoice` map one document onto the next, and anything computed
only at entry is silently lost on the way through. A buyer looking at a receipt
they never keyed should still see what the shop stands to make on it.
"""

from frappe.utils import flt

MARGIN_DOCTYPES = ("Purchase Order", "Purchase Receipt", "Purchase Invoice")


def set_margins(doc, method=None):
	"""What the shop makes, per line, from the cost and the intended price."""
	for row in doc.get("items") or []:
		if not row.meta.has_field("tex_margin_percent"):
			continue

		selling = flt(row.get("tex_selling_rate"))
		cost = flt(row.get("rate"))
		row.tex_margin_percent = (
			round((selling - cost) / selling * 100, 2) if selling else 0
		)
