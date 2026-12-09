# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Tex Branch Profile — one row per shop.

Everything shop-scoped reads this: which shelf the stock sits on, where a return
goes back to, which till is the default one, what the counter prices from, and
whose letter head prints.
"""

import frappe
from frappe import _
from frappe.model.document import Document

# Every warehouse field, and what it is for. Used by the "one warehouse, one
# purpose" check and by `utils.branch.get_branch_warehouses`.
WAREHOUSE_FIELDS = (
	"default_warehouse",
	"return_warehouse",
	"damaged_warehouse",
	"alteration_warehouse",
	"transit_warehouse",
)


class TexBranchProfile(Document):
	def validate(self):
		self.branch_code = (self.branch_code or "").strip().upper()
		self.validate_one_head_office()
		self.validate_warehouses()
		self.tag_warehouses()

	def validate_one_head_office(self):
		if not self.is_head_office:
			return

		other = frappe.db.get_value(
			"Tex Branch Profile",
			{"is_head_office": 1, "name": ["!=", self.name or ""]},
			"name",
		)
		if other:
			frappe.throw(
				_("{0} is already the head office. A chain has one.").format(other),
				title=_("Head office already set"),
			)

	def validate_warehouses(self):
		"""A warehouse belongs to one shop and one purpose, or the stock report lies.

		The returns shelf is the deliberate exception: an unworn shirt goes
		straight back on the rack it came off, so most shops point it at the
		selling shelf.
		"""
		seen = {}
		for field in WAREHOUSE_FIELDS:
			warehouse = self.get(field)
			if not warehouse:
				continue

			if warehouse in seen and {field, seen[warehouse]} != {"default_warehouse", "return_warehouse"}:
				frappe.throw(
					_("{0} is already this shop's {1}. Give each one its own warehouse "
					  "so the stock in each is countable.").format(
						warehouse, _(self.meta.get_label(seen[warehouse]))),
					title=_("One warehouse, one purpose"),
				)
			seen.setdefault(warehouse, field)

			company = frappe.db.get_value("Warehouse", warehouse, "company")
			if company and self.company and company != self.company:
				frappe.throw(
					_("{0} belongs to {1}, not to {2}.").format(warehouse, company, self.company)
				)

	def tag_warehouses(self):
		"""Stamp `custom_branch` on this shop's warehouses.

		Every shop-wise stock query joins `Warehouse.custom_branch`, so a
		warehouse named here but not tagged would hold stock nobody could see.
		A warehouse already tagged to another shop is left alone and reported —
		silently re-pointing it would move somebody else's stock on a report.
		"""
		if not frappe.db.has_column("Warehouse", "custom_branch"):
			return

		for field in WAREHOUSE_FIELDS:
			warehouse = self.get(field)
			if not warehouse:
				continue

			current = frappe.db.get_value("Warehouse", warehouse, "custom_branch")
			if current == self.branch:
				continue
			if current:
				frappe.throw(
					_("{0} is already {1}'s warehouse. Pick another one for this shop.").format(
						warehouse, current)
				)
			frappe.db.set_value("Warehouse", warehouse, "custom_branch", self.branch,
			                    update_modified=False)


def get_profile(branch: str | None):
	"""This shop's profile, or nothing. Cached — it is read on every page."""
	if not branch:
		return None
	name = frappe.db.get_value("Tex Branch Profile", {"branch": branch}, "name")
	return frappe.get_cached_doc("Tex Branch Profile", name) if name else None
