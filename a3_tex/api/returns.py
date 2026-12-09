# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Taking something back, and swapping it for something else.

The whole document is built by ERPNext:

    from erpnext.controllers.sales_and_purchase_return import make_return_doc
    ret = make_return_doc("Sales Invoice", original)

That one call sets `is_return`, `return_against`, `ignore_pricing_rule`, per-row
quantities **already net of everything returned before**, the
`sales_invoice_item` back-reference that powers ERPNext's own over-return
refusal, negated payments, negated discount, negated Actual taxes, and the
Credit Note print heading. This module trims the rows the customer is not
returning, decides which shelf the goods go back on, and settles the money.

**Never hand-build a return.** The netting alone is three joins and a precision
rule, and getting it slightly wrong means refunding the same shirt twice.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from a3_tex.api import has_role, parse_payload, require_permission, require_role
from a3_tex.api.counter import _require_session, _session
from a3_tex.api.staff import _me

REFUND_MODES = ("Cash", "Card Reversal", "UPI Reversal", "Credit Note", "Exchange")


# ---------------------------------------------------------------------------
# Finding the original
# ---------------------------------------------------------------------------
@frappe.whitelist()
def find_original(query: str = "", limit: int = 10) -> list[dict]:
	"""The bill this came off — by its number, the customer's mobile, or a tag."""
	employee = _me()
	require_permission("Sales Invoice", "read")

	query = (query or "").strip()
	if len(query) < 3:
		return []

	from a3_tex.api.customer import mobile_field, normalise

	conditions = ["si.docstatus = 1", "si.is_return = 0", "si.branch = %(branch)s"]
	values = {"branch": employee.branch, "like": f"%{query}%", "limit": int(limit)}
	clauses = ["si.name like %(like)s", "si.customer_name like %(like)s"]

	field = mobile_field()
	number = normalise(query)
	if field and number and len(number) >= 6:
		clauses.append(f"cust.`{field}` like %(mobile)s")
		values["mobile"] = f"%{number}%"

	# A hang tag finds every bill that piece was ever on.
	item = frappe.db.get_value("Item Barcode", {"barcode": query, "parenttype": "Item"}, "parent")
	if item:
		clauses.append("exists (select 1 from `tabSales Invoice Item` sii "
		               "where sii.parent = si.name and sii.item_code = %(item)s)")
		values["item"] = item

	return frappe.db.sql(f"""
		select si.name, si.customer, si.customer_name, si.posting_date,
		       si.grand_total, si.total_qty
		from `tabSales Invoice` si
		left join `tabCustomer` cust on cust.name = si.customer
		where {" and ".join(conditions)} and ({" or ".join(clauses)})
		order by si.posting_date desc, si.creation desc
		limit %(limit)s
	""", values, as_dict=True)


@frappe.whitelist()
def original(invoice: str) -> dict:
	"""The bill and what is still returnable off it."""
	employee = _me()
	require_permission("Sales Invoice", "read")

	# Reachable from a typed or stale ?bill= link, so answer in the counter's
	# words rather than letting the framework say "Sales Invoice ... not found".
	if not frappe.db.exists("Sales Invoice", invoice):
		frappe.throw(_("There is no bill with that number."), frappe.DoesNotExistError)

	doc = frappe.get_doc("Sales Invoice", invoice)
	if doc.get("branch") and doc.branch != employee.branch:
		frappe.throw(_("That bill was rung up at another shop."), frappe.PermissionError)
	if doc.docstatus != 1:
		frappe.throw(_("That bill was never finished."))
	if doc.is_return:
		frappe.throw(_("{0} is itself a refund.").format(invoice))

	window = _window_state(doc)

	return {
		"invoice": doc.name,
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"posting_date": str(doc.posting_date),
		"grand_total": flt(doc.grand_total),
		"lines": _returnable(doc),
		"window": window,
		"reasons": reasons(),
		"refund_modes": _allowed_refund_modes(doc),
	}


