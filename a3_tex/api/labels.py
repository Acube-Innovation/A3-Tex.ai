# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Hang tags and shelf labels.

Every garment that comes into the shop gets a sticker, and the sticker is how it
is sold: the counter scans it rather than searching. So a barcode is assigned
when goods are received, and the labels print from the same receipt.

The barcode *is* the item code. ERPNext already builds variant codes from the
attribute abbreviations — `KRT-4471-L-MRN` — which is unique, readable to a
person holding the tag, and a legal Code128 payload. Inventing a second number
would mean maintaining a mapping nobody can read off the label.

`Item Barcode.barcode_type` is deliberately left blank. Its options are the
retail-EAN family and none of them is CODE-128; ERPNext blanks an unrecognised
type and skips check-digit validation, while still enforcing that no two items
share a barcode — which is exactly what a shop-generated code needs.
"""

import frappe
from frappe import _
from frappe.utils import cint, now

from a3_tex.api import parse_payload, require_permission
from a3_tex.api.staff import _me

# A run bigger than this is almost always a mistake — a mis-typed quantity, or
# somebody printing a whole month's receipts. The screen confirms first.
LABEL_RUN_WARNING = 200
LABEL_RUN_CEILING = 2000

SKU_SERIES = "TEX-.#######"


@frappe.whitelist()
def ensure_barcode(item_code: str) -> dict:
	"""The barcode for one item, assigning one if it has none yet."""
	_me()
	require_permission("Item", "write")
	return {"item_code": item_code, "barcode": _ensure(item_code)}


@frappe.whitelist()
def assign_barcodes(item_codes) -> dict:
	"""Barcodes for a whole receipt's worth of items, in one call."""
	_me()
	require_permission("Item", "write")

	codes = parse_payload(item_codes) if isinstance(item_codes, str) else item_codes
	if isinstance(codes, dict):
		codes = codes.get("item_codes") or []

	assigned = {}
	for code in codes or []:
		assigned[code] = _ensure(code)
	return assigned


def _ensure(item_code: str) -> str:
	"""Assign a barcode if there is none. Returns whichever one applies."""
	if not frappe.db.exists("Item", item_code):
		frappe.throw(_("There is no item called {0}.").format(item_code))

	existing = frappe.db.get_value(
		"Item Barcode", {"parent": item_code, "parenttype": "Item"}, "barcode")
	if existing:
		return existing

	from a3_tex.utils.barcode import is_scannable

	# The item code itself, unless it would print badly.
	candidate = item_code if is_scannable(item_code) else _next_sku()
	if frappe.db.exists("Item Barcode", {"barcode": candidate}):
		candidate = _next_sku()

	item = frappe.get_doc("Item", item_code)
	item.append("barcodes", {"barcode": candidate, "barcode_type": ""})
	item.flags.ignore_permissions = True
	item.save(ignore_permissions=True)
	return candidate


def _next_sku() -> str:
	from frappe.model.naming import make_autoname

	return make_autoname(SKU_SERIES)


# ---------------------------------------------------------------------------
# Printing
# ---------------------------------------------------------------------------
@frappe.whitelist()
def item_label_url(item_code: str, copies: int = 1) -> dict:
	"""A sheet of stickers for one item."""
	_me()
	require_permission("Item", "read")

	_ensure(item_code)
	copies = _sane_run(cint(copies) or 1)
	_stamp_printed([item_code])

	return {
		"url": _pdf_url("Item", item_code, "Tex Item Label", copies=copies),
		"copies": copies,
	}


@frappe.whitelist()
def label_url(doctype: str, name: str) -> dict:
	"""Stickers for everything on a receipt — one per piece received.

	The count is read off the document rather than taken from the browser: the
	number of stickers is the number of garments, and nobody should be able to
	ask for a thousand by editing a form field.
	"""
	_me()
	if doctype not in ("Purchase Receipt", "Purchase Invoice"):
		frappe.throw(_("Labels print from a purchase receipt or a purchase bill."))

	require_permission(doctype, "read")
	doc = frappe.get_doc(doctype, name)

	from a3_tex.api import require_branch_access

	require_branch_access(doc.get("branch"))

	total = 0
	codes = []
	for row in doc.items:
		total += cint(row.qty)
		codes.append(row.item_code)

	for code in set(codes):
		_ensure(code)
	_stamp_printed(set(codes))

	if doc.meta.has_field("tex_labels_printed"):
		frappe.db.set_value(doctype, name, "tex_labels_printed", 1, update_modified=False)

	return {
		"url": _pdf_url(doctype, name, "Tex Barcode Labels"),
		"copies": _sane_run(total),
		"needs_confirmation": total > LABEL_RUN_WARNING,
	}


def _sane_run(count: int) -> int:
	if count > LABEL_RUN_CEILING:
		frappe.throw(
			_("That is {0} stickers. Print a smaller batch — check the quantity first.")
			.format(count)
		)
	return max(count, 1)


def _stamp_printed(item_codes) -> None:
	"""So a shelf can be told what was labelled and when."""
	stamp = now()
	for code in item_codes:
		if frappe.db.has_column("Item", "tex_label_printed_on"):
			frappe.db.set_value("Item", code, "tex_label_printed_on", stamp,
			                    update_modified=False)


def _pdf_url(doctype: str, name: str, print_format: str, copies: int = 1) -> str:
	"""ERPNext's own PDF route. There is no second print system here."""
	from urllib.parse import urlencode

	query = {
		"doctype": doctype,
		"name": name,
		"format": print_format,
		"no_letterhead": 1,
	}
	if copies > 1:
		query["_copies"] = copies
	return "/api/method/frappe.utils.print_format.download_pdf?" + urlencode(query)
