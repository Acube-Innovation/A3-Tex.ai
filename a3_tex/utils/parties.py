# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""What a new customer is filed under.

`get_value("Customer Group", {"is_group": 0})` returns *whichever leaf the
database hands back first* — on this site that was "Wholesale", so every
walk-in buying a handkerchief was filed as a wholesale account. Nothing
complains, and it stays wrong: `customer_group` is what a Pricing Rule matches
on, so a bulk rate written for the trade would quietly reach the counter.

A cloth shop's default customer is a person. Name that once, here.
"""

import frappe

RETAIL_GROUP = "Individual"
HOME_TERRITORY = "India"


def customer_group() -> str | None:
	"""The group a counter customer belongs to."""
	return _leaf("Customer Group", RETAIL_GROUP)


def territory() -> str | None:
	"""Where the shop sells."""
	return _leaf("Territory", HOME_TERRITORY)


def _leaf(doctype: str, preferred: str) -> str | None:
	"""The preferred leaf if it exists, otherwise any leaf, otherwise nothing."""
	if frappe.db.exists(doctype, preferred) and not frappe.db.get_value(
		doctype, preferred, "is_group"
	):
		return preferred
	return frappe.db.get_value(doctype, {"is_group": 0}, "name", order_by="lft asc")
