# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The counter: building a bill and taking the money.

A bill is a **`Sales Invoice`** with `is_pos` and `update_stock`, not a
`POS Invoice`. `POSInvoice.on_submit` does loyalty, status and serial/batch
bundles and never posts GL or stock — those land only when the day-close merges
them. In a cloth shop that means the shelf quantity is a day stale and a four
o'clock return looks up a bill with no ledger behind it. A Sales Invoice posts
GST, GL and stock the moment the customer pays.

Ported from A3 Retail's counter, with the reasons intact:

  `_keep_counter_rates`  `set_missing_values` silently re-prices every line from
                         whichever list ERPNext resolves, throwing away a rate
                         the counter just agreed with someone standing there.
  `_stamp_cost_center`   strict user permissions reject a *blank* cost center as
                         firmly as a foreign one, and `set_missing_values` is
                         where the blank comes from.

New here: no bill exists without an open till, cloth is sold by the metre to two
decimals, and the money can arrive in more than one form at once.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, nowdate

from a3_tex.api import has_role, parse_payload, require_permission, require_role, stamp_cost_center
from a3_tex.api.counter import _require_session, _session
from a3_tex.api.staff import _me


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------
@frappe.whitelist()
def bootstrap() -> dict:
	"""Everything the POS needs to draw itself, in one call."""
	employee = _me()
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		max_discount_percent, shows_item_images, slab_threshold, warns_on_slab_boundary,
	)
	from a3_tex.api.catalogue import masters
	from a3_tex.api.counter import _payment_modes

	session = _session(required=False)
	profile = _profile(employee.branch)

	return {
		"branch": employee.branch,
		"employee_name": employee.employee_name,
		"session": session.name if session else None,
		"counter": session.pos_profile if session else None,
		"counter_code": (frappe.db.get_value("POS Profile", session.pos_profile,
		                                     "tex_counter_code") if session else None),
		"opened_at": str(session.period_start_date) if session else None,
		"warehouse": profile.get("default_warehouse"),
		"price_list": profile.get("default_price_list"),
		"payment_modes": _payment_modes(employee.branch,
		                                session.pos_profile if session else None),
		"masters": masters(),
		"max_discount": max_discount_percent(),
		"show_images": shows_item_images(),
		# Only a manager or a buyer may write an Item, so only they are offered
		# the camera. A cashier shown a button that refuses them is worse than
		# no button.
		"can_edit_items": bool(frappe.has_permission("Item", "write")),
		"can_discount_beyond": has_role("Tex Branch Manager"),
		"can_edit_rate": has_role("Tex Branch Manager"),
		"slab_threshold": slab_threshold(),
		"warn_on_slab": warns_on_slab_boundary(),
		"held_count": frappe.db.count("Tex Held Bill",
		                              {"branch": employee.branch, "status": "Held"}),
		"floor_count": _floor_count(employee.branch),
	}


@frappe.whitelist()
def scan(code: str) -> dict | None:
	"""What was just scanned or typed.

	A hang tag is looked up **first**: it is the common case at a cloth counter,
	and it is not what A3 Retail's `scan` reaches for — that shop scans an IMEI.
	"""
	employee = _me()
	code = (code or "").strip()
	if not code:
		return None

	item = frappe.db.get_value(
		"Item Barcode", {"barcode": code, "parenttype": "Item"}, "parent")

	if not item and frappe.db.exists("Item", code):
		item = code

	if not item:
		item = frappe.db.get_value("Item", {"tex_style_code": code, "disabled": 0}, "name")

	if not item:
		return None

	return _item_for_counter(item, employee.branch)


@frappe.whitelist()
def item_detail(item_code: str) -> dict | None:
	"""One item, priced and counted for this shop."""
	employee = _me()
	require_permission("Item", "read")
	return _item_for_counter(item_code, employee.branch)


@frappe.whitelist()
def stock_elsewhere(item_code: str) -> list[dict]:
	"""'We are out of the L — does Kozhikode have one?'

	Deliberately readable across shops: a customer standing here is worth more
	than a shop's privacy about its shelf.
	"""
	_me()
	require_permission("Item", "read")

	return frappe.db.sql("""
		select w.custom_branch as branch, sum(b.actual_qty) as available
		from `tabBin` b join `tabWarehouse` w on w.name = b.warehouse
		where b.item_code = %(item)s and ifnull(w.custom_branch, '') != ''
		group by w.custom_branch
		having available > 0
		order by available desc
	""", {"item": item_code}, as_dict=True)


