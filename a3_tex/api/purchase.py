# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Buying: ordering, receiving, and the bill.

The document chain is ERPNext's — Purchase Order, then Purchase Receipt, then
Purchase Invoice — and which of them a shop actually uses is a setting, not a
code path. `A3 Tex Settings.purchase_flow` picks the default:

    Order, Receipt then Invoice   the full cycle, and the default
    Receipt then Invoice          goods land before the bill does
    Invoice with Stock            one document, for the market run

One screen serves all three. The browser posts the same payload whichever it is
and never learns which document came out.

**The size run is the point.** A garment order is not twelve lines, it is
"Cotton Kurta, maroon, S/M/L/XL = 2/4/6/4". The browser posts that shape and
`_build_lines` expands it into one document line per SKU, creating any variant
the shop has never bought before. Eighteen pieces, five keystrokes.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, nowdate

from a3_tex.api import parse_payload, require_branch_access, require_permission, require_role
from a3_tex.api.staff import _me

# What a purchase can be, in the order goods travel.
STAGES = ("Purchase Order", "Purchase Receipt", "Purchase Invoice")

FLOW_FIRST_STAGE = {
	"Order, Receipt then Invoice": "Purchase Order",
	"Receipt then Invoice": "Purchase Receipt",
	"Invoice with Stock": "Purchase Invoice",
}


def their_number_field(doctype: str) -> str | None:
	"""Which column holds the supplier's own number for this paperwork.

	The screen asks one question — "their bill number" — and ERPNext answers it
	with two different fields. A Purchase Invoice has `bill_no`; a Purchase
	Receipt has no bill yet, because the paper that travels with goods is the
	supplier's delivery note. A Purchase Order has neither: nothing has been
	sent, so there is no number to carry.

	Ask here rather than assume. Selecting `bill_no` off a receipt is not a
	blank — it is an unknown-column error that takes the whole screen down.
	"""
	meta = frappe.get_meta(doctype)
	for field in ("bill_no", "supplier_delivery_note"):
		if meta.has_field(field):
			return field
	return None


def their_number(doc) -> str | None:
	"""The supplier's own number off a document, whichever field carries it."""
	return doc.get("bill_no") or doc.get("supplier_delivery_note")


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------
@frappe.whitelist()
def bootstrap() -> dict:
	"""What the purchase screen needs to draw itself."""
	employee = _me()
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		default_markup_percent, get as setting, purchase_flow,
	)
	from a3_tex.api.catalogue import masters
	from a3_tex.api.suppliers import categories

	profile = _profile(employee.branch)
	flow = purchase_flow()

	return {
		"branch": employee.branch,
		"company": profile.get("company"),
		"warehouse": profile.get("default_warehouse"),
		"price_list": profile.get("buying_price_list"),
		"flow": flow,
		"first_stage": FLOW_FIRST_STAGE.get(flow, "Purchase Order"),
		"stages": list(STAGES),
		"capture_mrp": bool(cint(setting("capture_mrp_at_purchase", 1))),
		"markup": default_markup_percent(),
		"supplier_categories": categories(),
		"masters": masters(),
		"can_order": _may("Purchase Order"),
		"can_receive": _may("Purchase Receipt"),
		"can_bill": _may("Purchase Invoice"),
	}


