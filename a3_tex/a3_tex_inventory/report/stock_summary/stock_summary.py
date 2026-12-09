# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""What is on every shelf, and what it is worth."""

import frappe

from a3_tex.reporting import add_total_row, branch_warehouses, col, default_period

COLUMNS = [
	col("Item", "item_code", "Link", 170, "Item"),
	col("Name", "item_name", "Data", 200),
	col("Style", "tex_style_code", "Data", 100),
	col("Size", "tex_size", "Data", 60),
	col("Colour", "tex_colour", "Data", 90),
	col("Group", "item_group", "Link", 140, "Item Group"),
	col("Shelf", "warehouse", "Link", 150, "Warehouse"),
	col("On hand", "actual_qty", "Float", 90),
	col("Reserved", "reserved_qty", "Float", 90),
	col("Unit", "stock_uom", "Data", 70),
	col("Worth", "stock_value", "Currency", 120),
]

SQL = """
	select
		b.item_code, i.item_name, i.tex_style_code, i.tex_size, i.tex_colour,
		i.item_group, b.warehouse, b.actual_qty, b.reserved_qty,
		i.stock_uom, b.stock_value
	from `tabBin` b
	join `tabItem` i on i.name = b.item_code
	where b.warehouse in %(warehouses)s and b.actual_qty != 0
	  and ifnull(i.disabled, 0) = 0 {item_filter}
	order by b.stock_value desc
"""


def execute(filters=None):
	filters = default_period(filters)
	warehouses = branch_warehouses(filters)
	if not warehouses:
		return COLUMNS, []

	values = {"warehouses": warehouses}
	item_filter = ""
	if filters.get("item_group"):
		item_filter = "and i.item_group = %(item_group)s"
		values["item_group"] = filters.item_group

	rows = frappe.db.sql(SQL.format(item_filter=item_filter), values, as_dict=True)
	return COLUMNS, add_total_row(rows, "item_code",
	                              ["actual_qty", "reserved_qty", "stock_value"])
