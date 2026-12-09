# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Finding the person at the counter, usually by their mobile number.

The mobile column's *name* is resolved once rather than declared: a bench that
already carries a sibling app has `a3_mobile_no` on Customer, and one person
walking into two of the bench's shops is one Customer. A second half-filled
column is how you get two different answers to "who is 98470...?".
"""

import re

import frappe
from frappe.utils import flt

from a3_tex.utils import parties
from frappe import _

from a3_tex.api import parse_payload, require_permission
from a3_tex.api.staff import _me


def mobile_field() -> str | None:
	"""Whichever mobile column this site has, cached for the request."""
	if not hasattr(frappe.local, "a3_tex_mobile_field"):
		for candidate in ("tex_mobile_no", "a3_mobile_no", "mobile_no"):
			if frappe.db.has_column("Customer", candidate):
				frappe.local.a3_tex_mobile_field = candidate
				break
		else:
			frappe.local.a3_tex_mobile_field = None
	return frappe.local.a3_tex_mobile_field


def normalise(mobile: str | None) -> str | None:
	"""Ten digits. A number typed with +91, spaces or dashes is the same number."""
	if not mobile:
		return None
	digits = re.sub(r"\D", "", str(mobile))
	if len(digits) > 10:
		digits = digits[-10:]
	return digits or None


@frappe.whitelist()
def find(mobile_no: str) -> dict | None:
	"""The customer for a mobile number, or nothing."""
	_me()
	require_permission("Customer", "read")

	field = mobile_field()
	number = normalise(mobile_no)
	if not (field and number):
		return None

	name = frappe.db.get_value("Customer", {field: number}, "name")
	return profile(name) if name else None


@frappe.whitelist()
def search(query: str = "", limit: int = 8) -> list[dict]:
	"""Type-ahead over name and number."""
	_me()
	require_permission("Customer", "read")

	query = (query or "").strip()
	if len(query) < 2:
		return []

	field = mobile_field()
	fields = ["name", "customer_name"] + ([f"{field} as mobile_no"] if field else [])

	conditions = ["c.disabled = 0", "c.customer_name like %(like)s"]
	if field and query.isdigit():
		conditions = ["c.disabled = 0", f"(c.customer_name like %(like)s or c.`{field}` like %(like)s)"]

	rows = frappe.db.sql(f"""
		select {", ".join("c." + f.split(" as ")[0] + (" as " + f.split(" as ")[1] if " as " in f else "")
		                  for f in fields)}
		from `tabCustomer` c
		where {" and ".join(conditions)}
		order by c.modified desc limit %(limit)s
	""", {"like": f"%{query}%", "limit": int(limit)}, as_dict=True)
	return rows


@frappe.whitelist()
def list_customers(query: str = "", page: int = 1, page_size: int = 25) -> dict:
	"""The shop's customers, newest first — a page at a time.

	`search` is a type-ahead and deliberately answers nothing under two
	characters, which left the customers screen blank until somebody typed. A
	list screen should open showing what is there; the search box narrows it.
	"""
	_me()
	require_permission("Customer", "read")

	page = max(1, int(page or 1))
	page_size = max(1, min(int(page_size or 25), 100))

	field = mobile_field()
	filters = {"disabled": 0}
	or_filters = None
	query = (query or "").strip()
	if query:
		like = ["like", f"%{query}%"]
		or_filters = {"customer_name": like, "name": like}
		if field:
			or_filters[field] = like

	fields = ["name", "customer_name", "customer_group", "territory", "modified"]
	if frappe.get_meta("Customer").has_field("image"):
		fields.append("image")
	if field:
		fields.append(f"{field} as mobile_no")

	total = len(frappe.get_all("Customer", filters=filters, or_filters=or_filters,
	                           pluck="name", limit=0))
	rows = frappe.get_all("Customer", filters=filters, or_filters=or_filters,
	                      fields=fields, order_by="modified desc",
	                      limit_start=(page - 1) * page_size, limit_page_length=page_size)

	return {
		"rows": rows,
		"total": total,
		"page": page,
		"pages": max(1, -(-total // page_size)),
	}


@frappe.whitelist()
def profile(customer: str) -> dict | None:
	"""Who they are and what they have bought here, for the counter's side panel."""
	employee = _me()
	require_permission("Customer", "read")

	field = mobile_field()
	fields = ["name", "customer_name", "customer_group", "territory"]
	if field:
		fields.append(f"{field} as mobile_no")

	row = frappe.db.get_value("Customer", customer, fields, as_dict=True)
	if not row:
		return None

	row["recent"] = frappe.get_all(
		"Sales Invoice",
		filters={"customer": customer, "docstatus": 1},
		fields=["name", "posting_date", "grand_total", "is_return"],
		order_by="posting_date desc, creation desc",
		limit=5,
	)
	# What the shop means by these two, which is not quite what the table says.
	#
	# A visit is a time they came in and bought something, so a credit note is
	# not one — it is the same visit written down again, and counting it would
	# make an unhappy customer look like a regular.
	#
	# Spend is the other way round: a refund is money that came back, so the
	# return's negative grand_total belongs in the sum and nets it off. Someone
	# who bought Rs 5,000 and returned Rs 2,000 has spent Rs 3,000 here.
	# This shop's figures, not the chain's. `customer_bills` below is scoped to
	# the branch, so counting every shop here would put a total on the card that
	# the list under it visibly contradicts — and would show a Kochi manager what
	# Kozhikode sold. Rule 5 applies to a summary exactly as it does to a list.
	scope = {"customer": customer, "docstatus": 1}
	if frappe.get_meta("Sales Invoice").has_field("branch"):
		scope["branch"] = employee.branch

	row["visits"] = frappe.db.count("Sales Invoice", dict(scope, is_return=0))
	row["spent"] = sum(flt(amount) for amount in frappe.get_all(
		"Sales Invoice", filters=scope, pluck="grand_total"))
	return row