@frappe.whitelist()
def recent_invoices(limit: int = 10) -> list[dict]:
	"""This till's last few bills, for a reprint or a look."""
	employee = _me()
	session = _session(required=False)

	filters = {"branch": employee.branch, "docstatus": 1}
	if session:
		filters["tex_pos_opening_entry"] = session.name

	rows = frappe.get_all(
		"Sales Invoice", filters=filters,
		fields=["name", "customer_name", "grand_total", "is_return", "posting_time",
		        "posting_date", "total_qty"],
		order_by="creation desc", limit=cint(limit) or 10,
	)
	for row in rows:
		row["kind"] = "Return" if row.is_return else "Sale"
	return rows


@frappe.whitelist()
def print_url_for(invoice: str, kind: str = "sale") -> str:
	"""ERPNext's own PDF route. There is no second print system here."""
	_me()
	require_permission("Sales Invoice", "read")

	from urllib.parse import urlencode

	formats = {
		"sale": "Tex Sale Receipt (Thermal)",
		"return": "Tex Return Receipt (Thermal)",
		"exchange": "Tex Exchange Slip (Thermal)",
		"invoice": "Tex Tax Invoice",
	}
	return "/api/method/frappe.utils.print_format.download_pdf?" + urlencode({
		"doctype": "Sales Invoice", "name": invoice,
		"format": formats.get(kind, formats["sale"]), "no_letterhead": 1,
	})


# ---------------------------------------------------------------------------
# Billing
# ---------------------------------------------------------------------------
@frappe.whitelist()
def checkout(payload) -> dict:
	"""Take the money and post the bill."""
	employee = _me()
	require_role("Tex Cashier", "Tex Salesperson", "Tex Branch Manager")
	session = _require_session()

	data = parse_payload(payload)
	invoice, cost_center = _build_invoice(data, employee, session, draft=False)
	_split_payments(invoice, data)

	invoice.flags.ignore_permissions = True
	invoice.save(ignore_permissions=True)
	invoice.submit()

	if data.get("held_bill"):
		_release_hold(data["held_bill"], "Recalled")

	return {
		"invoice": invoice.name,
		"grand_total": flt(invoice.grand_total),
		"rounded_total": flt(invoice.rounded_total) or flt(invoice.grand_total),
		"paid_amount": flt(invoice.paid_amount),
		"change": flt(invoice.change_amount),
		"outstanding": flt(invoice.outstanding_amount),
		"print_url": print_url_for(invoice.name, "sale"),
		"invoice_url": print_url_for(invoice.name, "invoice"),
	}


@frappe.whitelist()
def totals(payload) -> dict:
	"""What the cart comes to, without writing anything down.

	The counter screen cannot add this up itself. The GST rate is not a property
	of the shop but of each line — apparel changes slab at a thousand rupees —
	and a bill-level discount is inclusive of that tax, so the split between what
	is taxable and what is tax moves every time a quantity does. Rather than keep
	a second tax engine in the browser and watch the two drift, the bill is built
	in memory and thrown away, and the figures come back from the same code that
	will post it.

	Nothing is saved: no name is taken from the series, and a draft already
	parked for this cart is left exactly as it is.
	"""
	employee = _me()
	require_role("Tex Cashier", "Tex Salesperson", "Tex Branch Manager")
	session = _require_session()

	data = parse_payload(payload)
	data.pop("invoice", None)

	items = data.get("items") or []
	if not items:
		return {"pieces": 0, "before_gst": 0.0, "discount": 0.0, "gst": 0.0,
		        "after_gst": 0.0}

	invoice, _cc = _build_invoice(data, employee, session, draft=True)

	return {
		"pieces": flt(invoice.total_qty),
		# Before GST is what the cart itself adds up to, so the number agrees
		# with the lines above it. Discount and GST are read off the bill.
		"before_gst": flt(invoice.total),
		"discount": flt(invoice.discount_amount),
		"gst": flt(invoice.total_taxes_and_charges),
		"after_gst": flt(invoice.rounded_total) or flt(invoice.grand_total),
	}


@frappe.whitelist()
def save_draft(payload) -> dict:
	"""Park a bill properly — it keeps its number and can be finished later."""
	employee = _me()
	require_role("Tex Cashier", "Tex Salesperson", "Tex Branch Manager")
	session = _require_session()

	data = parse_payload(payload)
	invoice, _cc = _build_invoice(data, employee, session, draft=True)
	invoice.flags.ignore_permissions = True
	invoice.save(ignore_permissions=True)

	# The counter collects the *rounded* total — a bill of 1341.99 is paid as
	# 1342.00 — and `_split_payments` balances against that. Hand back both, or
	# the payment drawer totals to a paisa the server will refuse.
	return {
		"invoice": invoice.name,
		"grand_total": flt(invoice.grand_total),
		"rounded_total": flt(invoice.rounded_total) or flt(invoice.grand_total),
	}


