# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""What is nearly gone, and how much of it has been selling.

The suggestion is a month's sales less what is on the shelf — deliberately
simple arithmetic, because a buyer who cannot see how a number was reached will
not trust it.
"""

import frappe
from frappe.utils import flt

from a3_tex.reporting import branch_warehouses, col, default_period

COLUMNS = [
	col("Item", "item_code", "Link", 170, "Item"),
	col("Name", "item_name", "Data", 190),
	col("Style", "tex_style_code", "Data", 100),
	col("Size", "tex_size", "Data", 60),
	col("Colour", "tex_colour", "Data", 90),
	col("On hand", "on_hand", "Float", 90),
	col("Sold in 30 days", "sold_30", "Float", 130),
	col("Reorder at", "reorder_level", "Float", 100),
	col("Short by", "shortfall", "Float", 90),
	col("Suggest ordering", "suggest", "Float", 140),
]

SQL = """
	select
		b.item_code, i.item_name, i.tex_style_code, i.tex_size, i.tex_colour,
		sum(b.actual_qty) as on_hand,
		ifnull(max(reorder.warehouse_reorder_level), 0) as reorder_level,
		ifnull((
			select sum(case when si.is_return = 1 then -sii.stock_qty else sii.stock_qty end)
			from `tabSales Invoice Item` sii
			join `tabSales Invoice` si on si.name = sii.parent
			where sii.item_code = b.item_code and si.docstatus = 1
			  and si.posting_date >= date_sub(curdate(), interval 30 day)
		), 0) as sold_30
	from `tabBin` b
	join `tabItem` i on i.name = b.item_code
	left join `tabItem Reorder` reorder
		on reorder.parent = b.item_code and reorder.warehouse = b.warehouse
	where b.warehouse in %(warehouses)s and ifnull(i.disabled, 0) = 0
	  and ifnull(i.is_stock_item, 0) = 1 {item_filter}
	group by b.item_code, i.item_name, i.tex_style_code, i.tex_size, i.tex_colour
	order by on_hand asc
"""


def execute(filters=None):
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		low_stock_floor,
	)

	filters = default_period(filters)
	warehouses = branch_warehouses(filters)
	if not warehouses:
		return COLUMNS, []

	values = {"warehouses": warehouses}
	item_filter = ""
	if filters.get("item_group"):
		item_filter = "and i.item_group = %(item_group)s"
		values["item_group"] = filters.item_group

	floor = low_stock_floor()
	rows = frappe.db.sql(SQL.format(item_filter=item_filter), values, as_dict=True)

	short = []
	for row in rows:
		level = flt(row.reorder_level) or floor
		on_hand = flt(row.on_hand)
		if on_hand > level:
			continue

		row["reorder_level"] = level
		row["shortfall"] = level - on_hand
		# A month's sales, less what is already on the shelf.
		row["suggest"] = max(flt(row.sold_30) - on_hand, row["shortfall"])
		short.append(row)

	return COLUMNS, short
