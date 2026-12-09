# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Style down, size across — the report a garment buyer reorders from.

Built as a pivot rather than a list because "we are selling out of larges" is a
shape, not a number, and nobody reads it off a column of rows.
"""

import frappe
from frappe.utils import flt

from a3_tex.reporting import build_conditions, col, default_period

SQL = """
	select
		coalesce(i.variant_of, sii.item_code) as style,
		coalesce(parent.item_name, sii.item_name) as style_name,
		ifnull(i.tex_size, '—') as size,
		sum(case when si.is_return = 1 then -sii.qty else sii.qty end) as qty
	from `tabSales Invoice Item` sii
	join `tabSales Invoice` si on si.name = sii.parent
	join `tabItem` i on i.name = sii.item_code
	left join `tabItem` parent on parent.name = i.variant_of
	where si.docstatus = 1 {conditions}
	group by style, style_name, size
	having qty != 0
"""


def execute(filters=None):
	filters = default_period(filters)
	conditions, values = build_conditions(
		filters, alias="si", date_field="si.posting_date")
	rows = frappe.db.sql(SQL.format(conditions=conditions), values, as_dict=True)

	sizes = _sizes_in(rows)
	columns = [
		col("Style", "style", "Link", 140, "Item"),
		col("Name", "style_name", "Data", 200),
	] + [col(size, _key(size), "Float", 70) for size in sizes] + [
		col("Total", "total", "Float", 90),
	]

	pivot: dict[str, dict] = {}
	for row in rows:
		bucket = pivot.setdefault(row.style, {
			"style": row.style, "style_name": row.style_name, "total": 0.0})
		bucket[_key(row.size)] = flt(bucket.get(_key(row.size))) + flt(row.qty)
		bucket["total"] += flt(row.qty)

	data = sorted(pivot.values(), key=lambda bucket: -bucket["total"])
	return columns, data


def _sizes_in(rows) -> list[str]:
	"""The sizes that actually sold, in the order the charts declare them."""
	found = {row.size for row in rows}
	ordered = frappe.get_all(
		"Item Attribute Value",
		filters={"parent": "Tex Size", "parenttype": "Item Attribute"},
		pluck="attribute_value", order_by="idx asc")

	known = [size for size in ordered if size in found]
	return known + sorted(found - set(known))


def _key(size: str) -> str:
	return "size_" + frappe.scrub(str(size))