@frappe.whitelist()
def discard_draft(invoice: str) -> dict:
	"""Throw away a parked bill that has come to nothing.

	Opening the payment drawer parks a draft so the bill keeps its number. If the
	cashier then backs out and takes every line off, that draft is left behind —
	and a draft belonging to an open till refuses the day-close, so an abandoned
	one strands the cashier at closing time with a bill they no longer remember.
	The counter screen calls this the moment a bill empties.

	Only ever a draft, only ever this till's: nothing is undone in the books
	because a draft has never posted anything.
	"""
	employee = _me()
	require_role("Tex Cashier", "Tex Salesperson", "Tex Branch Manager")
	session = _require_session()

	doc = frappe.db.get_value(
		"Sales Invoice", invoice,
		["name", "docstatus", "branch", "tex_pos_opening_entry"], as_dict=True)
	if not doc:
		return {"discarded": False}
	if doc.docstatus != 0:
		frappe.throw(_("{0} is already finished — it cannot be thrown away.").format(invoice))
	if doc.branch and doc.branch != employee.branch:
		frappe.throw(_("That bill belongs to another shop."), frappe.PermissionError)
	if doc.tex_pos_opening_entry != session.name:
		frappe.throw(_("That bill was started at another counter."), frappe.PermissionError)

	frappe.delete_doc("Sales Invoice", invoice, ignore_permissions=True, delete_permanently=True)
	return {"discarded": True}


@frappe.whitelist()
def load_invoice(invoice: str) -> dict:
	"""Re-open a draft on the counter screen."""
	employee = _me()
	require_permission("Sales Invoice", "read")

	doc = frappe.get_doc("Sales Invoice", invoice)
	if doc.get("branch") and doc.branch != employee.branch:
		frappe.throw(_("That bill belongs to another shop."), frappe.PermissionError)
	if doc.docstatus != 0:
		frappe.throw(_("{0} is finished — it cannot be edited.").format(doc.name))

	return {
		"invoice": doc.name,
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"items": [{
			"item_code": row.item_code,
			"item_name": row.item_name,
			"qty": flt(row.qty),
			"rate": flt(row.rate),
			"uom": row.uom,
			"conversion_factor": flt(row.conversion_factor) or 1,
			"size": row.get("tex_size"),
			"colour": row.get("tex_colour"),
		} for row in doc.items],
		"discount_percent": flt(doc.additional_discount_percentage),
		"discount_amount": flt(doc.discount_amount),
		"notes": doc.remarks,
	}


# ---------------------------------------------------------------------------
# Holding a cart
# ---------------------------------------------------------------------------
@frappe.whitelist()
def hold(payload) -> dict:
	"""Park a cart for thirty seconds. Posts nothing — see Tex Held Bill."""
	employee = _me()
	session = _require_session()
	data = parse_payload(payload)

	if not (data.get("items") or []):
		frappe.throw(_("There is nothing to hold."))

	doc = frappe.new_doc("Tex Held Bill")
	doc.branch = employee.branch
	doc.pos_profile = session.pos_profile
	doc.pos_opening_entry = session.name
	doc.cashier = employee.name
	doc.customer = data.get("customer")
	doc.mobile_no = data.get("mobile_no")
	doc.note = data.get("note")
	doc.cart = json.dumps(data)
	doc.status = "Held"
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)

	return {"held_bill": doc.name, "lines": doc.item_count}


@frappe.whitelist()
def held_bills() -> list[dict]:
	employee = _me()
	return frappe.get_all(
		"Tex Held Bill",
		filters={"branch": employee.branch, "status": "Held"},
		fields=["name", "customer_name", "mobile_no", "item_count",
		        "estimated_total", "note", "held_at"],
		order_by="held_at desc",
	)


@frappe.whitelist()
def recall(held_bill: str) -> dict:
	"""Put a parked cart back on the screen."""
	employee = _me()
	doc = frappe.get_doc("Tex Held Bill", held_bill)
	if doc.branch != employee.branch:
		frappe.throw(_("That was held at another shop."), frappe.PermissionError)
	if doc.status != "Held":
		frappe.throw(_("This one has already been {0}.").format(doc.status.lower()))

	payload = doc.payload()
	payload["held_bill"] = doc.name
	return payload


