# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Jinja helpers the print formats call.

Registered in `hooks.jinja.methods`, so a template says `tex_money(x)` rather
than importing anything.
"""

import json

import frappe
from frappe.utils import format_datetime
from frappe.utils import cint, flt, fmt_money


# ---------------------------------------------------------------------------
# Codes
# ---------------------------------------------------------------------------
def tex_barcode(value: str, height_mm: float = 12.0, with_text: bool = False) -> str:
	"""A real Code128 for a hang tag — see `utils/barcode.py` for why not a QR."""
	from a3_tex.utils.barcode import code128

	return code128(value, height_mm=height_mm, with_text=with_text)


# ---------------------------------------------------------------------------
# Money and quantities
# ---------------------------------------------------------------------------
def tex_money(value, currency: str | None = None) -> str:
	return fmt_money(flt(value), currency=currency or _currency())


def tex_words(value, currency: str | None = None) -> str:
	from frappe.utils import money_in_words

	return money_in_words(flt(value), currency or _currency())


def tex_qty(value, uom: str | None = None) -> str:
	"""A shirt is 2; cloth is 2.50.

	Trailing zeros on a whole number of pieces read as an error to the person
	holding them, and a fabric line without decimals reads as a short measure.
	"""
	number = flt(value)
	text = str(cint(number)) if number == cint(number) else f"{number:.2f}"
	return f"{text} {uom}" if uom else text


def _currency() -> str:
	return frappe.db.get_single_value("Global Defaults", "default_currency") or "INR"


# ---------------------------------------------------------------------------
# The shop
# ---------------------------------------------------------------------------
def tex_branch_profile(branch: str | None) -> dict:
	"""The shop's own details, flattened for a letterhead block."""
	if not branch:
		return {}

	name = frappe.db.get_value("Tex Branch Profile", {"branch": branch}, "name")
	if not name:
		return {}

	doc = frappe.get_cached_doc("Tex Branch Profile", name)
	return {
		"branch": doc.branch,
		"code": doc.branch_code,
		"company": doc.company,
		"address": doc.address,
		"gstin": doc.gstin,
		"state_code": doc.state_code,
		"phone": doc.contact_no,
		"email": doc.branch_email,
	}


def tex_company_name(company: str | None = None) -> str:
	return (company or frappe.db.get_single_value("Global Defaults", "default_company")
	        or "A3-Tex.AI")


def tex_posted_at(doc) -> str:
	"""When this happened, as the books have it.

	`creation` is when the row was typed, which is the same thing only on the
	day it was typed. A refund entered the next morning for yesterday's close,
	or anything posted with a back-date, prints the wrong day — and the slip in
	the customer's hand is what gets argued about later. `posting_date` is the
	date the ledger uses, so it is the date on the paper.
	"""
	from frappe.utils import formatdate, get_datetime

	date = doc.get("posting_date")
	if not date:
		return format_datetime(doc.get("creation"), "dd/MM/yy hh:mm a")

	shown = formatdate(date, "dd MMM yyyy")
	time = doc.get("posting_time")
	if not time:
		return shown
	return shown + " " + get_datetime("%s %s" % (date, time)).strftime("%I:%M %p").lstrip("0")


def tex_counter_code(pos_profile: str | None) -> str:
	"""The short code printed on a receipt — "C2", not "TEX-KCH-C2"."""
	if not pos_profile:
		return ""
	return frappe.db.get_value("POS Profile", pos_profile, "tex_counter_code") or pos_profile


def tex_setting(fieldname: str, default=None):
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import get

	return get(fieldname, default)


# ---------------------------------------------------------------------------
# Tax, read the way the invoice actually charged it
# ---------------------------------------------------------------------------
def tex_rate_summary(doc) -> list[dict]:
	"""Taxable value and tax, grouped by the rate each line was actually charged.

	This is not decoration. A textile bill routinely mixes 5% and 12% lines, and
	india_compliance turns off `add_taxes_from_item_tax_template` — so the tax
	*row* on the document says one rate ("CGST 6%") while charging another on
	half the lines. Printing the row rate would put a number on a customer's
	invoice that does not match what they paid.

	`item_wise_tax_detail` is what was really applied, per line, per account.
	"""
	lines = {row.name: row for row in doc.get("items") or []}
	buckets: dict[float, dict] = {}

	for tax in doc.get("taxes") or []:
		if (tax.get("category") or "") == "Valuation":
			continue

		detail = tax.get("item_wise_tax_detail")
		if not detail:
			continue
		if isinstance(detail, str):
			try:
				detail = json.loads(detail)
			except ValueError:
				continue

		head = _tax_head(tax)
		for key, data in (detail or {}).items():
			if not isinstance(data, (list, tuple)) or len(data) < 2:
				continue
			rate, amount = flt(data[0]), flt(data[1])
			bucket = buckets.setdefault(rate * 2 if head in ("cgst", "sgst") else rate, {
				"rate": rate * 2 if head in ("cgst", "sgst") else rate,
				"taxable": 0.0, "cgst": 0.0, "sgst": 0.0, "igst": 0.0, "other": 0.0,
			})
			bucket[head if head in ("cgst", "sgst", "igst") else "other"] += amount
			bucket.setdefault("_items", set()).add(key)

	# The taxable value behind each bucket, from the lines themselves.
	for bucket in buckets.values():
		taxable = 0.0
		for key in bucket.pop("_items", set()):
			row = lines.get(key)
			if row is None:
				# Older documents key the breakup by item code, not row name.
				taxable += sum(flt(r.net_amount) for r in lines.values() if r.item_code == key)
			else:
				taxable += flt(row.net_amount)
		bucket["taxable"] = taxable
		bucket["total"] = bucket["cgst"] + bucket["sgst"] + bucket["igst"] + bucket["other"]

	return [buckets[rate] for rate in sorted(buckets)]


