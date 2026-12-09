# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Print formats, registered from files.

Each Print Format document is a thin wrapper whose `html` only includes a file
under `templates/print_formats/`. The markup then lives somewhere that can be
diffed and reviewed, instead of inside a database field nobody can see the
history of.

Every name is prefixed `Tex`. Print Format names are unique across a site, so an
unprefixed "Barcode Labels" would be a record two apps fight over.
"""

import frappe

MODULE = "A3 Tex Operations"
TEMPLATE_PATH = "a3_tex/templates/print_formats"

A4_STYLE = "A3 Tex A4"
LABEL_STYLE = "A3 Tex Label 50mm"
THERMAL_STYLE = "A3 Tex Thermal 80mm"

LABEL_SIZES = {"50mm"}
THERMAL_SIZES = {"80mm"}

# (name, doctype, template file, size)
FORMATS = [
	("Tex Item Label", "Item", "tex_item_label", "50mm"),
	("Tex Barcode Labels", "Purchase Receipt", "tex_barcode_labels", "50mm"),
	("Tex Barcode Labels (Invoice)", "Purchase Invoice", "tex_barcode_labels", "50mm"),
	("Tex Counter Closing Slip", "Tex Counter Closing", "tex_counter_closing_slip", "A5"),
	("Tex Sale Receipt (Thermal)", "Sales Invoice", "tex_sale_receipt", "80mm"),
	("Tex Return Receipt (Thermal)", "Sales Invoice", "tex_sale_receipt", "80mm"),
	("Tex Tax Invoice", "Sales Invoice", "tex_tax_invoice", "A4"),
	("Tex Exchange Slip (Thermal)", "Sales Invoice", "tex_exchange_slip", "80mm"),
	("Tex Goods Receipt Note", "Purchase Receipt", "tex_grn", "A4"),
	("Tex Purchase Receipt (Bill)", "Purchase Invoice", "tex_grn", "A4"),
	("Tex Purchase Order", "Purchase Order", "tex_grn", "A4"),
	("Tex Purchase Return Note", "Tex Purchase Return", "tex_purchase_return", "A4"),
	("Tex Debit Note", "Purchase Invoice", "tex_debit_note", "A4"),
]

# A sticker is 50mm x 25mm on a roll, and the page is the sticker: no margins,
# no page furniture, nothing that would shift the barcode off the label.
LABEL_CSS = """
@page { size: 50mm 25mm; margin: 0; }
body { margin: 0; font-family: "Helvetica Neue", Helvetica, Arial, sans-serif; }
.tex-labels { display: block; }
.tex-label {
	width: 50mm; height: 25mm;
	padding: 1.2mm 1.5mm;
	box-sizing: border-box;
	page-break-after: always;
	overflow: hidden;
	text-align: center;
}
.tex-label:last-child { page-break-after: auto; }
.lb-brand { font-size: 5pt; text-transform: uppercase; letter-spacing: .04em; color: #444; }
.lb-name { font-size: 6.5pt; font-weight: bold; line-height: 1.1;
           white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.lb-meta { font-size: 6pt; font-weight: bold; }
.lb-comp { font-size: 4.5pt; color: #555;
           white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.lb-code { display: block; height: 7mm; width: auto; max-width: 46mm; margin: .4mm auto 0; }
.lb-sku { font-size: 5pt; letter-spacing: .06em; font-family: monospace; }
.lb-mrp { font-size: 6.5pt; font-weight: bold; }
"""

A4_CSS = """
@page { size: A4; margin: 12mm; }
body { font-family: "Helvetica Neue", Helvetica, Arial, sans-serif; font-size: 9pt; color: #111; }
table { width: 100%; border-collapse: collapse; }
th { text-align: left; font-size: 7.5pt; text-transform: uppercase;
     letter-spacing: .04em; color: #555; border-bottom: 1px solid #999; padding: 4px 6px; }
td { padding: 4px 6px; border-bottom: 1px solid #e2e2e2; vertical-align: top; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.muted { color: #666; }
.totals td { border: none; padding: 2px 6px; }
.grand { font-weight: bold; border-top: 1px solid #999; }
"""

A5_CSS = A4_CSS + """
@page { size: A5; margin: 10mm; }
.slip-head { text-align: center; margin-bottom: 10px; }
.slip-shop { font-size: 12pt; font-weight: bold; }
.slip-sub { font-size: 8pt; color: #555; }
.slip h2 { font-size: 11pt; margin: 6px 0 0; }
.slip h3 { font-size: 8pt; text-transform: uppercase; letter-spacing: .06em;
           color: #555; margin: 12px 0 3px; }
.slip-meta td { border: none; font-size: 8pt; padding: 2px 6px 6px 0; }
.notes td { border: none; font-size: 8pt; padding: 1px 10px 1px 0; }
.verdict { margin-top: 10px; }
.verdict td { border: none; padding: 2px 6px; }
.verdict .grand td { border-top: 1px solid #333; font-weight: bold; font-size: 11pt; }
.note { font-size: 8pt; color: #444; margin: 6px 0 0; }
.signoff { margin-top: 26px; }
.signoff td { border: none; font-size: 8pt; width: 50%; padding-top: 4px; }
"""

THERMAL_CSS = """
@page { size: 80mm auto; margin: 2mm; }
body { width: 76mm; font-family: "DejaVu Sans Mono", monospace; font-size: 8pt;
       color: #000; margin: 0; }
.hdr { text-align: center; }
table { width: 100%; border-collapse: collapse; }
td { padding: 1px 0; vertical-align: top; }
.num { text-align: right; }
.rule { border-top: 1px dashed #000; margin: 3px 0; }
.letter-head, .print-heading { display: none !important; }
"""


def run(verbose: bool = False):
	ensure_print_styles()
	ensure_print_formats(verbose=verbose)


def ensure_print_styles():
	for name, css in ((A4_STYLE, A4_CSS), (LABEL_STYLE, LABEL_CSS),
	                  (THERMAL_STYLE, THERMAL_CSS)):
		if frappe.db.exists("Print Style", name):
			frappe.db.set_value("Print Style", name, "css", css, update_modified=False)
			continue

		doc = frappe.new_doc("Print Style")
		doc.print_style_name = name
		doc.css = css
		doc.standard = 0
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)


def ensure_print_formats(verbose: bool = False) -> int:
	created = 0
	for name, doctype, template, size in FORMATS:
		if not frappe.db.exists("DocType", doctype):
			continue
		if _upsert_format(name, doctype, template, size):
			created += 1
			if verbose:
				print(f"  {name} ({doctype}, {size})")
	return created


def _upsert_format(name: str, doctype: str, template: str, size: str) -> bool:
	html = '{%% include "%s/%s.html" %%}' % (TEMPLATE_PATH, template)
	is_label = size in LABEL_SIZES
	is_thermal = size in THERMAL_SIZES

	if is_label:
		css, font, margin = LABEL_CSS, 6, 0
	elif is_thermal:
		css, font, margin = THERMAL_CSS, 8, 2
	elif size == "A5":
		css, font, margin = A5_CSS, 8, 10
	else:
		css, font, margin = A4_CSS, 9, 12

	values = {
		"doc_type": doctype,
		"module": MODULE,
		"standard": "No",
		"print_format_type": "Jinja",
		"custom_format": 1,
		"disabled": 0,
		"html": html,
		"css": css,
		"font_size": font,
		"margin_top": margin,
		"margin_bottom": margin,
		"margin_left": margin,
		"margin_right": margin,
		# A roll of stickers has no page furniture; a sheet carries "Page x of y".
		"page_number": "Hide" if (is_label or is_thermal) else "Bottom Center",
		"align_labels_right": 0,
		"line_breaks": 0,
	}

	if frappe.db.exists("Print Format", name):
		frappe.db.set_value("Print Format", name, values, update_modified=False)
		return False

	doc = frappe.new_doc("Print Format")
	doc.name = name
	doc.update(values)
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return True


def smoke_test(as_pdf: bool = False) -> list[dict]:
	"""Render every format against a real document.

	    bench --site <site> execute a3_tex.setup.print_formats.smoke_test

	A template that raises only when somebody prints is a template that fails in
	front of a customer.
	"""
	from frappe.www.printview import get_html_and_style

	results = []
	for name, doctype, _template, _size in FORMATS:
		if not frappe.db.exists("DocType", doctype):
			continue

		target = frappe.db.get_value(doctype, {}, "name")
		if not target:
			results.append({"format": name, "status": "skipped — nothing to print"})
			continue

		try:
			# `doc` is the doctype and `name` the record — passing a Document
			# sends it down the json.loads branch instead.
			rendered = get_html_and_style(doc=doctype, name=target, print_format=name)
			if not (rendered.get("html") or "").strip():
				raise ValueError("rendered empty")
			results.append({"format": name, "status": "ok", "on": target})
		except Exception as error:
			results.append({"format": name, "status": f"FAILED: {error}", "on": target})

	for row in results:
		print(f"  {row['status']:<40} {row['format']}")
	return results