@frappe.whitelist()
def discard_hold(held_bill: str) -> dict:
	"""Take a parked cart out of the recall list for good.

	Nothing is undone in the books — a held bill posts nothing. But it is another
	cashier's customer, so it is scoped like every other document here: this shop
	only, by name.
	"""
	employee = _me()

	hold = frappe.db.get_value("Tex Held Bill", held_bill, ["branch", "status"], as_dict=True)
	if not hold:
		return {"held_bill": held_bill, "status": "Discarded"}
	if hold.branch != employee.branch:
		frappe.throw(_("That was held at another shop."), frappe.PermissionError)

	_release_hold(held_bill, "Discarded")
	return {"held_bill": held_bill, "status": "Discarded"}


def _release_hold(held_bill: str, status: str):
	if frappe.db.exists("Tex Held Bill", held_bill):
		frappe.db.set_value("Tex Held Bill", held_bill, "status", status,
		                    update_modified=False)


# ---------------------------------------------------------------------------
# Customers from the floor
# ---------------------------------------------------------------------------
# A salesperson on a tablet builds the basket (see `api/floor.py`); the counter
# calls it up here. The cart that comes back is exactly what a cashier would have
# rung up by hand, so everything after it — totals, GST, payment — is the
# counter's ordinary path.
FLOOR_ORDER = {"Sent to Counter": 0, "Open": 1, "At Counter": 2}


@frappe.whitelist()
def floor_sessions() -> list[dict]:
	"""Every customer still on the floor or at a till in this shop, walking-up first."""
	employee = _me()
	require_role("Tex Cashier", "Tex Branch Manager")
	from a3_tex.a3_tex_retail.doctype.tex_sales_session.tex_sales_session import ACTIVE

	rows = frappe.get_all(
		"Tex Sales Session",
		filters={"branch": employee.branch, "status": ["in", list(ACTIVE)]},
		fields=["name", "token", "status", "customer_name", "mobile_no", "salesperson_name",
		        "item_count", "total_qty", "estimated_total", "opened_at", "sent_at",
		        "picked_at", "picked_by_name", "counter", "notes", "modified"],
		order_by="modified desc", limit=200,
	)
	session = _session(required=False)
	for row in rows:
		row["counter_code"] = (frappe.db.get_value("POS Profile", row.counter, "tex_counter_code")
		                       if row.counter else None)
		row["at_my_till"] = bool(session and row.status == "At Counter"
		                         and row.counter == session.pos_profile)
	rows.sort(key=lambda r: (FLOOR_ORDER.get(r.status, 9), -(r.token or 0)))
	return rows


@frappe.whitelist()
def take_floor_session(sales_session: str) -> dict:
	"""Put a floor customer's basket on this till.

	The till is the signed-in cashier's open session, as always (rule 7). The
	customer is found or made from the mobile number now, so the bill is in their
	name — the floor deliberately makes no Customer for somebody who walks out.
	"""
	employee = _me()
	require_role("Tex Cashier", "Tex Branch Manager")
	session = _require_session()
	from a3_tex.a3_tex_retail.doctype.tex_sales_session.tex_sales_session import (
		ACTIVE, AT_COUNTER, BILLED,
	)

	doc = _floor_doc(sales_session, employee.branch)
	if doc.status == BILLED:
		frappe.throw(_("#{0} was billed on {1}.").format(doc.token, doc.sales_invoice),
		             title=_("Already billed"))
	if doc.status not in ACTIVE:
		frappe.throw(_("#{0} was closed on the floor without a sale. Ask {1} to reopen it.").format(
			doc.token, doc.salesperson_name or _("the salesperson")), title=_("Not open"))
	if (doc.status == AT_COUNTER and doc.counter and doc.counter != session.pos_profile
	        and frappe.db.get_value("POS Opening Entry", doc.pos_opening_entry, "status") == "Open"):
		frappe.throw(_("{0} already has #{1} on the till at {2}. Ask them to put it back first.")
		             .format(doc.picked_by_name or _("Another cashier"), doc.token,
		                     frappe.db.get_value("POS Profile", doc.counter, "tex_counter_code")
		                     or doc.counter), title=_("At another till"))
	if not doc.items:
		frappe.throw(_("Nothing is in #{0}'s basket yet. Ask {1} to add what they picked.").format(
			doc.token, doc.salesperson_name or _("the salesperson")), title=_("Empty basket"))

	doc.ensure_customer()
	doc.status = AT_COUNTER
	doc.picked_at = frappe.utils.now_datetime()
	doc.picked_by = employee.name if frappe.db.exists("Employee", employee.name) else None
	doc.picked_by_name = employee.employee_name
	doc.counter = session.pos_profile
	doc.pos_opening_entry = session.name
	doc.flags.ignore_permissions = True
	doc.save(ignore_permissions=True)

	cart = doc.cart()
	cart["customer_name"] = frappe.db.get_value("Customer", doc.customer, "customer_name") \
		or doc.customer_name
	return cart


