# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Hooks on ERPNext's Item.

A garment style is a template and each size × colour is a variant, which means
the size of an item lives in a child table — `Item Variant Attribute`. That is
the right place for it and it stays the source of truth. It is also the wrong
shape for the two questions this app asks constantly: "show me every L that came
back" and "group this shelf by colour", both across tens of thousands of rows.

So the two attributes are cached onto flat, indexed columns on the Item itself.
Written here and nowhere else, read-only in the UI, and rebuilt from the child
table on every save — a cache, not a second source of truth.
"""

import frappe
from frappe import _
from frappe.utils import cint

SIZE_ATTRIBUTE = "Tex Size"
COLOUR_ATTRIBUTE = "Tex Colour"

# Attribute names that mean "size" and "colour" even when a tenant renamed them.
SIZE_ALIASES = {SIZE_ATTRIBUTE.casefold(), "size"}
COLOUR_ALIASES = {COLOUR_ATTRIBUTE.casefold(), "colour", "color"}


def validate(doc, method=None):
	sync_variant_columns(doc)
	guard_template_with_stock(doc)


def sync_variant_columns(doc):
	"""Copy the variant's size and colour onto the item's own columns."""
	if not doc.meta.has_field("tex_size"):
		return

	size = colour = None
	for row in doc.get("attributes") or []:
		name = (row.attribute or "").casefold()
		if name in SIZE_ALIASES:
			size = row.attribute_value
		elif name in COLOUR_ALIASES:
			colour = row.attribute_value

	doc.tex_size = size
	doc.tex_colour = colour


def guard_template_with_stock(doc):
	"""A style that already holds stock cannot become a template.

	ERPNext refuses the sale later with `ItemTemplateCannotHaveStock`, by which
	point somebody has a customer in front of them. Better to say so here, in
	the words of the person who would have to fix it.
	"""
	if not cint(doc.get("has_variants")) or doc.is_new():
		return
	if cint(frappe.db.get_value("Item", doc.name, "has_variants")):
		return  # already a template; nothing changed

	held = frappe.db.get_value("Bin", {"item_code": doc.name, "actual_qty": [">", 0]}, "warehouse")
	if held:
		frappe.throw(
			_("There is still stock of {0} in {1}. A style with sizes cannot hold stock itself — "
			  "move or sell what is left, then turn on sizes.").format(doc.item_name or doc.name, held),
			title=_("Stock is still on this item"),
		)


def backfill_variant_columns(limit: int = 0) -> int:
	"""Fill the cache for items that existed before this hook did.

	    bench --site <site> execute a3_tex.overrides.item.backfill_variant_columns
	"""
	rows = frappe.db.sql("""
		select
			iva.parent as item_code,
			max(case when lower(iva.attribute) in ('tex size', 'size')
			         then iva.attribute_value end) as size,
			max(case when lower(iva.attribute) in ('tex colour', 'colour', 'color')
			         then iva.attribute_value end) as colour
		from `tabItem Variant Attribute` iva
		join `tabItem` i on i.name = iva.parent
		where ifnull(i.tex_size, '') = '' and ifnull(i.tex_colour, '') = ''
		group by iva.parent
	""", as_dict=True)

	done = 0
	for row in rows:
		if limit and done >= limit:
			break
		frappe.db.set_value("Item", row.item_code,
		                    {"tex_size": row.size, "tex_colour": row.colour},
		                    update_modified=False)
		done += 1

	frappe.db.commit()
	print(f"filled size/colour on {done} items")
	return done
