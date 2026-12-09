# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""One line going back to a supplier."""

from frappe.model.document import Document
from frappe.utils import flt


class TexPurchaseReturnItem(Document):
	def validate(self):
		self.amount = flt(self.qty) * flt(self.rate)