@frappe.whitelist()
def release_floor_session(sales_session: str) -> dict:
	"""Take a floor basket off this till without billing it — back to the list."""
	employee = _me()
	from a3_tex.a3_tex_retail.doctype.tex_sales_session.tex_sales_session import AT_COUNTER, SENT

	if not frappe.db.exists("Tex Sales Session", sales_session):
		return {"sales_session": sales_session, "status": None}

	doc = _floor_doc(sales_session, employee.branch)
	if doc.status == AT_COUNTER:
		doc.status = SENT
		doc.picked_at = None
		doc.picked_by = None
		doc.picked_by_name = None
		doc.counter = None
		doc.pos_opening_entry = None
		doc.flags.ignore_permissions = True
		doc.save(ignore_permissions=True)
	return {"sales_session": doc.name, "status": doc.status}


def _floor_doc(name: str, branch: str):
	if not name or not frappe.db.exists("Tex Sales Session", name):
		frappe.throw(_("That floor session is gone — someone may have deleted it."),
		             frappe.DoesNotExistError)
	doc = frappe.get_doc("Tex Sales Session", name)
	if doc.branch != branch:
		frappe.throw(_("That customer is being served at {0}, not here.").format(doc.branch),
		             frappe.PermissionError)
	return doc


def _floor_count(branch: str) -> int:
	from a3_tex.a3_tex_retail.doctype.tex_sales_session.tex_sales_session import ACTIVE

	return frappe.db.count("Tex Sales Session", {"branch": branch, "status": ["in", list(ACTIVE)]})


def _floor_for_bill(name: str | None, branch: str):
	"""The floor session a bill is being rung up for, checked — or nothing.

	A session deleted on the floor while its customer stands at the till is not a
	reason to turn the customer away: the bill goes through, uncredited.
	"""
	if not name:
		return None
	from a3_tex.a3_tex_retail.doctype.tex_sales_session.tex_sales_session import BILLED, CANCELLED

	row = frappe.db.get_value(
		"Tex Sales Session", name,
		["name", "branch", "status", "token", "sales_person", "sales_invoice", "salesperson_name"],
		as_dict=True)
	if not row:
		return None
	if row.branch != branch:
		frappe.throw(_("That floor customer is being served at another shop."),
		             frappe.PermissionError)
	if row.status == BILLED:
		frappe.throw(_("#{0} was already billed on {1}. Clear the bill and start again.").format(
			row.token, row.sales_invoice), title=_("Already billed"))
	if row.status == CANCELLED:
		frappe.throw(_("#{0} was closed on the floor without a sale. Ask {1} to reopen it, "
		               "or clear the bill and ring it up yourself.").format(
			row.token, row.salesperson_name or _("the salesperson")), title=_("Not open"))
	return row


