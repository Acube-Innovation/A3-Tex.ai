# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""How long each thing has been sitting there.

Bucketed the way a shop thinks about a season: this month, last month, the one
before, and "that has been there since last year".
"""

import frappe
from frappe.utils import flt

from a3_tex.reporting import branch_warehouses, col, default_period

BUCKETS = ((30, "days_0_30"), (60, "days_31_60"), (90, "days_61_90"),
           (180, "days_91_180"))

COLUMNS = [
	col("Item", "item_code", "Link", 170, "Item"),
	col("Name", "item_name", "Data", 190),
	col("Group", "item_group", "Link", 130, "Item Group"),
	col("On hand", "on_hand", "Float", 90),
	col("Worth", "value", "Currency", 110),
	col("Last came in", "last_in", "Date", 110),
	col("Days", "age_days", "Int", 70),
	col("0–30", "days_0_30", "Float", 80),
	col("31–60", "days_31_60", "Float", 80),
	col("61–90", "days_61_90", "Float", 80),
	col("91–180", "days_91_180", "Float", 80),
	col("Over 180", "days_over_180", "Float", 90),
]

SQL = """
	select
		b.item_code, i.item_name, i.item_group,
		sum(b.actual_qty) as on_hand, sum(b.stock_value) as value,
		(select max(date(sle.posting_datetime)) from `tabStock Ledger Entry` sle
		 where sle.item_code = b.item_code and sle.warehouse in %(warehouses)s
		   and sle.actual_qty > 0 and sle.is_cancelled = 0) as last_in
	from `tabBin` b
	join `tabItem` i on i.name = b.item_code
	where b.warehouse in %(warehouses)s and b.actual_qty > 0
	  and ifnull(i.disabled, 0) = 0 {item_filter}
	group by b.item_code, i.item_name, i.item_group
	order by last_in asc
"""


def execute(filters=None):
	from frappe.utils import date_diff, nowdate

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
	for row in rows:
		age = date_diff(nowdate(), row.last_in) if row.last_in else 9999
		row["age_days"] = age
		for limit, field in BUCKETS:
			row[field] = flt(row.on_hand) if age <= limit else 0
			if age <= limit:
				break
		else:
			row["days_over_180"] = flt(row.on_hand)
	return COLUMNS, rows
