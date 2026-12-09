# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Sending goods back to a supplier, and the debit note that follows.

Four shapes, and which one applies is decided by what already exists rather than
by asking the buyer to know:

    billed, stock came in on the bill    one return Purchase Invoice
    received, not yet billed             one return Purchase Receipt
    received and billed separately       a return Receipt *and* a return Invoice
    rate difference                      a return Invoice with no stock movement

Every one of them is built by `make_return_doc` and then trimmed. Over-return is
not our validation to write: `validate_returned_items` already nets off what has
gone back before. `Tex Purchase Return` records the reason and the photograph and
names whichever documents came out.
"""

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from a3_tex.api import parse_payload, require_permission, require_role
from a3_tex.api.purchase import _open_purchase, their_number, their_number_field
from a3_tex.api.staff import _me

RATE_DIFFERENCE = "Rate Difference"


# ---------------------------------------------------------------------------
# Finding what to send back
# ---------------------------------------------------------------------------
@frappe.whitelist()
def searchable_purchases(supplier: str = "", query: str = "", days: int = 180,
                         limit: int = 20) -> list[dict]:
	"""The supplier's documents this could come off."""
	employee = _me()
	from frappe.utils import add_days

	rows = []
	for doctype in ("Purchase Invoice", "Purchase Receipt"):
		if not frappe.has_permission(doctype, "read"):
			continue

		filters = {
			"docstatus": 1, "is_return": 0, "branch": employee.branch,
			"posting_date": [">=", add_days(nowdate(), -int(days))],
		}
		if supplier:
			filters["supplier"] = supplier
		if query:
			filters["name"] = ["like", f"%{query}%"]

		# A receipt has no `bill_no`, and selecting it anyway is not a blank —
		# it is an unknown-column error, so this screen died as soon as the shop
		# had received anything. Ask which field carries the supplier's number.
		fields = ["name", "supplier", "supplier_name", "posting_date",
		          "grand_total", "total_qty"]
		field = their_number_field(doctype)
		if field:
			fields.append(f"{field} as bill_no")

		for row in frappe.get_all(
			doctype, filters=filters, fields=fields,
			order_by="posting_date desc", limit=int(limit)):
			row["doctype"] = doctype
			rows.append(row)

	rows.sort(key=lambda row: str(row["posting_date"]), reverse=True)
	return rows[:int(limit)]


@frappe.whitelist()
def returnable_lines(doctype: str, name: str) -> dict:
	"""Every line with its ceiling, so the buyer sees the limit before typing."""
	doc = _open_purchase(doctype, name)
	if doc.get("is_return"):
		frappe.throw(_("{0} is itself a return.").format(name))

	from erpnext.controllers.sales_and_purchase_return import get_returned_qty_map_for_row

	lines = []
	for row in doc.items:
		returned = get_returned_qty_map_for_row(doc.name, doc.supplier, row.name, doctype)
		already = abs(flt(returned.get("qty")))
		lines.append({
			"row": row.name,
			"item_code": row.item_code,
			"item_name": row.item_name,
			"size": row.get("tex_size"),
			"colour": row.get("tex_colour"),
			"warehouse": row.get("warehouse"),
			"batch_no": row.get("batch_no"),
			"uom": row.uom,
			"conversion_factor": flt(row.conversion_factor) or 1,
			"rate": flt(row.rate),
			"original_qty": flt(row.qty),
			"already_returned": already,
			"returnable": flt(row.qty) - already,
			"item_tax_template": row.get("item_tax_template"),
		})

	return {
		"doctype": doctype,
		"name": doc.name,
		"supplier": doc.supplier,
		"supplier_name": doc.supplier_name,
		"bill_no": their_number(doc),
		"posting_date": str(doc.posting_date),
		"updates_stock": bool(doc.get("update_stock")) if doctype == "Purchase Invoice" else True,
		"lines": lines,
		"shapes": _shapes_for(doc),
		"window": _window(doc),
	}


@frappe.whitelist()
def reasons() -> list[str]:
	_me()
	field = frappe.get_meta("Tex Purchase Return").get_field("reason")
	return [option for option in (field.options or "").split("\n") if option]