def _returnable(doc) -> list[dict]:
	"""Each line with its ceiling made visible.

	The ceiling is ERPNext's, not ours — `validate_returned_items` enforces it.
	Showing it just means the counter sees the limit before they type, instead
	of after.
	"""
	from erpnext.controllers.sales_and_purchase_return import get_returned_qty_map_for_row

	lines = []
	for row in doc.items:
		returned = get_returned_qty_map_for_row(doc.name, doc.customer, row.name, "Sales Invoice")
		already = abs(flt(returned.get("qty")))
		item = frappe.db.get_value(
			"Item", row.item_code,
			["tex_no_return", "tex_item_kind", "has_batch_no"], as_dict=True) or frappe._dict()

		lines.append({
			"row": row.name,
			"item_code": row.item_code,
			"item_name": row.item_name,
			"size": row.get("tex_size"),
			"colour": row.get("tex_colour"),
			"uom": row.uom,
			"rate": flt(row.rate),
			"original_qty": flt(row.qty),
			"already_returned": already,
			"returnable": flt(row.qty) - already,
			"no_return": bool(item.tex_no_return),
			"kind": item.tex_item_kind,
			"batch_no": row.get("batch_no"),
		})
	return lines


@frappe.whitelist()
def reasons() -> list[dict]:
	_me()
	return frappe.get_all(
		"Tex Return Reason", filters={"is_active": 1},
		fields=["name", "reason", "requires_remarks", "routes_to_damaged",
		        "blocks_cash_refund"],
		order_by="idx asc, reason asc",
	)


# ---------------------------------------------------------------------------
# Taking it back
# ---------------------------------------------------------------------------
@frappe.whitelist()
def create_return(payload) -> dict:
	"""Build, settle and post the refund."""
	employee = _me()
	require_role("Tex Cashier", "Tex Branch Manager")
	session = _require_session()

	data = parse_payload(payload)
	ret = _build_return(data, employee, session)
	_settle(ret, data, session)

	ret.flags.ignore_permissions = True
	ret.insert(ignore_permissions=True)
	ret.submit()

	from a3_tex.api.pos import print_url_for

	return {
		"invoice": ret.name,
		"against": ret.return_against,
		"refund": abs(flt(ret.rounded_total) or flt(ret.grand_total)),
		"mode": ret.get("tex_refund_mode"),
		"outstanding": flt(ret.outstanding_amount),
		"print_url": print_url_for(ret.name, "return"),
	}


@frappe.whitelist()
def exchange(payload) -> dict:
	"""Something back, something else out, and the difference settled.

	Three documents, not one net bill: a bill carrying negative and positive
	lines breaks `return_against` traceability and GST reporting, and hands the
	customer a receipt they cannot read.

	It all happens in one request, so Frappe's transaction makes it atomic.
	"""
	employee = _me()
	require_role("Tex Cashier", "Tex Branch Manager")
	session = _require_session()

	data = parse_payload(payload)
	fresh_items = data.get("new_items") or []
	if not fresh_items:
		frappe.throw(_("An exchange needs something going the other way. "
		               "If nothing is, take it back as a refund instead."))

	# 1. what comes back — settled by the swap, so no money moves on it
	ret = _build_return({**data, "refund_mode": "Exchange"}, employee, session)
	ret.set("payments", [])
	ret.is_pos = 0
	ret.flags.ignore_permissions = True
	ret.insert(ignore_permissions=True)
	ret.submit()

	credit = abs(flt(ret.rounded_total) or flt(ret.grand_total))

	# 2. what goes out
	from a3_tex.api.pos import _build_invoice, print_url_for

	sale, _cc = _build_invoice(
		{"customer": ret.customer, "items": fresh_items,
		 "discount_percent": data.get("discount_percent")},
		employee, session, draft=False)
	if sale.meta.has_field("tex_exchange_of"):
		sale.tex_exchange_of = ret.name

	sale.calculate_taxes_and_totals()
	owed = flt(sale.rounded_total) or flt(sale.grand_total)
	top_up = owed - credit

	# The customer hands over only the difference, and that difference is a
	# **payment row on the bill** rather than a separate Payment Entry — the
	# day-close sums payment rows, so cash taken any other way would never be
	# counted in the drawer it physically went into.
	#
	# ERPNext allows a part-paid POS bill: `validate_pos_paid_amount` asks for at
	# least one payment row, not for the full amount. What is left outstanding is
	# exactly the credit, which the knock-off below clears.
	if top_up > 0.005:
		_tender_top_up(sale, top_up, data, session)
	else:
		sale.is_pos = 0
		sale.set("payments", [])

	sale.flags.ignore_permissions = True
	sale.insert(ignore_permissions=True)
	sale.submit()

	# 3. knock the two off against each other
	knock_off = min(credit, owed)
	journal = _knock_off(ret, sale, knock_off) if knock_off > 0.005 else None

	# 4. if what came back was worth more, the rest is handed over
	payment = None
	refund = 0.0
	if credit - owed > 0.005:
		refund = credit - owed
		payment = _refund_the_difference(ret, refund, data, session)

	return {
		"return_invoice": ret.name,
		"sale_invoice": sale.name,
		"journal_entry": journal,
		"payment_entry": payment,
		"credit": credit,
		"owed": owed,
		"top_up": max(top_up, 0.0),
		"refund": refund,
		"print_url": print_url_for(sale.name, "sale"),
		"return_print_url": print_url_for(ret.name, "return"),
	}


