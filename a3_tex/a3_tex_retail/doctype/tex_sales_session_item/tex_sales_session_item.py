# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""One piece in a floor customer's basket."""

from frappe.model.document import Document
from frappe.utils import flt


class TexSalesSessionItem(Document):
	def validate(self):
		self.amount = flt(self.qty) * flt(self.rate)