# ---------------------------------------------------------------------------
# Building the invoice
# ---------------------------------------------------------------------------
def _build_invoice(data: dict, employee, session, draft: bool = False):
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		get as setting, max_discount_percent,
	)

	items = data.get("items") or []
	if not items:
		frappe.throw(_("Add something to the bill first."))
	if len(items) > (cint(setting("cart_line_limit", 60)) or 60):
		frappe.throw(_("That is more lines than one bill should carry."))

	profile = _profile(employee.branch)
	counter = frappe.get_cached_doc("POS Profile", session.pos_profile)

	existing = data.get("invoice")
	if existing:
		invoice = frappe.get_doc("Sales Invoice", existing)
		if invoice.docstatus != 0:
			frappe.throw(
				_("{0} is finished — a bill can only be changed while it is a draft.")
				.format(invoice.name), title=_("Not a draft"))
		if invoice.get("branch") and invoice.branch != employee.branch:
			frappe.throw(_("That bill belongs to another shop."), frappe.PermissionError)
		invoice.set("items", [])
		invoice.set("payments", [])
		invoice.set("sales_team", [])
		invoice.additional_discount_percentage = 0
		invoice.discount_amount = 0
	else:
		invoice = frappe.new_doc("Sales Invoice")

	invoice.customer = data.get("customer") or _walk_in()
	invoice.company = counter.company
	invoice.posting_date = nowdate()
	invoice.set_posting_time = 1
	invoice.due_date = nowdate()
	invoice.update_stock = 1
	invoice.set_warehouse = counter.warehouse or profile.get("default_warehouse")
	# A draft that says `is_pos` wants a payment table it does not have yet.
	invoice.is_pos = 0 if draft else 1
	invoice.pos_profile = None if draft else counter.name
	if counter.selling_price_list:
		invoice.selling_price_list = counter.selling_price_list
	if invoice.meta.has_field("branch"):
		invoice.branch = employee.branch

	cost_center = profile.get("sales_cost_center") or profile.get("cost_center") \
		or counter.cost_center

	# A basket built on the floor is the floor salesperson's sale — that is who
	# chose it with the customer, and whose incentive it counts towards. The
	# cashier who took the money is on the bill already as `tex_cashier`.
	floor = _floor_for_bill(data.get("sales_session"), employee.branch)
	if invoice.meta.has_field("tex_sales_session"):
		invoice.tex_sales_session = floor.name if floor else None

	sales_person = (floor and floor.sales_person) or _sales_person(employee.name)
	if sales_person:
		invoice.append("sales_team",
		               {"sales_person": sales_person, "allocated_percentage": 100})

	warehouse = counter.warehouse or profile.get("default_warehouse")
	for row in items:
		_append_line(invoice, row, warehouse, cost_center)

	_apply_bill_discount(invoice, data)

	if data.get("notes"):
		invoice.remarks = str(data["notes"])[:500]

	invoice.set_missing_values()
	_keep_counter_rates(invoice, items)
	# `set_missing_values` re-reads the tax template, so the rate the basket
	# actually carries is applied after it, not before.
	_apply_gst(invoice, employee.branch)
	_check_discount_cap(invoice, max_discount_percent())
	stamp_cost_center(invoice, cost_center)
	_stamp_session(invoice, session, employee, counter)

	return invoice, cost_center


def _append_line(invoice, row: dict, warehouse: str, cost_center: str | None):
	item_code = row.get("item_code")
	if not item_code:
		frappe.throw(_("A line has no item on it."))

	item = frappe.get_cached_value(
		"Item", item_code,
		["is_stock_item", "stock_uom", "has_batch_no", "tex_sold_by", "item_name"],
		as_dict=True)
	if not item:
		frappe.throw(_("There is no item called {0}.").format(item_code))

	qty = flt(row.get("qty")) or 1
	if qty <= 0:
		frappe.throw(_("{0} needs a quantity.").format(item.item_name or item_code))

	line = invoice.append("items", {
		"item_code": item_code,
		"qty": qty,
		"rate": flt(row.get("rate")),
	})

	# Cloth is sold in whatever the counter measured it in — a than bought and a
	# metre sold are the same item at different scales.
	if row.get("uom") and row["uom"] != item.stock_uom:
		line.uom = row["uom"]
		line.conversion_factor = flt(row.get("conversion_factor")) or 1

	if item.is_stock_item:
		line.warehouse = warehouse
	if cost_center:
		line.cost_center = cost_center

	# A dye lot named on the line goes on the line. `use_serial_batch_fields`
	# keeps it there instead of spawning a Serial and Batch Bundle document for
	# every 2.5 metre cut.
	if item.has_batch_no and row.get("batch_no"):
		line.use_serial_batch_fields = 1
		line.batch_no = row["batch_no"]


def _apply_bill_discount(invoice, data: dict):
	"""Money off the whole bill, either way the customer asked for it.

	On the **Grand Total**, so the figure is the one the customer hears. "Two
	hundred off" means the bill falls by exactly two hundred: the discount
	carries its own GST inside it, the way a price on a swing ticket does. Off
	the Net Total instead, ₹200 would take ₹210 off a 5% bill — right in the
	ledger, wrong at the counter, and impossible to explain across a till.

	It is never a cart line. A discount is something the shop gives on the bill,
	not something the customer walks out with, so it belongs in the totals.
	"""
	percent = flt(data.get("discount_percent"))
	amount = flt(data.get("discount_amount"))

	invoice.apply_discount_on = "Grand Total"
	if percent:
		invoice.additional_discount_percentage = percent
		invoice.discount_amount = 0
	elif amount:
		invoice.additional_discount_percentage = 0
		invoice.discount_amount = amount