@frappe.whitelist()
def recent_returns(limit: int = 10) -> list[dict]:
	employee = _me()
	return frappe.get_all(
		"Sales Invoice",
		filters={"branch": employee.branch, "docstatus": 1, "is_return": 1},
		fields=["name", "customer_name", "grand_total", "return_against",
		        "posting_date", "tex_return_reason", "tex_refund_mode"],
		order_by="creation desc", limit=int(limit),
	)


# ---------------------------------------------------------------------------
# Building it
# ---------------------------------------------------------------------------
def _build_return(data: dict, employee, session):
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	source = data.get("invoice")
	if not source:
		frappe.throw(_("Which bill is this coming off?"))

	original_doc = frappe.get_doc("Sales Invoice", source)
	if original_doc.get("branch") and original_doc.branch != employee.branch:
		frappe.throw(_("That bill was rung up at another shop."), frappe.PermissionError)

	_check_window(original_doc, data)

	wanted = {row["row"]: row for row in (data.get("lines") or []) if flt(row.get("qty")) > 0}
	if not wanted:
		frappe.throw(_("Pick what is coming back."))

	ret = make_return_doc("Sales Invoice", source)

	reason = _reason(data.get("reason"))
	kept = []
	for line in ret.items:
		asked = wanted.get(line.get("sales_invoice_item"))
		if not asked:
			continue

		item = frappe.db.get_value(
			"Item", line.item_code, ["tex_no_return", "item_name"], as_dict=True)
		if item and item.tex_no_return:
			frappe.throw(
				_("{0} cannot be taken back — it was cut or altered for this customer.")
				.format(item.item_name or line.item_code),
				title=_("This one cannot come back"),
			)

		# ERPNext already netted off earlier returns; never ask for more than that.
		ceiling = abs(flt(line.qty))
		asked_qty = flt(asked.get("qty"))
		if asked_qty - ceiling > 0.005:
			frappe.throw(
				_("Only {0} of {1} can still come back.").format(
					ceiling, item.item_name if item else line.item_code))

		line.qty = -abs(asked_qty)
		line.stock_qty = 0          # let ERPNext recompute from qty and the factor
		line.warehouse = _shelf(employee.branch, session, asked, reason)
		kept.append(line)

	if not kept:
		frappe.throw(_("Nothing on that bill matches what was picked."))

	ret.set("items", kept)
	ret.update_stock = 1
	ret.set_posting_time = 1
	ret.posting_date = nowdate()

	if ret.meta.has_field("tex_return_reason"):
		ret.tex_return_reason = data.get("reason")
		ret.tex_return_remarks = data.get("remarks")
		ret.tex_refund_mode = data.get("refund_mode") or "Cash"

	# The refund comes out of *today's* drawer, not the one that took the money.
	if ret.meta.has_field("tex_pos_opening_entry"):
		ret.tex_pos_opening_entry = session.name
		ret.tex_counter = session.pos_profile
		ret.tex_cashier = employee.name

	if reason and reason.requires_remarks and not (data.get("remarks") or "").strip():
		frappe.throw(_("Say what happened — '{0}' needs a note.").format(reason.reason))

	ret.calculate_taxes_and_totals()
	return ret


def _shelf(branch: str, session, line: dict, reason) -> str:
	"""Where the goods physically go.

	Back on the rack by default: that is what a shop does with an unworn shirt,
	and a blanket quarantine warehouse just builds a pile nobody moves back.
	"""
	from a3_tex.utils.branch import get_branch_profile_value

	damaged = bool(line.get("to_damaged")) or bool(reason and reason.routes_to_damaged)

	counter = frappe.db.get_value(
		"POS Profile", session.pos_profile,
		["tex_return_warehouse", "tex_damaged_warehouse", "warehouse"], as_dict=True) \
		or frappe._dict()

	if damaged:
		shelf = (counter.tex_damaged_warehouse
		         or get_branch_profile_value(branch, "damaged_warehouse"))
		if shelf:
			return shelf

	return (counter.tex_return_warehouse
	        or get_branch_profile_value(branch, "return_warehouse")
	        or counter.warehouse
	        or get_branch_profile_value(branch, "default_warehouse"))