@frappe.whitelist()
def list_returns(supplier: str = "", reason: str = "", page: int = 1,
                 page_size: int = 25) -> dict:
	employee = _me()
	require_permission("Tex Purchase Return", "read")

	page, page_size = max(int(page), 1), min(int(page_size) or 25, 100)
	filters = {"branch": employee.branch, "docstatus": ["<", 2]}
	if supplier:
		filters["supplier"] = supplier
	if reason:
		filters["reason"] = reason

	rows = frappe.get_all(
		"Tex Purchase Return", filters=filters,
		fields=["name", "supplier_name", "return_against", "reason", "posting_date",
		        "total_qty", "grand_total", "status", "debit_note", "return_receipt"],
		order_by="creation desc",
		start=(page - 1) * page_size, page_length=page_size)

	total = frappe.db.count("Tex Purchase Return", filters)
	return {"rows": rows, "total": total, "page": page,
	        "pages": max(1, -(-total // page_size))}


# ---------------------------------------------------------------------------
# Sending it back
# ---------------------------------------------------------------------------
@frappe.whitelist()
def save_return(payload) -> dict:
	"""Draft the record. Nothing is posted until it is submitted."""
	employee = _me()
	require_role("Tex Purchase Officer", "Tex Branch Manager", "Tex Store Keeper")
	require_permission("Tex Purchase Return", "create")

	data = parse_payload(payload)
	source = _open_purchase(data.get("against_doctype"), data.get("against"))
	available = {row["row"]: row for row in returnable_lines(
		source.doctype, source.name)["lines"]}

	doc = frappe.new_doc("Tex Purchase Return")
	doc.return_against_doctype = source.doctype
	doc.return_against = source.name
	doc.branch = employee.branch
	doc.reason = data.get("reason")
	doc.remarks = data.get("remarks")
	doc.transporter = data.get("transporter")
	doc.lr_number = data.get("lr_number")
	doc.supplier_credit_note = data.get("supplier_credit_note")

	for asked in data.get("lines") or []:
		line = available.get(asked.get("row"))
		if not line or flt(asked.get("qty")) <= 0:
			continue

		doc.append("items", {
			"item_code": line["item_code"],
			"item_name": line["item_name"],
			"tex_size": line["size"],
			"tex_colour": line["colour"],
			"warehouse": asked.get("warehouse") or line["warehouse"],
			"batch_no": line["batch_no"],
			"original_qty": line["original_qty"],
			"already_returned_qty": line["already_returned"],
			"qty": flt(asked.get("qty")),
			"uom": line["uom"],
			"conversion_factor": line["conversion_factor"],
			# A rate difference goes back at the *difference*, not the full rate.
			"rate": flt(asked.get("rate")) if doc.reason == RATE_DIFFERENCE
			        else line["rate"],
			"item_tax_template": line["item_tax_template"],
			"original_row_name": line["row"],
			"line_reason": asked.get("line_reason"),
		})

	if not doc.items:
		frappe.throw(_("Pick what is going back."))

	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return {"name": doc.name, "lines": len(doc.items), "total": flt(doc.grand_total)}


@frappe.whitelist()
def submit_return(name: str) -> dict:
	"""Post it: the goods leave, the money comes off, and both are named here."""
	employee = _me()
	require_role("Tex Purchase Officer", "Tex Branch Manager")

	doc = _open_return(name)
	if doc.docstatus == 0:
		doc.flags.ignore_permissions = True
		doc.submit()

	if doc.debit_note or doc.return_receipt:
		frappe.throw(_("This has already been sent back as {0}.")
		             .format(doc.debit_note or doc.return_receipt))

	shape = _shape_of(doc)
	made = {"receipt": None, "invoice": None}

	if shape in ("receipt", "receipt_and_invoice"):
		made["receipt"] = _build(doc, "Purchase Receipt", employee, with_stock=True)

	if shape in ("invoice", "receipt_and_invoice", "rate_difference"):
		made["invoice"] = _build(
			doc, "Purchase Invoice", employee,
			with_stock=(shape == "invoice"))

	doc.db_set({
		"return_receipt": made["receipt"],
		"debit_note": made["invoice"],
		"status": "Debit Note Raised" if made["invoice"] else "Submitted",
	}, update_modified=False)

	return {
		"name": doc.name,
		"shape": shape,
		"return_receipt": made["receipt"],
		"debit_note": made["invoice"],
		"value": flt(doc.grand_total),
		"print_url": print_url(doc.name),
		"debit_note_url": (
			_debit_note_url(made["invoice"]) if made["invoice"] else None),
	}


@frappe.whitelist()
def cancel_return(name: str, reason: str = "") -> dict:
	_me()
	require_role("Tex Purchase Officer", "Tex Branch Manager")

	doc = _open_return(name)
	for field, doctype in (("debit_note", "Purchase Invoice"),
	                       ("return_receipt", "Purchase Receipt")):
		named = doc.get(field)
		if not named:
			continue

		# Unlink first, cancel second. ERPNext refuses to cancel a document that
		# something still links to, so cancelling before clearing the field threw
		# on the cancel and left the return stuck submitted — and `on_cancel`
		# then refused it too, because the note it names was still there. Nothing
		# could undo a return that had raised its paperwork.
		doc.db_set(field, None, update_modified=False)
		if frappe.db.get_value(doctype, named, "docstatus") == 1:
			target = frappe.get_doc(doctype, named)
			target.flags.ignore_permissions = True
			target.cancel()

	if doc.docstatus == 1:
		doc.flags.ignore_permissions = True
		doc.cancel()
	if reason:
		doc.db_set("remarks", f"{doc.remarks or ''}\nCancelled: {reason}".strip(),
		           update_modified=False)
	return {"name": doc.name, "status": "Cancelled"}


@frappe.whitelist()
def print_url(name: str) -> str:
	_open_return(name)
	from urllib.parse import urlencode

	return "/api/method/frappe.utils.print_format.download_pdf?" + urlencode({
		"doctype": "Tex Purchase Return", "name": name,
		"format": "Tex Purchase Return Note", "no_letterhead": 1,
	})


# ---------------------------------------------------------------------------
# Building the ERPNext documents
# ---------------------------------------------------------------------------
def _build(doc, doctype: str, employee, with_stock: bool) -> str:
	"""Trim `make_return_doc`'s output to exactly what is going back."""
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	source_doctype, source = _source_for(doc, doctype)
	target = make_return_doc(source_doctype, source)

	wanted = _wanted_rows(doc, source_doctype, source)
	back_ref = {
		"Purchase Invoice": "purchase_invoice_item",
		"Purchase Receipt": "purchase_receipt_item",
	}[source_doctype]

	kept = []
	for line in target.items:
		asked = wanted.get(line.get(back_ref))
		if not asked:
			continue

		if doc.reason == RATE_DIFFERENCE:
			# Nothing physically goes back; the quantity stands and the *rate*
			# carries the correction.
			line.qty = -abs(flt(asked.original_qty))
			line.rate = flt(asked.rate)
		else:
			line.qty = -abs(flt(asked.qty))
			line.warehouse = asked.warehouse or line.warehouse
			if asked.batch_no and line.meta.has_field("batch_no"):
				line.use_serial_batch_fields = 1
				line.batch_no = asked.batch_no

		# `make_return_doc` fills `received_qty` for the whole returnable amount, and
		# the buying controller insists received equals accepted plus rejected. A
		# part return therefore has to move it too, or it fails at submit with a
		# message about quantities that names none of these numbers.
		if line.meta.has_field("received_qty"):
			line.received_qty = line.qty
		if line.meta.has_field("rejected_qty"):
			line.rejected_qty = 0
		line.stock_qty = 0
		kept.append(line)

	if not kept:
		frappe.throw(
			_("Nothing on {0} matches what was picked.").format(source))

	target.set("items", kept)
	target.posting_date = doc.posting_date or nowdate()
	target.set_posting_time = 1

	if target.meta.has_field("update_stock"):
		target.update_stock = 1 if with_stock else 0
	if target.meta.has_field("branch"):
		target.branch = doc.branch
	if target.meta.has_field("tex_return_reason"):
		target.tex_return_reason = doc.reason
		target.tex_return_remarks = doc.remarks
		target.tex_purchase_return = doc.name
	if doctype == "Purchase Invoice" and doc.supplier_credit_note:
		target.bill_no = doc.supplier_credit_note

	target.calculate_taxes_and_totals()
	target.flags.ignore_permissions = True
	target.insert(ignore_permissions=True)
	target.submit()
	return target.name


def _wanted_rows(doc, source_doctype: str, source: str) -> dict:
	"""Which rows of *this* source document the buyer picked.

	The picked rows are named on whichever document the buyer was looking at. When
	the stock and the money live on two different documents — goods received on a
	receipt, billed later on an invoice — those are two different sets of row
	names for the same garments. ERPNext links them with `pr_detail`, so that is
	what translates one to the other.
	"""
	picked = {row.original_row_name: row for row in doc.items}

	if source_doctype == doc.return_against_doctype:
		return picked

	if source_doctype == "Purchase Invoice":
		# Picked on the receipt; find the bill's rows that came from them.
		translated = {}
		for name, pr_detail in frappe.get_all(
			"Purchase Invoice Item",
			filters={"parent": source, "pr_detail": ["in", list(picked)]},
			fields=["name", "pr_detail"], as_list=True):
			translated[name] = picked[pr_detail]
		return translated

	# Picked on the bill; find the receipt rows behind them.
	translated = {}
	for name, invoice_row in frappe.get_all(
		"Purchase Invoice Item",
		filters={"name": ["in", list(picked)], "pr_detail": ["!=", ""]},
		fields=["pr_detail as name", "name as invoice_row"], as_list=True):
		translated[name] = picked[invoice_row]
	return translated


def _source_for(doc, doctype: str) -> tuple:
	"""Which of the supplier's documents this shape returns against.

	A stock return goes against the receipt when there is one, because that is
	where the goods came in; the money always goes against the bill.
	"""
	if doc.return_against_doctype == doctype:
		return doctype, doc.return_against

	if doctype == "Purchase Receipt":
		linked = frappe.db.get_value(
			"Purchase Invoice Item",
			{"parent": doc.return_against, "purchase_receipt": ["!=", ""]},
			"purchase_receipt")
		if linked:
			return "Purchase Receipt", linked

	if doctype == "Purchase Invoice":
		linked = frappe.db.get_value(
			"Purchase Invoice Item",
			{"purchase_receipt": doc.return_against, "docstatus": 1}, "parent")
		if linked:
			return "Purchase Invoice", linked

	return doc.return_against_doctype, doc.return_against


def _shape_of(doc) -> str:
	"""Which of the four this is."""
	if doc.reason == RATE_DIFFERENCE:
		return "rate_difference"

	if doc.return_against_doctype == "Purchase Invoice":
		billed_with_stock = frappe.db.get_value(
			"Purchase Invoice", doc.return_against, "update_stock")
		return "invoice" if billed_with_stock else "receipt_and_invoice"

	# Against a receipt: is there a bill for it yet?
	billed = frappe.db.get_value(
		"Purchase Invoice Item",
		{"purchase_receipt": doc.return_against, "docstatus": 1}, "parent")
	return "receipt_and_invoice" if billed else "receipt"


def _shapes_for(source) -> dict:
	"""What will happen, said before the buyer commits to it."""
	if source.doctype == "Purchase Invoice":
		if source.get("update_stock"):
			return {"shape": "invoice",
			        "explains": _("The goods go back and the bill is reduced, in one debit note.")}
		return {"shape": "receipt_and_invoice",
		        "explains": _("The goods go back on a return note, and the bill is reduced by a debit note.")}

	billed = frappe.db.get_value(
		"Purchase Invoice Item",
		{"purchase_receipt": source.name, "docstatus": 1}, "parent")
	if billed:
		return {"shape": "receipt_and_invoice",
		        "explains": _("The goods go back and {0} is reduced by a debit note.").format(billed)}
	return {"shape": "receipt",
	        "explains": _("The goods go back. There is no bill yet, so nothing to debit.")}


def _window(source) -> dict:
	"""Whether the supplier still takes returns."""
	from frappe.utils import add_days, getdate

	days = frappe.db.get_value("Supplier", source.supplier, "tex_return_window_days")
	takes = frappe.db.get_value("Supplier", source.supplier, "tex_accepts_returns")
	if not days:
		return {"limited": False, "takes_returns": bool(takes)}

	sold_on = getdate(source.posting_date)
	age = (getdate(nowdate()) - sold_on).days
	return {
		"limited": True,
		"takes_returns": bool(takes),
		"days_ago": age,
		"return_by": str(add_days(sold_on, int(days))),
		"within": age <= int(days),
	}


def _open_return(name: str):
	"""The audit's guard for anything naming a purchase return."""
	employee = _me()
	require_permission("Tex Purchase Return", "read")

	doc = frappe.get_doc("Tex Purchase Return", name)
	if doc.branch and doc.branch != employee.branch:
		frappe.throw(_("That belongs to {0}, not your shop.").format(doc.branch),
		             frappe.PermissionError)
	return doc


def _debit_note_url(name: str) -> str:
	from urllib.parse import urlencode

	return "/api/method/frappe.utils.print_format.download_pdf?" + urlencode({
		"doctype": "Purchase Invoice", "name": name,
		"format": "Tex Debit Note", "no_letterhead": 1,
	})
