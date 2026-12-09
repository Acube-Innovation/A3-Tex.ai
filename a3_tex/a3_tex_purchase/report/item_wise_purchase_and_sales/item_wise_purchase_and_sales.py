# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""What was bought against what was sold, per style — and what is left.

The buyer's own report: it answers "is this selling faster than I am buying it"
without anybody exporting two spreadsheets and lining them up.
"""

import frappe
from frappe.utils import flt

from a3_tex.reporting import (
	branch_warehouses, build_conditions, col, default_period, percent,
)

COLUMNS = [
	col("Style", "style", "Link", 140, "Item"),
	col("Name", "style_name", "Data", 200),
	col("Bought", "bought_qty", "Float", 90),
	col("Cost", "bought_value", "Currency", 120),
	col("Sold", "sold_qty", "Float", 90),
	col("Takings", "sold_value", "Currency", 120),
	col("Margin", "margin_percent", "Percent", 90),
	col("Left", "on_hand", "Float", 90),
]

BOUGHT = """
	select
		coalesce(i.variant_of, pii.item_code) as style,
		sum(case when pi.is_return = 1 then -pii.stock_qty else pii.stock_qty end) as qty,
		sum(case when pi.is_return = 1 then -pii.amount else pii.amount end) as value
	from `tabPurchase Invoice Item` pii
	join `tabPurchase Invoice` pi on pi.name = pii.parent
	join `tabItem` i on i.name = pii.item_code
	where pi.docstatus = 1 {conditions}
	group by style
"""

SOLD = """
	select
		coalesce(i.variant_of, sii.item_code) as style,
		coalesce(parent.item_name, sii.item_name) as style_name,
		sum(case when si.is_return = 1 then -sii.stock_qty else sii.stock_qty end) as qty,
		sum(case when si.is_return = 1 then -sii.net_amount else sii.net_amount end) as value
	from `tabSales Invoice Item` sii
	join `tabSales Invoice` si on si.name = sii.parent
	join `tabItem` i on i.name = sii.item_code
	left join `tabItem` parent on parent.name = i.variant_of
	where si.docstatus = 1 {conditions}
	group by style, style_name
"""

ON_HAND = """
	select coalesce(i.variant_of, b.item_code) as style, sum(b.actual_qty) as qty
	from `tabBin` b join `tabItem` i on i.name = b.item_code
	where b.warehouse in %(warehouses)s
	group by style
"""


def execute(filters=None):
	filters = default_period(filters)

	buy_conditions, buy_values = build_conditions(
		filters, alias="pi", date_field="pi.posting_date")
	sell_conditions, sell_values = build_conditions(
		filters, alias="si", date_field="si.posting_date")

	rows: dict[str, dict] = {}

	for row in frappe.db.sql(SOLD.format(conditions=sell_conditions),
	                         sell_values, as_dict=True):
		rows[row.style] = {
			"style": row.style, "style_name": row.style_name,
			"sold_qty": flt(row.qty), "sold_value": flt(row.value),
			"bought_qty": 0.0, "bought_value": 0.0, "on_hand": 0.0,
		}

	for row in frappe.db.sql(BOUGHT.format(conditions=buy_conditions),
	                         buy_values, as_dict=True):
		bucket = rows.setdefault(row.style, {
			"style": row.style,
			"style_name": frappe.db.get_value("Item", row.style, "item_name"),
			"sold_qty": 0.0, "sold_value": 0.0, "on_hand": 0.0,
		})
		bucket["bought_qty"] = flt(row.qty)
		bucket["bought_value"] = flt(row.value)

	warehouses = branch_warehouses(filters)
	if warehouses:
		for row in frappe.db.sql(ON_HAND, {"warehouses": warehouses}, as_dict=True):
			if row.style in rows:
				rows[row.style]["on_hand"] = flt(row.qty)

	data = list(rows.values())
	for row in data:
		row["margin_percent"] = percent(
			flt(row["sold_value"]) - _cost_of_sales(row), row["sold_value"])

	return COLUMNS, sorted(data, key=lambda row: -row["sold_value"])


def _cost_of_sales(row: dict) -> float:
	"""What the sold pieces cost, at the average paid in this window."""
	bought_qty = flt(row["bought_qty"])
	if not bought_qty:
		return 0.0
	return flt(row["bought_value"]) / bought_qty * flt(row["sold_qty"])