# ---------------------------------------------------------------------------
# Settling the money
# ---------------------------------------------------------------------------
def _settle(ret, data: dict, session):
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		allows_cash_refund, cash_refund_limit,
	)

	mode = data.get("refund_mode") or "Cash"
	if mode not in REFUND_MODES:
		frappe.throw(_("That is not a way of refunding."))

	refund = abs(flt(ret.rounded_total) or flt(ret.grand_total))
	reason = _reason(data.get("reason"))

	if mode == "Credit Note":
		# The negative outstanding on the customer *is* the voucher. No new
		# doctype, nothing to reconcile later.
		ret.is_pos = 0
		ret.set("payments", [])
		return

	if mode == "Exchange":
		ret.is_pos = 0
		ret.set("payments", [])
		return

	if mode == "Cash":
		if not allows_cash_refund():
			frappe.throw(_("This shop does not give cash back. Offer a credit note "
			               "or an exchange."))
		if reason and reason.blocks_cash_refund:
			frappe.throw(_("'{0}' cannot be refunded in cash.").format(reason.reason))

		limit = cash_refund_limit()
		if refund > limit and not has_role("Tex Branch Manager"):
			frappe.throw(
				_("{0} back in cash is more than you can give on your own. "
				  "Ask your manager.").format(
					frappe.format_value(refund, {"fieldtype": "Currency"})),
				title=_("Too much cash"),
			)
		_check_drawer(session, refund)
		ret.set("payments", [{"mode_of_payment": _cash_mode(session), "amount": -refund}])
		return

	# Card or UPI reversal — only into a mode the till can reverse into.
	wanted = "Credit Card" if mode == "Card Reversal" else "UPI"
	if not _reversible(session, wanted):
		frappe.throw(
			_("{0} cannot be reversed at this counter. Refund in cash, or give a "
			  "credit note.").format(wanted))
	ret.set("payments", [{"mode_of_payment": wanted, "amount": -refund}])


def _check_drawer(session, refund: float):
	"""A cash refund bigger than the drawer is a promise the till cannot keep."""
	from a3_tex.a3_tex_counter.doctype.tex_counter_closing.tex_counter_closing import (
		session_totals,
	)

	available = flt(session_totals(session.name)["expected_cash"])
	if refund - available > 0.005:
		frappe.throw(
			_("There is only {0} in the till. Refund by UPI, or give a credit note.")
			.format(frappe.format_value(available, {"fieldtype": "Currency"})),
			title=_("Not enough cash"),
		)


def _reversible(session, mode: str) -> bool:
	row = frappe.db.get_value(
		"POS Payment Method",
		{"parent": session.pos_profile, "mode_of_payment": mode},
		"allow_in_returns")
	return bool(row)


def _cash_mode(session) -> str:
	for row in frappe.get_all(
		"POS Payment Method", filters={"parent": session.pos_profile},
		fields=["mode_of_payment"], order_by="idx asc"):
		if frappe.db.get_value("Mode of Payment", row.mode_of_payment, "type") == "Cash":
			return row.mode_of_payment
	return "Cash"


def _knock_off(ret, sale, amount: float) -> str:
	"""One Journal Entry setting the credit note against the new bill.

	ERPNext's own idiom for this, so both outstandings end up correct and the
	customer's ledger reads as one exchange rather than two loose documents.
	"""
	receivable = sale.debit_to or ret.debit_to
	entry = frappe.new_doc("Journal Entry")
	entry.voucher_type = "Credit Note"
	entry.company = sale.company
	entry.posting_date = nowdate()
	entry.user_remark = _("Exchange: {0} taken back against {1}").format(ret.name, sale.name)

	# The direction matters and is easy to get backwards. A sales invoice sits as
	# a *debit* on the customer's receivable, so it is **credited** to clear it; a
	# credit note sits as a credit, so it is **debited**. Getting these the wrong
	# way round does not error — it doubles what the customer appears to owe.
	entry.append("accounts", {
		"account": receivable,
		"party_type": "Customer",
		"party": sale.customer,
		"credit_in_account_currency": amount,
		"reference_type": "Sales Invoice",
		"reference_name": sale.name,
	})
	entry.append("accounts", {
		"account": receivable,
		"party_type": "Customer",
		"party": ret.customer,
		"debit_in_account_currency": amount,
		"reference_type": "Sales Invoice",
		"reference_name": ret.name,
	})

	entry.flags.ignore_permissions = True
	entry.insert(ignore_permissions=True)
	entry.submit()
	return entry.name


