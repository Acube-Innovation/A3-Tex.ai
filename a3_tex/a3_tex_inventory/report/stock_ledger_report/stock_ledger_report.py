# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Every movement across the shop, for a desk that wants it as a table.

The counter's own version is `/tex/ledger`, which is one item with a running
balance. This is the flat one, for exporting.
"""

import frappe
from frappe.utils import flt

from a3_tex.reporting import branch_warehouses, col, default_period

COLUMNS = [
	col("When", "posting_datetime", "Datetime", 150),
	col("Item", "item_code", "Link", 170, "Item"),
	col("Name", "item_name", "Data", 190),
	col("Size", "tex_size", "Data", 60),
	col("Colour", "tex_colour", "Data", 90),
	col("Shelf", "warehouse", "Link", 150, "Warehouse"),
	col("Lot", "batch_no", "Data", 110),
	col("In", "qty_in", "Float", 70),
	col("Out", "qty_out", "Float", 70),
	col("Balance", "qty_after_transaction", "Float", 90),
	col("Rate", "valuation_rate", "Currency", 100),
	col("Value change", "stock_value_difference", "Currency", 120),
	col("Kind", "voucher_type", "Data", 130),
	col("Document", "voucher_no", "Dynamic Link", 150, "voucher_type"),
]

SQL = """
	select
		sle.posting_datetime, sle.item_code, i.item_name, i.tex_size, i.tex_colour,
		sle.warehouse, sle.batch_no, sle.actual_qty, sle.qty_after_transaction,
		sle.valuation_rate, sle.stock_value_difference,
		sle.voucher_type, sle.voucher_no
	from `tabStock Ledger Entry` sle
	join `tabItem` i on i.name = sle.item_code
	where sle.is_cancelled = 0 and sle.warehouse in %(warehouses)s
	  and date(sle.posting_datetime) between %(from_date)s and %(to_date)s
	  {item_filter}
	order by sle.posting_datetime desc
	limit 5000
"""


def execute(filters=None):
	filters = default_period(filters)
	warehouses = branch_warehouses(filters)
	if not warehouses:
		return COLUMNS, []

	values = {"warehouses": warehouses,
	          "from_date": filters.from_date, "to_date": filters.to_date}

	item_filter = ""
	if filters.get("item_group"):
		item_filter = "and i.item_group = %(item_group)s"
		values["item_group"] = filters.item_group

	rows = frappe.db.sql(SQL.format(item_filter=item_filter), values, as_dict=True)
	for row in rows:
		qty = flt(row.actual_qty)
		row["qty_in"] = qty if qty > 0 else None
		row["qty_out"] = -qty if qty < 0 else None
	return COLUMNS, rows
