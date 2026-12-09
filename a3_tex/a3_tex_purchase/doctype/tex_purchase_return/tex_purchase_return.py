# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Tex Purchase Return — the record of *why* goods went back to a supplier.

This document posts nothing. Rule 3 stands: the stock and the money move through
ERPNext's own return documents, built by `make_return_doc`, and this holds what
those documents cannot — the reason, the photograph, who authorised it, and
which of the four shapes was used.

Without it, "why did we debit-note forty thousand rupees to Surat Textiles in
July" has no answer. A3 Retail's `stock_damage_report.py` says as much where it
punts the case: *"Return to Supplier (handled outside this document)"*. This is
the outside.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, nowdate

# Which of the four shapes a reason implies, when nothing else decides.
NO_STOCK_MOVES = "Rate Difference"


class TexPurchaseReturn(Document):
	def validate(self):
		self.load_source()
		self.compute()
		self.validate_ceilings()
		self.validate_remarks()

	def load_source(self):
		if not (self.return_against_doctype and self.return_against):
			frappe.throw(_("Which of the supplier's documents is this against?"))

		source = frappe.get_doc(self.return_against_doctype, self.return_against)
		if source.docstatus != 1:
			frappe.throw(_("{0} was never posted.").format(source.name))
		if source.get("is_return"):
			frappe.throw(_("{0} is itself a return.").format(source.name))

		self.supplier = source.supplier
		self.supplier_name = source.supplier_name
		self.company = source.company
		self.branch = source.get("branch") or self.branch
		# A receipt has no `bill_no` — the paper that came with the goods is the
		# supplier's delivery note — so a return off one recorded no number at all.
		from a3_tex.api.purchase import their_number

		self.original_bill_no = their_number(source)
		self.original_date = source.get("bill_date") or source.get("posting_date")
		if not self.posting_date:
			self.posting_date = nowdate()
		if not self.authorised_by:
			self.authorised_by = frappe.db.get_value(
				"Employee", {"user_id": frappe.session.user, "status": "Active"}, "name")

	def compute(self):
		self.total_qty = 0.0
		self.total_amount = 0.0
		for row in self.items:
			row.amount = flt(row.qty) * flt(row.rate)
			self.total_qty += flt(row.qty)
			self.total_amount += flt(row.amount)
		self.grand_total = flt(self.total_amount) + flt(self.total_tax)

	def validate_ceilings(self):
		"""Never ask for more than is still returnable.

		ERPNext refuses it too, at submit, with a message about stock over-return.
		Saying it here names the item and the number instead.
		"""
		for row in self.items:
			ceiling = flt(row.original_qty) - flt(row.already_returned_qty)
			if flt(row.qty) - ceiling > 0.005:
				frappe.throw(
					_("Only {0} of {1} can still go back — {2} were bought and {3} "
					  "have gone already.").format(
						ceiling, row.item_name or row.item_code,
						flt(row.original_qty), flt(row.already_returned_qty)),
					title=_("More than was bought"),
				)
			if flt(row.qty) <= 0:
				frappe.throw(_("{0} has nothing going back on it.")
				             .format(row.item_name or row.item_code))

	def validate_remarks(self):
		if self.reason in ("Quality Rejection", "Damaged in Transit", "Rate Difference") \
				and not (self.remarks or "").strip():
			frappe.throw(
				_("'{0}' needs a note — the supplier will ask what was wrong.")
				.format(self.reason))

	def on_submit(self):
		self.db_set("status", "Submitted", update_modified=False)

	def on_cancel(self):
		if self.debit_note or self.return_receipt:
			frappe.throw(
				_("This has already raised {0}. Cancel that first.")
				.format(self.debit_note or self.return_receipt))
		self.db_set("status", "Cancelled", update_modified=False)

	def moves_stock(self) -> bool:
		"""A rate difference sends nothing back — it only corrects the price."""
		return self.reason != NO_STOCK_MOVES
