# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""What is not moving, and how much money is standing still in it.

A cloth shop's worst habit is a rack nobody has looked at since the season
before last. This is that rack, with a price on it.
"""

import frappe
from frappe.utils import date_diff, flt, nowdate

from a3_tex.reporting import add_total_row, branch_warehouses, col, default_period

COLUMNS = [
	col("Item", "item_code", "Link", 170, "Item"),
	col("Name", "item_name", "Data", 190),
	col("Style", "tex_style_code", "Data", 100),
	col("Season", "tex_season", "Link", 110, "Tex Season"),
	col("On hand", "on_hand", "Float", 90),
	col("Money standing still", "value", "Currency", 160),
	col("Last sold", "last_sold", "Date", 110),
	col("Days idle", "idle_days", "Int", 90),
	col("Worth marking down", "mark_down", "Data", 150),
]

SQL = """
	select
		b.item_code, i.item_name, i.tex_style_code, i.tex_season,
		sum(b.actual_qty) as on_hand, sum(b.stock_value) as value,
		(select max(si.posting_date)
		 from `tabSales Invoice Item` sii
		 join `tabSales Invoice` si on si.name = sii.parent
		 where sii.item_code = b.item_code and si.docstatus = 1
		   and ifnull(si.is_return, 0) = 0) as last_sold
	from `tabBin` b
	join `tabItem` i on i.name = b.item_code
	where b.warehouse in %(warehouses)s and b.actual_qty > 0
	  and ifnull(i.disabled, 0) = 0 {item_filter}
	group by b.item_code, i.item_name, i.tex_style_code, i.tex_season
	order by value desc
"""

# A season is about ninety days; twice that with nothing sold is a rack in trouble.
SLOW_DAYS = 90
DEAD_DAYS = 180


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

	slow = []
	for row in rows:
		idle = date_diff(nowdate(), row.last_sold) if row.last_sold else None
		row["idle_days"] = idle if idle is not None else 9999
		if row["idle_days"] < SLOW_DAYS:
			continue

		row["mark_down"] = ("Never sold" if row.last_sold is None
		                    else "Yes — sitting" if row["idle_days"] >= DEAD_DAYS
		                    else "Watch it")
		slow.append(row)

	return COLUMNS, add_total_row(slow, "item_code", ["on_hand", "value"])
