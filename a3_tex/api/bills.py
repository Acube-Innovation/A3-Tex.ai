# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Bills already rung up: looking one out, reprinting it, taking what is owed.

Read-only, with one exception — a bill left part-paid can be settled here. That
is the only thing a counter ever needs to *do* to a bill that is already posted;
everything else about it is a matter of looking.

This is also where the stock ledger's drill-through lands, so a row saying
"Sold · SINV-26-00011" opens the bill rather than a PDF.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

from a3_tex.api import parse_payload, require_permission, require_role
from a3_tex.api.staff import _me


@frappe.whitelist()
def summary(on: str | None = None) -> dict:
	"""What the shop has taken today, in four numbers."""
	employee = _me()
	require_permission("Sales Invoice", "read")
	day = on or nowdate()

	row = frappe.db.sql("""
		select
			count(distinct si.name) as bills,
			sum(case when si.is_return = 1 then 1 else 0 end) as returns,
			ifnull(sum(case when si.is_return = 0 then si.grand_total else 0 end), 0) as sold,
			ifnull(sum(case when si.is_return = 1 then si.grand_total else 0 end), 0) as back,
			ifnull(sum(si.grand_total), 0) as net,
			ifnull(sum(si.outstanding_amount), 0) as owed
		from `tabSales Invoice` si
		where si.docstatus = 1 and si.posting_date = %(day)s and si.branch = %(branch)s
	""", {"day": day, "branch": employee.branch}, as_dict=True)[0]

	return {"day": day, "branch": employee.branch, **row}


