# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The textile catalogue's own vocabulary: sizes, colours and what a variant inherits.

A garment style is one ERPNext Item template with `has_variants`, and its size ×
colour grid is `Item Attribute` + `Item Attribute Value`. All of that machinery
is ERPNext's and none of it is rebuilt here (rule 3) — what is missing on a fresh
site is the *data*: which sizes, which colours, and which fields a variant should
inherit from its style.

Fabric is deliberately not a variant. A metre has no size; its axis is the dye
lot, which is a Batch.
"""

import frappe

SIZE_ATTRIBUTE = "Tex Size"
COLOUR_ATTRIBUTE = "Tex Colour"

# (chart, applies_to, [(size, abbr, chest, waist, length)])
# The order of the rows is the order the counter sees. That is the whole reason
# the chart exists — alphabetical puts L before M before S.
SIZE_CHARTS = [
	("Standard Alpha", "Unisex", [
		("XS", "XS", 34, 28, 26),
		("S", "S", 36, 30, 27),
		("M", "M", 38, 32, 28),
		("L", "L", 40, 34, 29),
		("XL", "XL", 42, 36, 30),
		("XXL", "2XL", 44, 38, 31),
		("3XL", "3XL", 46, 40, 32),
		("Free Size", "FS", 0, 0, 0),
	]),
	("Waist Inches", "Menswear", [
		(str(size), str(size), 0, size, 0) for size in range(28, 46, 2)
	]),
	("Kids Years", "Kidswear", [
		("0-1Y", "01Y", 0, 0, 0), ("1-2Y", "12Y", 0, 0, 0), ("2-3Y", "23Y", 0, 0, 0),
		("3-4Y", "34Y", 0, 0, 0), ("5-6Y", "56Y", 0, 0, 0), ("7-8Y", "78Y", 0, 0, 0),
		("9-10Y", "910", 0, 0, 0), ("11-12Y", "112", 0, 0, 0),
	]),
]

# (colour, abbr, swatch). The abbreviation lands in the variant's item code, so
# it has to be unique and it has to read as the colour at a glance on a hang tag.
#
# The swatch is what the counter paints the colour chip with. It lives here
# rather than in a stylesheet because a shop can add a shade of its own, and the
# chip has to work for that one too — so the colour of a colour is data, beside
# the colour, and not a lookup table in JavaScript that nobody remembers to
# extend. "Multicolour" and "Printed" are not shades and carry none.
COLOURS = [
	("Black", "BLK", "#1c1c1c"), ("White", "WHT", "#ffffff"),
	("Off White", "OWH", "#f3efe7"), ("Cream", "CRM", "#f4e7c5"),
	("Beige", "BEI", "#dcc9a6"), ("Grey", "GRY", "#9aa3ab"),
	("Charcoal", "CHR", "#40464c"), ("Navy Blue", "NVY", "#1f2a5c"),
	("Royal Blue", "RBL", "#2a4bd0"), ("Sky Blue", "SKY", "#7fc4e8"),
	("Teal", "TEL", "#12796f"), ("Turquoise", "TRQ", "#2ec4b6"),
	("Green", "GRN", "#2e9e4f"), ("Olive", "OLV", "#6b7233"),
	("Bottle Green", "BGR", "#0f4c37"), ("Mint", "MNT", "#a9e3c4"),
	("Red", "RED", "#d0342c"), ("Maroon", "MRN", "#7b1e28"),
	("Rust", "RST", "#a5461f"), ("Coral", "CRL", "#f0755e"),
	("Pink", "PNK", "#f08cb1"), ("Rose Gold", "RSG", "#e0a091"),
	("Magenta", "MGN", "#b5177e"), ("Purple", "PRP", "#6b3fa0"),
	("Lavender", "LVN", "#c3b3e0"), ("Yellow", "YLW", "#f2ca2b"),
	("Mustard", "MUS", "#d7a127"), ("Orange", "ORG", "#ef7a1a"),
	("Brown", "BRN", "#6d4b32"), ("Tan", "TAN", "#c79a6b"),
	("Gold", "GLD", "#c9a227"), ("Silver", "SLV", "#c6cbd1"),
	("Multicolour", "MUL", None), ("Printed", "PRT", None),
]

# What a variant takes from its style. `copy_attributes_to_variant` reads this
# list, so a correction to a style's fabric or HSN reaches every size of it.
VARIANT_FIELDS = [
	"item_group",
	"brand",
	"description",
	"image",
	"stock_uom",
	"is_purchase_item",
	"is_sales_item",
	"has_batch_no",
	"gst_hsn_code",
	"tex_item_kind",
	"tex_sold_by",
	"tex_style_code",
	"tex_fabric_type",
	"tex_composition",
	"tex_gsm",
	"tex_width_inch",
	"tex_season",
	"tex_collection",
	"tex_mrp",
	"tex_no_return",
	"tex_care_instructions",
]


def run():
	"""Called from install_defaults. Idempotent."""
	ensure_attribute(SIZE_ATTRIBUTE)
	ensure_attribute(COLOUR_ATTRIBUTE)
	ensure_size_charts()
	ensure_colours()
	ensure_variant_fields()


def ensure_attribute(name: str) -> str:
	if frappe.db.exists("Item Attribute", name):
		return name

	doc = frappe.new_doc("Item Attribute")
	doc.attribute_name = name
	doc.numeric_values = 0
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name


def ensure_size_charts() -> int:
	"""Seed the charts, and let each one push its sizes onto the attribute."""
	created = 0
	for chart_name, applies_to, rows in SIZE_CHARTS:
		if frappe.db.exists("Tex Size Chart", chart_name):
			continue

		doc = frappe.new_doc("Tex Size Chart")
		doc.chart_name = chart_name
		doc.applies_to = applies_to
		doc.is_active = 1
		doc.attribute = SIZE_ATTRIBUTE
		for size, abbr, chest, waist, length in rows:
			doc.append("rows", {
				"size": size, "abbr": abbr,
				"chest_inch": chest, "waist_inch": waist, "length_inch": length,
			})
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		created += 1
	return created


def ensure_colours() -> int:
	"""The shades a shop actually stocks, each with a three-letter code."""
	if not frappe.db.exists("Item Attribute", COLOUR_ATTRIBUTE):
		return 0

	doc = frappe.get_doc("Item Attribute", COLOUR_ATTRIBUTE)
	rows = {(row.attribute_value or "").casefold(): row for row in doc.item_attribute_values}
	has_swatch = frappe.get_meta("Item Attribute Value").has_field("tex_swatch")

	added, painted = 0, 0
	for colour, abbr, swatch in COLOURS:
		row = rows.get(colour.casefold())
		if not row:
			row = doc.append("item_attribute_values",
			                 {"attribute_value": colour, "abbr": abbr})
			added += 1
		# Fill a swatch in, never over: a shop that has recoloured its own chip
		# keeps it.
		if has_swatch and swatch and not row.get("tex_swatch"):
			row.tex_swatch = swatch
			painted += 1

	if added or painted:
		doc.flags.ignore_permissions = True
		doc.save(ignore_permissions=True)
	return added


def ensure_variant_fields() -> int:
	"""Tell ERPNext which fields a variant inherits from its style.

	Only fields that exist are added: `Variant Field` is validated against the
	Item meta, and a name that is not there fails the save for all of them.
	"""
	if not frappe.db.exists("DocType", "Item Variant Settings"):
		return 0

	settings = frappe.get_single("Item Variant Settings")
	present = {row.field_name for row in settings.get("fields") or []}
	item_meta = frappe.get_meta("Item")

	added = 0
	for fieldname in VARIANT_FIELDS:
		if fieldname in present or not item_meta.has_field(fieldname):
			continue
		settings.append("fields", {"field_name": fieldname})
		added += 1

	if added:
		settings.flags.ignore_permissions = True
		settings.save(ignore_permissions=True)
	return added