@frappe.whitelist()
def list_purchases(stage: str = "", supplier: str = "", status: str = "",
                   query: str = "", page: int = 1, page_size: int = 25) -> dict:
	"""Orders, receipts and bills in one list, newest first.

	Three doctypes merged into one page, so the count has to be asked for
	separately: `len(rows)` would only ever describe what was fetched, and a
	pager built on that number walks off the end of a list it thinks is short.
	"""
	employee = _me()
	page, page_size = max(cint(page), 1), min(cint(page_size) or 25, 100)

	wanted = [stage] if stage in STAGES else list(STAGES)
	rows, total = [], 0
	for doctype in wanted:
		if not frappe.has_permission(doctype, "read"):
			continue

		filters = {"docstatus": ["<", 2], "branch": employee.branch}
		if supplier:
			filters["supplier"] = supplier
		if status:
			filters["status"] = status

		# Which of these three doctypes has which field is not guessable and is
		# not the same for all of them: only Purchase Invoice carries `bill_no`,
		# and Purchase Order carries no `is_return`. Ask the meta rather than
		# assume, or the list dies the day a receipt exists.
		meta = frappe.get_meta(doctype)
		# A receipt keeps the supplier's number as their delivery note, so ask
		# which column carries it rather than looking only for `bill_no` — that
		# left every received delivery showing a dash for paperwork it had.
		reference = their_number_field(doctype)

		# One search box over all three: the document's own number, the supplier's
		# name, and — where there is one — the supplier's bill number, which is
		# what a buyer usually has in their hand.
		or_filters = None
		if (query or "").strip():
			like = f"%{query.strip()}%"
			or_filters = {"name": ["like", like], "supplier_name": ["like", like]}
			if reference:
				or_filters[reference] = ["like", like]

		total += frappe.db.count(doctype, filters) if not or_filters else len(
			frappe.get_all(doctype, filters=filters, or_filters=or_filters,
			               pluck="name", limit=0))

		fields = ["name", "supplier", "supplier_name", "status", "docstatus",
		          "grand_total", "total_qty", "company", "modified"]
		fields.append("transaction_date as doc_date" if doctype == "Purchase Order"
		              else "posting_date as doc_date")
		if meta.has_field("is_return"):
			fields.append("is_return")
		if reference:
			fields.append(f"{reference} as bill_no")
		# Their bill has a date of its own, which is not the day the shop
		# entered it. Only an invoice carries one.
		if meta.has_field("bill_date"):
			fields.append("bill_date")

		# Enough from each doctype that the merged slice for this page is
		# certainly complete: anything in the global first N is in some
		# doctype's first N.
		for row in frappe.get_all(doctype, filters=filters, or_filters=or_filters,
		                          fields=fields, order_by="modified desc",
		                          limit=page * page_size):
			row["doctype"] = doctype
			row["kind"] = {"Purchase Order": "Order", "Purchase Receipt": "Receipt",
			               "Purchase Invoice": "Bill"}[doctype]
			if row.get("is_return"):
				row["kind"] = "Return"
			rows.append(row)

	rows.sort(key=lambda row: str(row.get("modified")), reverse=True)
	start = (page - 1) * page_size
	page_rows = rows[start:start + page_size]
	_attach_supplier(page_rows)

	return {
		"rows": page_rows,
		"total": total,
		"page": page,
		"pages": max(1, -(-total // page_size)),
	}


def _attach_supplier(rows: list[dict]):
	"""Their number, and whether the shop buys from them on terms.

	One query for the page rather than a join per doctype, because the list is
	three doctypes stitched together and only the slice being shown needs it.
	"""
	names = {row.get("supplier") for row in rows if row.get("supplier")}
	if not names:
		return

	fields = ["name", "tex_credit_days"]
	if frappe.db.has_column("Supplier", "mobile_no"):
		fields.append("mobile_no")

	known = {row.name: row for row in frappe.get_all(
		"Supplier", filters={"name": ["in", list(names)]}, fields=fields)}

	for row in rows:
		supplier = known.get(row.get("supplier"))
		days = cint(supplier.get("tex_credit_days")) if supplier else 0
		row["mobile_no"] = supplier.get("mobile_no") if supplier else None
		row["credit_days"] = days
		# Nothing owed after the goods is a cash purchase, whatever the paperwork
		# is called.
		row["terms"] = f"Credit · {days} days" if days else "Cash"


@frappe.whitelist()
def open_purchase(doctype: str, name: str) -> dict:
	"""One purchase, in the shape the screen edits."""
	doc = _open_purchase(doctype, name)

	return {
		"doctype": doctype,
		"name": doc.name,
		"supplier": doc.supplier,
		"supplier_name": doc.supplier_name,
		"bill_no": their_number(doc),
		"bill_date": str(doc.get("bill_date") or "") or None,
		"date": str(doc.get("posting_date") or doc.get("transaction_date")),
		"status": doc.status,
		"docstatus": doc.docstatus,
		"warehouse": doc.get("set_warehouse"),
		"items": [{
			"row": row.name,
			"item_code": row.item_code,
			"item_name": row.item_name,
			"size": row.get("tex_size"),
			"colour": row.get("tex_colour"),
			"qty": flt(row.qty),
			"uom": row.uom,
			"conversion_factor": flt(row.conversion_factor) or 1,
			"rate": flt(row.rate),
			"amount": flt(row.amount),
			"mrp": flt(row.get("tex_mrp")),
			"selling_rate": flt(row.get("tex_selling_rate")),
		} for row in doc.items],
		"totals": {
			"net": flt(doc.net_total),
			"tax": flt(doc.get("total_taxes_and_charges")),
			"grand": flt(doc.grand_total),
			"qty": flt(doc.total_qty),
		},
		"next": _next_stage(doc),
	}


@frappe.whitelist()
def suggest_selling_rate(item_code: str, purchase_rate: float, mrp: float = 0) -> dict:
	"""What to sell it at, and a warning if that lands on the GST boundary."""
	_me()
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		default_markup_percent,
	)
	from a3_tex.setup.tax import slab_warning

	cost = flt(purchase_rate)
	suggested = flt(mrp) or round(cost * (1 + default_markup_percent() / 100), 0)

	return {
		"item_code": item_code,
		"suggested": suggested,
		"markup": default_markup_percent(),
		"margin_percent": round((suggested - cost) / suggested * 100, 1) if suggested else 0,
		"slab_hint": slab_warning(item_code, suggested),
	}


@frappe.whitelist()
def print_url(doctype: str, name: str, kind: str = "grn") -> str:
	_open_purchase(doctype, name)
	from urllib.parse import urlencode

	formats = {
		"grn": "Tex Goods Receipt Note" if doctype == "Purchase Receipt"
		       else "Tex Purchase Receipt (Bill)",
		"order": "Tex Purchase Order",
		"debit": "Tex Debit Note",
	}
	return "/api/method/frappe.utils.print_format.download_pdf?" + urlencode({
		"doctype": doctype, "name": name,
		"format": formats.get(kind, formats["grn"]), "no_letterhead": 1,
	})


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
@frappe.whitelist()
def parse_upload(text: str) -> dict:
	"""Turn a pasted block of lines into grid rows the screen can edit.

	A buyer with the mill's list in a spreadsheet should be able to paste it in
	rather than type every line. One row per line, tab- or comma-separated:

	    item[, colour, size, qty, cost, mrp, sells at]

	`item` is a style code, an item code, or a name. A style needs a colour and
	size to land on a real SKU; a flat item ignores both. Anything that cannot be
	matched is returned as a numbered complaint rather than dropped silently —
	the buyer sees exactly which line to fix.
	"""
	from a3_tex.api.catalogue import SIZE_ATTRIBUTE, COLOUR_ATTRIBUTE

	employee = _me()
	require_permission("Item", "read")

	rows, errors = [], []
	for number, raw in enumerate((text or "").splitlines(), start=1):
		line = raw.strip()
		if not line:
			continue
		# Tab first (a spreadsheet paste), else comma.
		parts = [c.strip() for c in (line.split("\t") if "\t" in line else line.split(","))]
		token = parts[0] if parts else ""
		if not token or token.lower() in ("item", "style", "name"):
			continue        # a header row the buyer left in

		colour = parts[1] if len(parts) > 1 else ""
		size = parts[2] if len(parts) > 2 else ""
		qty = _num(parts[3]) if len(parts) > 3 else 0
		cost = _num(parts[4]) if len(parts) > 4 else 0
		mrp = _num(parts[5]) if len(parts) > 5 else 0
		sells = _num(parts[6]) if len(parts) > 6 else 0

		item = _resolve_token(token)
		if not item:
			errors.append(_("Line {0}: no item matches “{1}”.").format(number, token))
			continue

		base = {"rate": cost, "mrp": mrp, "selling_rate": sells or mrp,
		        "qty": qty or (0 if item["has_variants"] else 1)}

		if item["has_variants"]:
			axes = _template_axes(item["name"])
			sizes = axes.get(SIZE_ATTRIBUTE, [])
			colours = axes.get(COLOUR_ATTRIBUTE, [])
			chosen_colour = _match_axis(colour, colours)
			chosen_size = _match_axis(size, sizes)
			if colour and not chosen_colour:
				errors.append(_("Line {0}: {1} has no colour “{2}”.").format(
					number, item["item_name"], colour))
				continue
			if size and not chosen_size:
				errors.append(_("Line {0}: {1} has no size “{2}”.").format(
					number, item["item_name"], size))
				continue
			rows.append({**base, "is_style": True, "template": item["name"],
			             "item_name": item["item_name"], "colour": chosen_colour or "",
			             "size": chosen_size or "", "sizes": sizes, "colours": colours,
			             "uom": item["stock_uom"]})
		else:
			rows.append({**base, "is_style": False, "item_code": item["name"],
			             "item_name": item["item_name"], "uom": item["stock_uom"],
			             "conversion_factor": 1})

	return {"rows": rows, "errors": errors}


def _num(value) -> float:
	try:
		return flt(str(value).replace(",", "").replace("\u20b9", "").strip())
	except Exception:
		return 0.0


def _resolve_token(token: str) -> dict | None:
	"""A pasted item name to a real Item — code, style code, then name."""
	fields = ["name", "item_name", "has_variants", "stock_uom", "variant_of"]
	row = frappe.db.get_value("Item", token, fields, as_dict=True)
	if not row:
		row = frappe.db.get_value("Item", {"tex_style_code": token, "disabled": 0},
		                          fields, as_dict=True)
	if not row:
		hit = frappe.get_all("Item", filters={"item_name": token, "disabled": 0},
		                     fields=fields, limit=2)
		row = hit[0] if len(hit) == 1 else None
	# A variant pasted directly is taken as its own flat line — the buyer named
	# the exact SKU, so honour it rather than second-guessing the style.
	return row


def _template_axes(template: str) -> dict:
	from a3_tex.api.catalogue import _axes
	return _axes(template)


def _match_axis(value: str, allowed: list) -> str | None:
	"""A pasted colour or size against the style's own axis, case-insensitively."""
	value = (value or "").strip()
	if not value:
		return None
	for candidate in allowed:
		if candidate.lower() == value.lower():
			return candidate
	return None


@frappe.whitelist()
def totals(payload) -> dict:
	"""What this delivery comes to, without writing anything down.

	The same problem the counter has, from the other side: GST lives on each
	line's own tax template — apparel changes slab at a thousand rupees — and a
	bill discount is inclusive of that tax, so nothing here can be added up in
	the browser without a second tax engine that would drift from the one that
	posts. The document is built in memory and thrown away.

	Nothing is saved: no number is taken from the series, and a draft already
	started for this delivery is left exactly as it is.
	"""
	employee = _me()
	require_role("Tex Purchase Officer", "Tex Branch Manager", "Tex Store Keeper")

	data = parse_payload(payload)
	data.pop("name", None)

	if not (data.get("rows") or []) or not data.get("supplier"):
		return {"pieces": 0, "before_gst": 0.0, "discount": 0.0, "gst": 0.0,
		        "after_gst": 0.0}

	doc = _build(_stage_for(data), data, employee)
	# `_build` stops short of the arithmetic: `save_purchase` gets it for free
	# from `save()`. A preview never saves, so it has to ask.
	doc.calculate_taxes_and_totals()

	return {
		"pieces": flt(doc.total_qty),
		# Before GST is what the lines above add up to, so the figure agrees
		# with the cards the buyer is reading.
		"before_gst": flt(doc.total),
		"discount": flt(doc.discount_amount),
		"gst": flt(doc.total_taxes_and_charges),
		"after_gst": flt(doc.rounded_total) or flt(doc.grand_total),
	}


@frappe.whitelist()
def save_purchase(payload) -> dict:
	"""Draft a purchase in whichever shape the shop's flow says."""
	employee = _me()
	require_role("Tex Purchase Officer", "Tex Branch Manager", "Tex Store Keeper")
	data = parse_payload(payload)

	doctype = _stage_for(data)
	require_permission(doctype, "create")

	doc = _build(doctype, data, employee)
	doc.flags.ignore_permissions = True
	doc.save(ignore_permissions=True)

	return {"doctype": doctype, "name": doc.name, "grand_total": flt(doc.grand_total),
	        "lines": len(doc.items), "qty": flt(doc.total_qty)}


@frappe.whitelist()
def submit_purchase(doctype: str, name: str, print_labels: int = 1) -> dict:
	"""Post it, publish the retail prices, and offer the paperwork."""
	doc = _open_purchase(doctype, name)
	require_permission(doctype, "submit")

	if doc.docstatus == 0:
		doc.flags.ignore_permissions = True
		doc.submit()

	published = _publish_prices(doc)
	out = {
		"doctype": doctype, "name": doc.name,
		"grand_total": flt(doc.grand_total),
		"prices_published": published,
		"next": _next_stage(doc),
	}

	# Labels only where goods actually arrived.
	if doctype in ("Purchase Receipt", "Purchase Invoice") and cint(print_labels):
		if doctype == "Purchase Invoice" and not cint(doc.get("update_stock")):
			pass
		else:
			from a3_tex.api.labels import label_url

			out["labels"] = label_url(doctype, doc.name)
			out["grn_url"] = print_url(doctype, doc.name, "grn")

	return out


@frappe.whitelist()
def make_receipt_from_order(purchase_order: str) -> dict:
	"""Goods have arrived against an order."""
	_open_purchase("Purchase Order", purchase_order)
	require_permission("Purchase Receipt", "create")

	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt

	doc = make_purchase_receipt(purchase_order)
	doc.flags.ignore_permissions = True
	doc.save(ignore_permissions=True)
	return {"doctype": "Purchase Receipt", "name": doc.name}


@frappe.whitelist()
def make_invoice_from_receipt(purchase_receipt: str, bill_no: str = "",
                              bill_date: str = "") -> dict:
	"""The supplier's bill, against goods already received."""
	_open_purchase("Purchase Receipt", purchase_receipt)
	require_permission("Purchase Invoice", "create")

	from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_invoice

	doc = make_purchase_invoice(purchase_receipt)
	if bill_no:
		doc.bill_no = bill_no
	if bill_date:
		doc.bill_date = bill_date
	doc.flags.ignore_permissions = True
	doc.save(ignore_permissions=True)
	return {"doctype": "Purchase Invoice", "name": doc.name}


@frappe.whitelist()
def apply_landed_cost(payload) -> dict:
	"""Freight and cartage onto the cost of the goods.

	A Landed Cost Voucher, never a hand-edited valuation: the whole point is
	that ERPNext re-values the receipt and every stock entry that followed it.
	"""
	_me()
	require_role("Tex Purchase Officer", "Tex Branch Manager")
	require_permission("Landed Cost Voucher", "create")

	data = parse_payload(payload)
	receipts = data.get("receipts") or []
	charges = data.get("charges") or []
	if not (receipts and charges):
		frappe.throw(_("Name the receipt and what the extra cost was."))

	voucher = frappe.new_doc("Landed Cost Voucher")
	voucher.company = _open_purchase("Purchase Receipt", receipts[0]).company
	voucher.distribute_charges_based_on = data.get("basis") or "Amount"

	for name in receipts:
		receipt = _open_purchase("Purchase Receipt", name)
		voucher.append("purchase_receipts", {
			"receipt_document_type": "Purchase Receipt",
			"receipt_document": receipt.name,
			"supplier": receipt.supplier,
			"grand_total": flt(receipt.grand_total),
		})

	for charge in charges:
		voucher.append("taxes", {
			"expense_account": charge.get("account"),
			"description": charge.get("description") or _("Freight"),
			"amount": flt(charge.get("amount")),
		})

	voucher.set_applicable_charges_for_item()
	voucher.flags.ignore_permissions = True
	voucher.insert(ignore_permissions=True)
	voucher.submit()
	return {"voucher": voucher.name, "total": flt(voucher.total_taxes_and_charges)}


# ---------------------------------------------------------------------------
# Building
# ---------------------------------------------------------------------------
def _build(doctype: str, data: dict, employee):
	profile = _profile(employee.branch)

	existing = data.get("name")
	if existing:
		doc = _open_purchase(doctype, existing)
		if doc.docstatus != 0:
			frappe.throw(_("{0} is finished — it cannot be changed.").format(doc.name))
		doc.set("items", [])
	else:
		doc = frappe.new_doc(doctype)

	supplier = data.get("supplier")
	if not supplier:
		frappe.throw(_("Who is this being bought from?"))
	doc.supplier = supplier
	doc.company = profile.get("company")

	if doctype == "Purchase Order":
		doc.transaction_date = data.get("date") or nowdate()
		doc.schedule_date = data.get("expected_by") or data.get("date") or nowdate()
	else:
		doc.posting_date = data.get("date") or nowdate()
		doc.set_posting_time = 1
		# On a receipt this used to set `bill_no`, which that doctype does not
		# have — Frappe drops an unknown attribute on save without a word, so
		# the number the buyer copied off the docket vanished.
		field = their_number_field(doctype)
		if field:
			doc.set(field, data.get("bill_no"))
		if doc.meta.has_field("bill_date"):
			doc.bill_date = data.get("bill_date")

	if doctype == "Purchase Invoice":
		# Goods and bill together is the whole reason this shape exists.
		doc.update_stock = 1 if data.get("with_stock", True) else 0

	warehouse = data.get("warehouse") or profile.get("default_warehouse")
	if doc.meta.has_field("set_warehouse"):
		doc.set_warehouse = warehouse
	if doc.meta.has_field("branch"):
		doc.branch = employee.branch
	if profile.get("buying_price_list") and doc.meta.has_field("buying_price_list"):
		doc.buying_price_list = profile.get("buying_price_list")

	_build_lines(doc, data.get("rows") or [], warehouse,
	             profile.get("cost_center"), doctype)

	if not doc.items:
		frappe.throw(_("Nothing has been put on this purchase yet."))

	_apply_bill_discount(doc, data)
	doc.set_missing_values()
	_keep_typed_rates(doc, data.get("rows") or [])
	# `set_missing_values` re-reads the tax template, so the shop's own input GST
	# is applied after it and not before.
	_apply_gst(doc, employee.branch)

	from a3_tex.api import stamp_cost_center

	stamp_cost_center(doc, profile.get("cost_center"))
	return doc


def _apply_gst(doc, branch: str):
	"""Put the shop's input GST template on the purchase and fill its rows.

	The mirror of what the counter does on the way out. `setup/tax.py` seeds
	"Input GST In-state" and "Input GST Out-state" for exactly this, and until
	now nothing reached for them: every purchase posted with no tax rows at all,
	which is not a rounding difference — it is the whole input credit on a
	registered mill's bill going unrecorded.

	The *rate* comes from each line's own Item Tax Template, which is where the
	textile slab lives, so this only decides in-state against out-of-state.
	"""
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	template = _tax_template(doc, branch)
	if not template or doc.get("taxes_and_charges") == template:
		return

	doc.taxes_and_charges = template
	doc.set("taxes", [])
	for row in get_taxes_and_charges("Purchase Taxes and Charges Template", template):
		doc.append("taxes", row)
	doc.calculate_taxes_and_totals()


def _tax_template(doc, branch: str) -> str | None:
	"""In-state or out-of-state, read off the supplier's own GSTIN.

	An unregistered supplier charges no GST, so there is nothing to claim back
	and no template belongs on the bill.
	"""
	from a3_tex.utils.branch import get_branch_profile_value

	gstin = (frappe.db.get_value("Supplier", doc.supplier, "gstin")
	         if frappe.db.has_column("Supplier", "gstin") else None)
	if not gstin:
		return None

	state = get_branch_profile_value(branch, "state_code")
	out_of_state = bool(state and not str(gstin).startswith(str(state)))
	title = "Input GST Out-state" if out_of_state else "Input GST In-state"

	return frappe.db.get_value(
		"Purchase Taxes and Charges Template",
		{"title": title, "company": doc.company}, "name")


def _apply_bill_discount(doc, data: dict):
	"""The trade discount off the bottom of the supplier's bill.

	On the **Grand Total**, so the figure matches the one printed on their
	paperwork: a mill that writes "less 2,000" has taken 2,000 off what is owed,
	tax and all. Off the Net Total instead, ERPNext would put the GST back on
	top and the bill would not tie out against the paper in the buyer's hand.

	No cap here, unlike the counter's. A discount a cashier gives is the shop's
	own margin walking out of the door; one a supplier gives is theirs.
	"""
	percent = flt(data.get("discount_percent"))
	amount = flt(data.get("discount_amount"))

	# Always set, never only when there is one: a draft being re-saved without a
	# discount is a discount taken back off, and leaving the old figure standing
	# would bill it again.
	doc.apply_discount_on = "Grand Total"
	doc.additional_discount_percentage = percent
	doc.discount_amount = 0 if percent else amount


def _build_lines(doc, rows: list[dict], warehouse: str, cost_center: str | None,
                 doctype: str):
	"""Expand the size run into one document line per SKU.

	A row is either a plain line — fabric, a made-up, an accessory — or a style
	with a `run` of size-to-quantity. The run is what makes garment buying
	bearable: five numbers across a size row instead of five lines typed out.
	"""
	from a3_tex.api.catalogue import resolve_variant

	for row in rows:
		run = row.get("run") or {}
		if run:
			template = row.get("template") or row.get("item_code")
			colour = row.get("colour")
			for size, qty in run.items():
				qty = flt(qty)
				if qty <= 0:
					continue

				attributes = {}
				if size:
					attributes["Tex Size"] = size
				if colour:
					attributes["Tex Colour"] = colour

				resolved = resolve_variant(template, attributes, create=1)
				if not resolved.get("item_code"):
					frappe.throw(
						_("{0} in {1} could not be made. Check the style's sizes and "
						  "colours.").format(size or colour, template))

				_append(doc, {**row, "item_code": resolved["item_code"], "qty": qty},
				        warehouse, cost_center, doctype)
			continue

		if flt(row.get("qty")) > 0:
			_append(doc, row, warehouse, cost_center, doctype)


def _append(doc, row: dict, warehouse: str, cost_center: str | None, doctype: str):
	item_code = row.get("item_code")
	if not item_code:
		frappe.throw(_("A line has no item on it."))

	item = frappe.get_cached_value(
		"Item", item_code, ["stock_uom", "has_batch_no", "item_name"], as_dict=True)
	if not item:
		frappe.throw(_("There is no item called {0}.").format(item_code))

	line = doc.append("items", {
		"item_code": item_code,
		"qty": flt(row.get("qty")),
		"rate": flt(row.get("rate")),
	})

	# Cloth is bought by the than and kept by the metre.
	if row.get("uom") and row["uom"] != item.stock_uom:
		line.uom = row["uom"]
		line.conversion_factor = flt(row.get("conversion_factor")) or 1

	if doc.meta.has_field("set_warehouse") and line.meta.has_field("warehouse"):
		line.warehouse = warehouse
	if cost_center and line.meta.has_field("cost_center"):
		line.cost_center = cost_center
	if flt(row.get("discount_percent")):
		line.discount_percentage = flt(row["discount_percent"])

	# The retail price, decided while the goods are being counted in — which is
	# when a cloth shop actually decides it.
	if line.meta.has_field("tex_mrp"):
		line.tex_mrp = flt(row.get("mrp"))
		line.tex_selling_rate = flt(row.get("selling_rate"))
		# The margin is filled by `overrides/buying.set_margins` on validate, so a
		# receipt mapped from an order carries it too.

	if item.has_batch_no and row.get("batch_no") and line.meta.has_field("batch_no"):
		line.use_serial_batch_fields = 1
		line.batch_no = row["batch_no"]


def _keep_typed_rates(doc, rows: list[dict]):
	"""The rate on the supplier's bill wins over the last one they charged.

	`set_missing_values` fills a rate from `last_purchase_rate` or a buying price
	list, which quietly rewrites the figure somebody is copying off a piece of
	paper in front of them.
	"""
	typed = []
	for row in rows:
		run = row.get("run") or {}
		count = len([q for q in run.values() if flt(q) > 0]) if run else 1
		typed.extend([flt(row.get("rate"))] * count)

	changed = False
	for line, rate in zip(doc.items, typed):
		if not rate or abs(flt(line.rate) - rate) < 0.005:
			continue
		line.price_list_rate = rate
		line.discount_percentage = 0
		line.discount_amount = 0
		line.margin_type = ""
		line.margin_rate_or_amount = 0
		line.rate = rate
		changed = True

	if changed:
		doc.ignore_pricing_rule = 1
		doc.calculate_taxes_and_totals()


def _publish_prices(doc) -> int:
	"""Put the retail price on the shelf, the moment the goods land.

	A new `Item Price` row per date rather than an overwrite, so the Purchase
	Register can still say what a thing used to sell for.
	"""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		get as setting,
	)

	if not cint(setting("capture_mrp_at_purchase", 1)):
		return 0
	if doc.doctype == "Purchase Order":
		return 0

	from a3_tex.utils.branch import get_branch_profile_value

	price_list = (get_branch_profile_value(doc.get("branch"), "default_price_list")
	              or setting("default_price_list"))
	if not price_list:
		return 0

	published = 0
	valid_from = doc.get("posting_date") or nowdate()

	for row in doc.items:
		selling = flt(row.get("tex_selling_rate"))
		mrp = flt(row.get("tex_mrp"))

		if mrp and frappe.db.has_column("Item", "tex_mrp"):
			frappe.db.set_value("Item", row.item_code, "tex_mrp", mrp, update_modified=False)

		if not selling:
			continue

		existing = frappe.db.get_value(
			"Item Price",
			{"item_code": row.item_code, "price_list": price_list, "valid_from": valid_from},
			"name")
		if existing:
			frappe.db.set_value("Item Price", existing, "price_list_rate", selling)
		else:
			price = frappe.new_doc("Item Price")
			price.item_code = row.item_code
			price.price_list = price_list
			price.price_list_rate = selling
			price.valid_from = valid_from
			if row.get("uom"):
				price.uom = row.uom
			price.flags.ignore_permissions = True
			price.insert(ignore_permissions=True)
		published += 1

	return published


