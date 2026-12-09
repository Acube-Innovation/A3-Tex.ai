# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""What came back, and why.

By reason, item and size — the "which sizes keep coming back" question, which is
a buying question wearing a returns costume.
"""

from a3_tex.reporting import add_total_row, col, run_query

COLUMNS = [
	col("Refund", "name", "Link", 140, "Sales Invoice"),
	col("Date", "posting_date", "Date", 100),
	col("Against", "return_against", "Link", 140, "Sales Invoice"),
	col("Shop", "branch", "Link", 110, "Branch"),
	col("Customer", "customer_name", "Data", 160),
	col("Item", "item_name", "Data", 190),
	col("Size", "tex_size", "Data", 60),
	col("Colour", "tex_colour", "Data", 90),
	col("Qty", "qty", "Float", 70),
	col("Value", "amount", "Currency", 110),
	col("Reason", "tex_return_reason", "Data", 150),
	col("Given back as", "tex_refund_mode", "Data", 120),
]

SQL = """
	select
		si.name, si.posting_date, si.return_against, si.branch, si.customer_name,
		sii.item_name, sii.tex_size, sii.tex_colour,
		abs(sii.qty) as qty, abs(sii.amount) as amount,
		si.tex_return_reason, si.tex_refund_mode
	from `tabSales Invoice` si
	join `tabSales Invoice Item` sii on sii.parent = si.name
	where si.docstatus = 1 and si.is_return = 1 {conditions}
	order by si.posting_date desc, si.creation desc
"""


def execute(filters=None):
	return run_query(
		COLUMNS, SQL, filters, alias="si", date_field="si.posting_date",
		post=lambda data, _f: add_total_row(data, "name", ["qty", "amount"]),
	)