def _check_discount_cap(invoice, cap: float):
	"""How much came off, against how much this cashier may give.

	Checked on the finished bill rather than on the typed figure, because a
	discount can arrive as a percentage or as an amount and only one of those
	says on its face what share of the bill it is.
	"""
	given = flt(invoice.discount_amount)
	if given <= 0 or has_role("Tex Branch Manager"):
		return

	full = flt(invoice.grand_total) + given
	percent = (given / full * 100) if full else 0
	if percent - cap > 0.005:
		frappe.throw(
			_("{0} off is {1}% of this bill, and you can give {2}% on your own. "
			  "Ask your manager, or take it down to {3}.").format(
				frappe.format_value(given, {"fieldtype": "Currency"}),
				round(percent, 1), cap,
				frappe.format_value(full * cap / 100, {"fieldtype": "Currency"})),
			title=_("Too much off"),
		)


def _keep_counter_rates(invoice, items: list[dict]):
	"""Put the price the counter typed back on the line.

	`set_missing_values` re-prices every line from whichever selling list ERPNext
	resolves for the customer, which quietly throws away a rate the counter has
	just agreed with someone standing in front of them — and would bill at a
	different figure from the one on the screen.
	"""
	changed = False
	for line, row in zip(invoice.get("items") or [], items):
		typed = flt(row.get("rate"))
		if not typed or abs(flt(line.rate) - typed) < 0.005:
			continue
		line.price_list_rate = typed
		line.margin_type = ""
		line.margin_rate_or_amount = 0
		line.discount_percentage = 0
		line.discount_amount = 0
		line.rate = typed
		changed = True

	if not changed:
		return

	# A rate typed at the counter is a price somebody agreed with a customer who
	# is standing there. Validate re-applies pricing rules on the way in, which
	# would move that price again.
	invoice.ignore_pricing_rule = 1
	invoice.calculate_taxes_and_totals()


def _apply_gst(invoice, branch: str):
	"""Put the shop's GST template on the bill and fill its rows.

	The *rate* comes from each line's own Item Tax Template — which is where the
	textile slab lives — so this only decides in-state versus out-of-state.
	india_compliance turns off `add_taxes_from_item_tax_template`, so the rows
	here supply the accounts and the per-line templates supply the rates.
	"""
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	template = _tax_template(invoice, branch)
	if not template or invoice.taxes_and_charges == template:
		return

	invoice.taxes_and_charges = template
	invoice.set("taxes", [])
	for row in get_taxes_and_charges("Sales Taxes and Charges Template", template):
		invoice.append("taxes", row)
	invoice.calculate_taxes_and_totals()


def _tax_template(invoice, branch: str) -> str | None:
	from a3_tex.utils.branch import get_branch_profile_value

	state = get_branch_profile_value(branch, "state_code")
	customer_gstin = None
	if frappe.db.has_column("Customer", "gstin"):
		customer_gstin = frappe.db.get_value("Customer", invoice.customer, "gstin")

	out_of_state = bool(customer_gstin and state
	                    and not str(customer_gstin).startswith(str(state)))
	title = "Output GST Out-state" if out_of_state else "Output GST In-state"

	return frappe.db.get_value(
		"Sales Taxes and Charges Template",
		{"title": title, "company": invoice.company}, "name")


def _stamp_session(invoice, session, employee, counter):
	"""Which till and which day this bill belongs to."""
	if invoice.meta.has_field("tex_pos_opening_entry"):
		invoice.tex_pos_opening_entry = session.name
		invoice.tex_counter = counter.name
		invoice.tex_cashier = employee.name


