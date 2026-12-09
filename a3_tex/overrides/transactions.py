# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Stamp the shop on every transaction that carries one.

`branch` is an Accounting Dimension, so ERPNext puts the field on every
transaction the moment the dimension exists. Filling it is what makes shop-wise
reporting possible and what `require_branch_access` checks — and a document made
by one of ERPNext's own mappers (`make_purchase_receipt`, `make_return_doc`)
arrives with the field blank, because the mapper copies fields it knows about.

So this runs on `before_validate` for the documents a shop actually raises, and
never overwrites a shop already on the document.
"""

import frappe

# Everything a shop raises that has somewhere to put the shop.
BRANCH_STAMPED = (
	"Purchase Order",
	"Purchase Receipt",
	"Purchase Invoice",
	"Sales Invoice",
	"Stock Entry",
	"Stock Reconciliation",
	"Material Request",
	"Landed Cost Voucher",
	"Payment Entry",
	"Journal Entry",
)


def stamp_branch(doc, method=None):
	if not doc.meta.has_field("branch") or doc.get("branch"):
		return

	branch = _branch_for(doc)
	if branch:
		doc.branch = branch


def _branch_for(doc) -> str | None:
	"""Where this document belongs, in the order the answer is most certain.

	The counter on the document beats the person saving it: a manager finishing
	somebody else's bill must not move it to their own shop.
	"""
	if doc.get("tex_counter"):
		found = frappe.db.get_value("POS Profile", doc.tex_counter, "custom_branch")
		if found:
			return found

	if doc.get("set_warehouse"):
		found = frappe.db.get_value("Warehouse", doc.set_warehouse, "custom_branch")
		if found:
			return found

	for row in doc.get("items") or []:
		if row.get("warehouse"):
			found = frappe.db.get_value("Warehouse", row.warehouse, "custom_branch")
			if found:
				return found

	from a3_tex.utils.branch import get_user_branch

	return get_user_branch()
