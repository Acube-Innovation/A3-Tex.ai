# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Take the demo shop back out.

    bench --site <site> execute a3_tex.demo.wipe.run

Deletes in dependency order and stops at the first thing it cannot remove,
rather than leaving half a shop behind.
"""

import frappe

from a3_tex.demo.install import BRANCH, COMPANY


def run(confirm: bool = False):
	if not confirm:
		print("This removes the demo shop. Re-run with --kwargs \"{'confirm': True}\".")
		return

	# Dependency order, goods travelling backwards: a return points at an
	# invoice, an invoice at a receipt, a receipt at an order. Stock Entry is
	# last because everything above it moved stock of its own.
	for doctype, filters in (
		("Tex Counter Closing", {"branch": BRANCH}),
		("Sales Invoice", {"company": COMPANY}),
		# After the bills: cancelling one hands its floor customer back first.
		("Tex Sales Session", {"branch": BRANCH}),
		("POS Opening Entry", {"company": COMPANY}),
		("Tex Purchase Return", {"branch": BRANCH}),
		("Purchase Invoice", {"company": COMPANY}),
		("Purchase Receipt", {"company": COMPANY}),
		("Purchase Order", {"company": COMPANY}),
		("Journal Entry", {"company": COMPANY}),
		("Stock Entry", {"company": COMPANY}),
	):
		for name in frappe.get_all(doctype, filters=filters, pluck="name"):
			doc = frappe.get_doc(doctype, name)
			if doc.docstatus == 1:
				doc.flags.ignore_permissions = True
				doc.cancel()
			frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)

	frappe.db.commit()
	print("demo transactions removed; masters left in place")