def _split_payments(invoice, data: dict):
	"""One row per tender.

	Cash carries what was *handed over* so ERPNext can work out the change; a
	card or a UPI transfer carries the exact amount, because there is no change
	from a card. Over-tendering a card would leave a negative outstanding, which
	is a refund nobody agreed to.
	"""
	tenders = data.get("tenders") or []
	if not tenders:
		frappe.throw(_("How is the customer paying?"))

	payable = flt(invoice.rounded_total) or flt(invoice.grand_total)
	non_cash = 0.0

	invoice.set("payments", [])
	for tender in tenders:
		mode = tender.get("mode")
		amount = flt(tender.get("amount"))
		if not mode or amount <= 0:
			continue

		is_cash = frappe.db.get_value("Mode of Payment", mode, "type") == "Cash"
		if not is_cash:
			non_cash += amount

		invoice.append("payments", {"mode_of_payment": mode, "amount": amount})

	if not invoice.payments:
		frappe.throw(_("How is the customer paying?"))

	if non_cash - payable > 0.005:
		frappe.throw(
			_("The card and UPI amounts come to more than the bill. "
			  "There is no change from a card — take the difference in cash instead."),
			title=_("More than the bill"),
		)

	total = sum(flt(row.amount) for row in invoice.payments)
	if payable - total > 0.005:
		# The number the cashier needs is the *shortfall*, and it belongs in the
		# message rather than the title — a title is not always shown, and
		# subtracting two figures under a queue is how the wrong change gets given.
		frappe.throw(
			_("The bill is {0} and {1} has been put in — {2} still to pay.").format(
				frappe.format_value(payable, {"fieldtype": "Currency"}),
				frappe.format_value(total, {"fieldtype": "Currency"}),
				frappe.format_value(payable - total, {"fieldtype": "Currency"})),
			title=_("Not paid in full"),
		)


# ---------------------------------------------------------------------------
# Hook
# ---------------------------------------------------------------------------
def stamp_session(doc, method=None):
	"""Re-assert the till stamp on validate, whatever route made the bill."""
	if not doc.get("is_pos") or doc.get("tex_pos_opening_entry"):
		return

	session = _session(required=False)
	if not session:
		return

	doc.tex_pos_opening_entry = session.name
	doc.tex_counter = session.pos_profile
	employee = frappe.db.get_value(
		"Employee", {"user_id": session.user, "status": "Active"}, "name")
	if employee:
		doc.tex_cashier = employee


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _profile(branch: str) -> dict:
	from a3_tex.utils.branch import get_branch_profile

	profile = get_branch_profile(branch)
	if not profile:
		frappe.throw(
			_("{0} has no shop profile yet, so the counter does not know which shelf "
			  "to sell from. Ask a manager.").format(branch))
	return profile.as_dict()


def _item_for_counter(item_code: str, branch: str) -> dict | None:
	from a3_tex.api.catalogue import _held_by_item, _rates_for, _warehouses
	from a3_tex.setup.tax import slab_warning

	item = frappe.db.get_value(
		"Item", item_code,
		["name as item_code", "item_name", "stock_uom", "item_group", "brand",
		 "tex_item_kind", "tex_sold_by", "tex_size", "tex_colour", "tex_style_code",
		 "tex_mrp", "tex_no_return", "has_batch_no", "variant_of", "has_variants",
		 "image"],
		as_dict=True)
	if not item:
		return None

	if item.has_variants:
		# A style is not sellable; its sizes are. Hand the grid back instead —
		# counted at the shop asked about, which on the floor app is the one
		# chosen at sign-in rather than the employee's home.
		from a3_tex.api.catalogue import build_grid

		return {"kind": "style", "template": item_code, "grid": build_grid(item_code, branch)}

	warehouses = _warehouses(branch)
	item["available"] = _held_by_item([item_code], warehouses).get(item_code, 0)
	item["rate"] = _rates_for([item_code], branch).get(item_code) or flt(item.tex_mrp)
	item["kind"] = "item"
	item["slab_hint"] = slab_warning(item_code, item["rate"])
	if item.has_batch_no:
		item["batches"] = _batches(item_code, warehouses)
	return item


def _batches(item_code: str, warehouses: list[str]) -> list[dict]:
	"""Which dye lots are actually on the shelf, and how much of each.

	Asked of ERPNext's own `get_batch_qty`, never read off the stock ledger. In
	v15 a lot travels in a Serial and Batch Bundle and `Stock Ledger Entry.batch_no`
	is left blank for every receipt made that way — a ledger read found no lots
	at all, so the counter and the floor were never offered one.
	"""
	if not warehouses:
		return []
	from erpnext.stock.doctype.batch.batch import get_batch_qty

	held = {}
	for warehouse in warehouses:
		for row in get_batch_qty(item_code=item_code, warehouse=warehouse) or []:
			if row.get("batch_no"):
				held[row["batch_no"]] = held.get(row["batch_no"], 0) + flt(row.get("qty"))
	return [{"batch_no": batch, "available": qty} for batch, qty in sorted(held.items()) if qty > 0]


def _sales_person(employee: str) -> str | None:
	return frappe.db.get_value("Sales Person", {"employee": employee, "enabled": 1}, "name")


def _walk_in() -> str:
	from a3_tex.api.customer import walk_in

	return walk_in()
