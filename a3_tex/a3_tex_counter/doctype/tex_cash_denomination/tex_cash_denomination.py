# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""One line of a cash count: how many of a note, and what that comes to."""

from frappe.model.document import Document
from frappe.utils import cint, flt


class TexCashDenomination(Document):
	def validate(self):
		self.amount = flt(self.denomination) * cint(self.count)