def _tax_head(tax) -> str:
	head = (tax.get("gst_tax_type") or "").lower()
	if head in ("cgst", "sgst", "igst"):
		return head
	label = f"{tax.get('account_head') or ''} {tax.get('description') or ''}".lower()
	for candidate in ("cgst", "sgst", "igst"):
		if candidate in label:
			return candidate
	return "other"


def tex_hsn_summary(doc) -> list[dict]:
	"""HSN-wise taxable value and tax, which a GST invoice has to carry."""
	rows: dict[str, dict] = {}
	for row in doc.get("items") or []:
		hsn = row.get("gst_hsn_code") or "—"
		bucket = rows.setdefault(hsn, {"hsn": hsn, "qty": 0.0, "uom": row.get("uom"),
		                               "taxable": 0.0, "tax": 0.0})
		bucket["qty"] += flt(row.qty)
		bucket["taxable"] += flt(row.net_amount)

	taxable_total = sum(bucket["taxable"] for bucket in rows.values())
	tax_total = sum(flt(tax.tax_amount) for tax in (doc.get("taxes") or [])
	                if (tax.get("category") or "") != "Valuation")

	# Tax is apportioned on taxable value, which is how a GST summary is read.
	for bucket in rows.values():
		share = (bucket["taxable"] / taxable_total) if taxable_total else 0
		bucket["tax"] = tax_total * share

	return sorted(rows.values(), key=lambda bucket: bucket["hsn"])


# ---------------------------------------------------------------------------
# Grouping a delivery the way it is physically counted
# ---------------------------------------------------------------------------
def tex_style_runs(doc) -> dict:
	"""Group a purchase's lines into size runs, and the rest into a plain list.

	A delivery is counted as a stack of one kurta in four sizes, not as eighteen
	separate things, so that is how the paperwork should read. The grouping is
	done here rather than in the template because Frappe's Jinja is sandboxed —
	building a dict in a template needs `__setitem__`, which it refuses, and the
	refusal only shows up when somebody prints.
	"""
	styles: dict[str, dict] = {}
	loose = []

	for row in doc.get("items") or []:
		template = frappe.db.get_value("Item", row.item_code, "variant_of")
		if not template:
			loose.append(row)
			continue

		style = styles.get(template)
		if not style:
			head = frappe.db.get_value(
				"Item", template,
				["item_name", "tex_style_code", "brand", "gst_hsn_code"], as_dict=True) \
				or frappe._dict()
			style = styles[template] = {
				"template": template,
				"item_name": head.item_name or template,
				"style_code": head.tex_style_code,
				"brand": head.brand,
				"hsn": head.gst_hsn_code,
				"sizes": [],
				"colours": {},
			}

		size = row.get("tex_size") or ""
		colour = row.get("tex_colour") or ""
		if size and size not in style["sizes"]:
			style["sizes"].append(size)

		bucket = style["colours"].setdefault(colour, {
			"colour": colour, "cells": {}, "qty": 0.0, "amount": 0.0,
			"rate": flt(row.rate), "mrp": flt(row.get("tex_mrp")),
			"selling": flt(row.get("tex_selling_rate")),
		})
		bucket["cells"][size] = flt(row.qty)
		bucket["qty"] += flt(row.qty)
		bucket["amount"] += flt(row.amount)

	# Sizes in the order the charts put them in, not the order they were typed.
	ordered = _size_order()
	for style in styles.values():
		style["sizes"].sort(key=lambda size: ordered.get(size, 999))
		style["rows"] = list(style["colours"].values())

	return {"styles": list(styles.values()), "loose": loose}


def _size_order() -> dict:
	values = frappe.get_all(
		"Item Attribute Value",
		filters={"parent": "Tex Size", "parenttype": "Item Attribute"},
		pluck="attribute_value", order_by="idx asc")
	return {value: index for index, value in enumerate(values)}


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------
def tex_label_rows(doc, cap: int = 2000) -> list[dict]:
	"""One sticker per piece received.

	Twelve of a size means twelve tags, because each one is stapled to a
	garment. Capped so a mistyped quantity cannot spool a ream.
	"""
	stickers = []
	for row in doc.get("items") or []:
		item = frappe.db.get_value(
			"Item", row.item_code,
			["item_name", "brand", "tex_style_code", "tex_size", "tex_colour",
			 "tex_composition", "tex_gsm", "tex_mrp", "stock_uom", "tex_item_kind"],
			as_dict=True,
		) or frappe._dict()

		barcode = frappe.db.get_value(
			"Item Barcode", {"parent": row.item_code, "parenttype": "Item"}, "barcode")

		sticker = {
			"item_code": row.item_code,
			"item_name": item.item_name or row.item_name,
			"brand": item.brand,
			"style": item.tex_style_code,
			"size": item.tex_size,
			"colour": item.tex_colour,
			"composition": item.tex_composition,
			"gsm": item.tex_gsm,
			"kind": item.tex_item_kind,
			"mrp": flt(row.get("tex_mrp")) or flt(item.tex_mrp),
			"barcode": barcode or row.item_code,
			"uom": item.stock_uom,
		}

		# Cloth is one label on the roll, not one per metre.
		count = 1 if item.tex_item_kind == "Fabric" else max(cint(row.qty), 1)
		for _ in range(count):
			if len(stickers) >= cap:
				return stickers
			stickers.append(dict(sticker))

	return stickers