@frappe.whitelist()
def list_bills(query: str = "", on: str = "", kind: str = "",
               page: int = 1, page_size: int = 40) -> dict:
	"""Every bill this counter has rung up, newest first.

	A counter looking a bill out is usually not looking for today's — so the
	whole book is here, and `on` narrows it to one day when that is what is
	wanted. The search reaches across every day either way.
	"""
	employee = _me()
	require_permission("Sales Invoice", "read")

	page, page_size = max(cint(page), 1), min(cint(page_size) or 40, 100)
	conditions = ["si.docstatus = 1", "si.branch = %(branch)s"]
	values = {"branch": employee.branch, "limit": page_size,
	          "start": (page - 1) * page_size}

	query = (query or "").strip()
	if query:
		from a3_tex.api.customer import mobile_field, normalise

		clauses = ["si.name like %(like)s", "si.customer_name like %(like)s"]
		values["like"] = f"%{query}%"

		field = mobile_field()
		number = normalise(query)
		if field and number and len(number) >= 6:
			clauses.append(f"cust.`{field}` like %(mobile)s")
			values["mobile"] = f"%{number}%"
		conditions.append("(" + " or ".join(clauses) + ")")

	if on:
		conditions.append("si.posting_date = %(day)s")
		values["day"] = getdate(on)

	if kind == "sale":
		conditions.append("ifnull(si.is_return, 0) = 0")
	elif kind == "return":
		conditions.append("si.is_return = 1")
	elif kind == "unpaid":
		conditions.append("si.outstanding_amount > 0.005")

	where = " and ".join(conditions)

	# The list shows the customer's number under their name, so a counter can
	# ring somebody back about a bill without opening it first.
	from a3_tex.api.customer import mobile_field

	field = mobile_field()
	mobile = f"cust.`{field}` as mobile_no," if field else "null as mobile_no,"

	rows = frappe.db.sql(f"""
		select
			si.name, si.posting_date, si.posting_time, si.customer, si.customer_name,
			si.total_qty, si.grand_total, si.rounded_total, si.outstanding_amount,
			si.is_return, si.return_against, si.status,
			{mobile}
			pos.tex_counter_code as counter_code,
			emp.employee_name as cashier_name
		from `tabSales Invoice` si
		left join `tabCustomer` cust on cust.name = si.customer
		left join `tabPOS Profile` pos on pos.name = si.tex_counter
		left join `tabEmployee` emp on emp.name = si.tex_cashier
		where {where}
		order by si.posting_date desc, si.creation desc
		limit %(start)s, %(limit)s
	""", values, as_dict=True)

	for row in rows:
		row["kind"] = "Refund" if row.is_return else "Sale"
		row["owed"] = flt(row.outstanding_amount)

	total = frappe.db.sql(f"""
		select count(*) from `tabSales Invoice` si
		left join `tabCustomer` cust on cust.name = si.customer
		where {where}
	""", values)[0][0]

	return {"rows": rows, "total": total, "page": page,
	        "pages": max(1, -(-total // page_size))}


@frappe.whitelist()
def bill(invoice: str) -> dict:
	"""One bill, in full."""
	employee = _me()
	require_permission("Sales Invoice", "read")

	doc = frappe.get_doc("Sales Invoice", invoice)
	if doc.get("branch") and doc.branch != employee.branch:
		frappe.throw(_("That bill was rung up at another shop."), frappe.PermissionError)

	from a3_tex.print_helpers import tex_rate_summary

	return {
		"name": doc.name,
		"date": str(doc.posting_date),
		"time": str(doc.posting_time),
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"is_return": bool(doc.is_return),
		"return_against": doc.return_against,
		"counter": doc.get("tex_counter"),
		"cashier": frappe.db.get_value("Employee", doc.get("tex_cashier"), "employee_name"),
		"items": [{
			"item_code": row.item_code,
			"item_name": row.item_name,
			"size": row.get("tex_size"),
			"colour": row.get("tex_colour"),
			"qty": flt(row.qty),
			"uom": row.uom,
			"rate": flt(row.rate),
			"amount": flt(row.amount),
		} for row in doc.items],
		"payments": [{"mode": row.mode_of_payment, "amount": flt(row.amount)}
		             for row in (doc.payments or [])],
		"taxes": tex_rate_summary(doc),
		"totals": {
			"net": flt(doc.net_total),
			"discount": flt(doc.discount_amount),
			"tax": flt(doc.total_taxes_and_charges),
			"grand": flt(doc.rounded_total) or flt(doc.grand_total),
			"paid": flt(doc.paid_amount),
			"change": flt(doc.change_amount),
			"owed": flt(doc.outstanding_amount),
			"qty": flt(doc.total_qty),
		},
		"can_return": not doc.is_return,
		"print_url": _print_url(doc),

		# Why it came back, and whether it was half of a swap. A refund and an
		# exchange are the same document to ERPNext; only these tell them apart.
		"reason": doc.get("tex_return_reason"),
		"refund_mode": doc.get("tex_refund_mode"),
		"exchange_of": doc.get("tex_exchange_of"),
		"exchanged_for": frappe.db.get_value(
			"Sales Invoice", {"tex_exchange_of": doc.name, "docstatus": 1}, "name")
		if doc.is_return else None,
	}


@frappe.whitelist()
def collect(invoice: str, amount: float, mode: str = "") -> dict:
	"""Take what is still owed on a bill.

	A Payment Entry, and stamped with today's till so the day-close counts it —
	money taken at a counter that the drawer never hears about is the whole
	failure this app exists to avoid.
	"""
	employee = _me()
	require_role("Tex Cashier", "Tex Branch Manager")

	from a3_tex.api.counter import _require_session

	session = _require_session()
	doc = frappe.get_doc("Sales Invoice", invoice)
	if doc.get("branch") and doc.branch != employee.branch:
		frappe.throw(_("That bill was rung up at another shop."), frappe.PermissionError)

	owed = flt(doc.outstanding_amount)
	amount = flt(amount)
	if owed <= 0.005:
		frappe.throw(_("{0} is paid in full.").format(invoice))
	if amount <= 0:
		frappe.throw(_("How much is being paid?"))
	if amount - owed > 0.005:
		frappe.throw(
			_("Only {0} is owed on this bill.").format(
				frappe.format_value(owed, {"fieldtype": "Currency"})))

	mode = mode or _cash_mode(session)
	account = frappe.db.get_value(
		"Mode of Payment Account", {"parent": mode, "company": doc.company},
		"default_account")
	if not account:
		frappe.throw(
			_("{0} has no account set up, so it could not be banked. "
			  "Ask your accountant.").format(mode))

	payment = frappe.new_doc("Payment Entry")
	payment.payment_type = "Receive"
	payment.party_type = "Customer"
	payment.party = doc.customer
	payment.company = doc.company
	payment.posting_date = nowdate()
	payment.mode_of_payment = mode
	payment.paid_amount = amount
	payment.received_amount = amount
	payment.paid_from = doc.debit_to
	payment.paid_to = account
	payment.append("references", {
		"reference_doctype": "Sales Invoice",
		"reference_name": doc.name,
		"allocated_amount": amount,
	})
	if payment.meta.has_field("branch"):
		payment.branch = employee.branch

	payment.flags.ignore_permissions = True
	payment.insert(ignore_permissions=True)
	payment.submit()

	doc.reload()
	return {"payment": payment.name, "collected": amount,
	        "still_owed": flt(doc.outstanding_amount)}


@frappe.whitelist()
def print_url(invoice: str, kind: str = "") -> str:
	_me()
	require_permission("Sales Invoice", "read")
	return _print_url(frappe.get_doc("Sales Invoice", invoice), kind)


def _print_url(doc, kind: str = "") -> str:
	from a3_tex.api.pos import print_url_for

	if kind:
		return print_url_for(doc.name, kind)
	if doc.get("tex_exchange_of"):
		return print_url_for(doc.name, "exchange")
	return print_url_for(doc.name, "return" if doc.is_return else "sale")


def _cash_mode(session) -> str:
	for row in frappe.get_all(
		"POS Payment Method", filters={"parent": session.pos_profile},
		fields=["mode_of_payment"], order_by="idx asc"):
		if frappe.db.get_value("Mode of Payment", row.mode_of_payment, "type") == "Cash":
			return row.mode_of_payment
	return "Cash"