# ---------------------------------------------------------------------------
# Guards and helpers
# ---------------------------------------------------------------------------
def _open_purchase(doctype: str, name: str):
	"""The audit's guard for anything that names a purchase document."""
	_me()
	if doctype not in STAGES:
		frappe.throw(_("That is not a purchase document."))

	require_permission(doctype, "read")
	doc = frappe.get_doc(doctype, name)
	require_branch_access(doc.get("branch"))
	return doc


def _stage_for(data: dict) -> str:
	"""Which document this shop makes first, unless the screen asked otherwise."""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import purchase_flow

	asked = data.get("doctype")
	if asked in STAGES:
		return asked
	return FLOW_FIRST_STAGE.get(purchase_flow(), "Purchase Order")


def _next_stage(doc) -> dict | None:
	"""What normally happens to this document next."""
	if doc.docstatus != 1:
		return None

	if doc.doctype == "Purchase Order" and doc.status not in ("Completed", "Closed"):
		return {"action": "receive", "label": _("Goods arrived"),
		        "doctype": "Purchase Receipt"}
	if doc.doctype == "Purchase Receipt" and not doc.get("is_return"):
		billed = flt(doc.get("per_billed"))
		if billed < 99.99:
			return {"action": "bill", "label": _("Supplier's bill"),
			        "doctype": "Purchase Invoice"}
	return None


def _may(doctype: str) -> bool:
	return bool(frappe.has_permission(doctype, "create"))


def _profile(branch: str) -> dict:
	from a3_tex.utils.branch import get_branch_profile

	profile = get_branch_profile(branch)
	if not profile:
		frappe.throw(
			_("{0} has no shop profile yet, so there is nowhere to receive goods "
			  "into. Ask a manager.").format(branch))
	return profile.as_dict()