def _tender_top_up(sale, amount: float, data: dict, session):
	"""Put the difference on the bill as money taken at this till.

	The rows must add up to the difference and no more: over-tendering here would
	turn the credit note into change, which is not what anybody agreed to.
	"""
	tenders = [row for row in (data.get("tenders") or []) if flt(row.get("amount")) > 0]
	if not tenders:
		tenders = [{"mode": _cash_mode(session), "amount": amount}]

	given = sum(flt(row.get("amount")) for row in tenders)
	if abs(given - amount) > 0.005:
		frappe.throw(
			_("The difference is {0} but {1} was put in. An exchange takes the "
			  "difference exactly.").format(
				frappe.format_value(amount, {"fieldtype": "Currency"}),
				frappe.format_value(given, {"fieldtype": "Currency"})),
			title=_("Not the difference"),
		)

	sale.set("payments", [])
	for row in tenders:
		sale.append("payments", {"mode_of_payment": row.get("mode"),
		                         "amount": flt(row.get("amount"))})


def _refund_the_difference(ret, refund: float, data: dict, session):
	"""When what came back is worth more than what went out.

	The remainder is handed over as cash, under the same drawer and limit checks
	a plain refund gets.
	"""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		allows_cash_refund,
	)

	if not allows_cash_refund():
		return

	_check_drawer(session, refund)
	payment = frappe.new_doc("Payment Entry")
	payment.payment_type = "Pay"
	payment.party_type = "Customer"
	payment.party = ret.customer
	payment.company = ret.company
	payment.posting_date = nowdate()
	payment.paid_amount = refund
	payment.received_amount = refund
	payment.paid_from = frappe.db.get_value(
		"Account", {"company": ret.company, "account_type": "Cash", "is_group": 0}, "name")
	payment.paid_to = ret.debit_to
	payment.append("references", {
		"reference_doctype": "Sales Invoice",
		"reference_name": ret.name,
		"allocated_amount": refund,
	})
	payment.flags.ignore_permissions = True
	payment.insert(ignore_permissions=True)
	payment.submit()
	return payment.name


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------
def _window_state(doc) -> dict:
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		exchange_window_days, return_window_days,
	)

	sold_on = getdate(doc.posting_date)
	today = getdate(nowdate())
	age = (today - sold_on).days

	return {
		"days_ago": age,
		"return_by": str(add_days(sold_on, return_window_days())),
		"exchange_by": str(add_days(sold_on, exchange_window_days())),
		"within_return": age <= return_window_days(),
		"within_exchange": age <= exchange_window_days(),
		"can_override": has_role("Tex Branch Manager"),
	}


def _check_window(doc, data: dict):
	state = _window_state(doc)
	if state["within_return"]:
		return

	if not (data.get("override") and state["can_override"]):
		frappe.throw(
			_("This was bought {0} days ago and the window is {1} days. "
			  "A manager can still take it back.").format(
				state["days_ago"],
				(getdate(state["return_by"]) - getdate(doc.posting_date)).days),
			title=_("Past the return window"),
		)


def _reason(name: str | None):
	if not name:
		return None
	return frappe.db.get_value(
		"Tex Return Reason", name,
		["name", "reason", "requires_remarks", "routes_to_damaged", "blocks_cash_refund"],
		as_dict=True)


def _allowed_refund_modes(doc) -> list[str]:
	"""Only the ways this shop can actually give money back."""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		allows_cash_refund,
	)

	modes = []
	session = _session(required=False)
	if allows_cash_refund():
		modes.append("Cash")
	if session and _reversible(session, "Credit Card"):
		modes.append("Card Reversal")
	if session and _reversible(session, "UPI"):
		modes.append("UPI Reversal")
	modes += ["Credit Note", "Exchange"]
	return modes
