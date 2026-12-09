# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""A cart parked for thirty seconds while the customer walks to another rack.

Not a draft invoice. A hold is the most common thing that happens at a cloth
counter and the least consequential: writing a Sales Invoice draft for one would
burn an invoice number, fire every `Sales Invoice` hook on the site, and pay for
a full re-price on a cart that may be abandoned. This stores one JSON blob and
posts nothing — which is not a second invoice system by any reading.

A bill genuinely parked for later still goes through `save_draft`.
"""

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime


class TexHeldBill(Document):
	def validate(self):
		self.summarise()
		if not self.held_at:
			self.held_at = now_datetime()

	def summarise(self):
		"""Keep the list readable without anybody parsing the blob to draw it."""
		lines = self.lines()
		self.item_count = len(lines)
		self.estimated_total = sum(flt(row.get("qty")) * flt(row.get("rate")) for row in lines)

		if self.customer and not self.customer_name:
			self.customer_name = frappe.db.get_value("Customer", self.customer, "customer_name")

	def lines(self) -> list[dict]:
		if not self.cart:
			return []
		try:
			data = json.loads(self.cart)
		except ValueError:
			frappe.throw(_("This held bill cannot be read back. Start it again."))
		return data.get("items") or []

	def payload(self) -> dict:
		try:
			return json.loads(self.cart or "{}")
		except ValueError:
			return {}