@frappe.whitelist()
def customer_bills(customer: str, page: int = 1, page_size: int = 8) -> dict:
	"""What this customer has bought, newest first, a page at a time."""
	employee = _me()
	require_permission("Sales Invoice", "read")

	page = max(1, int(page or 1))
	page_size = max(1, min(int(page_size or 8), 50))

	filters = {"customer": customer, "docstatus": 1, "branch": employee.branch}
	if not frappe.get_meta("Sales Invoice").has_field("branch"):
		filters.pop("branch")

	total = frappe.db.count("Sales Invoice", filters)
	rows = frappe.get_all(
		"Sales Invoice", filters=filters,
		fields=["name", "posting_date", "posting_time", "grand_total", "is_return",
		        "total_qty", "outstanding_amount"],
		order_by="posting_date desc, creation desc",
		limit_start=(page - 1) * page_size, limit_page_length=page_size,
	)
	for row in rows:
		row["kind"] = "Return" if row.get("is_return") else "Sale"

	return {
		"rows": rows,
		"total": total,
		"page": page,
		"pages": max(1, -(-total // page_size)),
	}


@frappe.whitelist()
def save(payload) -> dict:
	"""Create or update a customer from the counter, without leaving the bill."""
	_me()
	data = parse_payload(payload)

	name = (data.get("customer_name") or "").strip()
	number = normalise(data.get("mobile_no"))
	if not name:
		frappe.throw(_("Type the customer's name."))

	field = mobile_field()
	existing = data.get("customer")
	if not existing and field and number:
		existing = frappe.db.get_value("Customer", {field: number}, "name")

	if existing:
		require_permission("Customer", "write")
		doc = frappe.get_doc("Customer", existing)
	else:
		require_permission("Customer", "create")
		doc = frappe.new_doc("Customer")
		doc.customer_type = "Individual"
		doc.customer_group = parties.customer_group()
		doc.territory = parties.territory()

	doc.customer_name = name
	if field and number:
		doc.set(field, number)
	if data.get("email"):
		doc.email_id = data["email"]

	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save(ignore_permissions=True)
	return profile(doc.name)


@frappe.whitelist()
def walk_in() -> str:
	"""The customer a bill goes to when nobody gives a name.

	Every bill needs one, and asking for a name to sell a handkerchief is how a
	counter queue stops moving.
	"""
	_me()
	name = "Walk-in Customer"
	if frappe.db.exists("Customer", name):
		return name

	require_permission("Customer", "create")
	doc = frappe.new_doc("Customer")
	doc.customer_name = name
	doc.customer_type = "Individual"
	doc.customer_group = parties.customer_group()
	doc.territory = parties.territory()
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name
