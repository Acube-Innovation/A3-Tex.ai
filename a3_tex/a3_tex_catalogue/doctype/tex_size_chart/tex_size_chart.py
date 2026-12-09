# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Tex Size Chart — the order a shop reads its sizes in.

`Item Attribute Value` has an `idx`, and that is the only thing standing between
a size run shown S · M · L · XL · XXL and one shown L · M · S · XL · XXL. Sorting
alphabetically is wrong for every chart a clothes shop uses, so the chart is the
source of the order and it writes the attribute values itself.
"""

import frappe
from frappe import _
from frappe.model.document import Document

DEFAULT_ATTRIBUTE = "Tex Size"


class TexSizeChart(Document):
	def validate(self):
		self.validate_unique_sizes()
		for row in self.rows:
			row.size = (row.size or "").strip()
			row.abbr = (row.abbr or "").strip().upper()

	def validate_unique_sizes(self):
		seen = set()
		for row in self.rows:
			key = (row.size or "").strip().casefold()
			if key in seen:
				frappe.throw(_("{0} is on this chart twice.").format(row.size))
			seen.add(key)

		abbrs = set()
		for row in self.rows:
			abbr = (row.abbr or "").strip().upper()
			if abbr in abbrs:
				frappe.throw(
					_("Two sizes on this chart are both shortened to {0}. "
					  "The short form goes into the item code, so it has to be unique.").format(abbr)
				)
			abbrs.add(abbr)

	def on_update(self):
		self.push_to_attribute()

	def push_to_attribute(self) -> int:
		"""Put this chart's sizes on the Item Attribute, in this chart's order.

		Only rows this chart owns are touched: two charts can share one
		attribute — menswear and kidswear both use S/M/L — and neither should
		delete the other's sizes.
		"""
		attribute = self.attribute or DEFAULT_ATTRIBUTE
		if not frappe.db.exists("Item Attribute", attribute):
			return 0

		doc = frappe.get_doc("Item Attribute", attribute)
		by_value = {(row.attribute_value or "").casefold(): row
		            for row in doc.item_attribute_values}

		added = 0
		for row in self.rows:
			existing = by_value.get((row.size or "").casefold())
			if existing:
				if existing.abbr != row.abbr:
					existing.abbr = row.abbr
					added += 1
				continue
			doc.append("item_attribute_values", {"attribute_value": row.size, "abbr": row.abbr})
			added += 1

		if added:
			doc.flags.ignore_permissions = True
			doc.save(ignore_permissions=True)
		return added


def ordered_sizes(attribute: str = DEFAULT_ATTRIBUTE) -> list[str]:
	"""Every size on this attribute, in the order the charts put them in.

	`Item Attribute Value.idx` is the order; a plain `frappe.get_all` without
	it hands back alphabetical, which puts L before M before S.
	"""
	return frappe.get_all(
		"Item Attribute Value",
		filters={"parent": attribute, "parenttype": "Item Attribute"},
		pluck="attribute_value",
		order_by="idx asc",
	)
