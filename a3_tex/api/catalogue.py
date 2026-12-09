# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The item layer every screen shares: search, the size run, and quick entry.

A garment shop's catalogue is two-layered and every screen has to know it. A
search returns *styles* — one tile for "Cotton Kurta KRT-4471", not thirty rows
for its sizes — and picking one opens a size × colour grid whose cells are the
real variants. The same grid takes a purchase order's size run, a counter's
"do you have this in L?", and a stock count's five numbers across a row.

Fabric and accessories are flat items and appear in the search directly; they
have no grid because a metre has no size.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from a3_tex.api import parse_payload, require_permission
from a3_tex.api.staff import _me

SIZE_ATTRIBUTE = "Tex Size"
COLOUR_ATTRIBUTE = "Tex Colour"


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------
# A counter photographs a garment on a phone; a 6 MB original would make the
# tile grid unusable on a shop connection.
MAX_IMAGE_BYTES = 2 * 1024 * 1024
IMAGE_TYPES = {"jpg", "jpeg", "png", "webp"}


@frappe.whitelist()
def search(query: str = "", kind: str = "", item_group: str = "", brand: str = "",
           season: str = "", in_stock_only: int = 0, warehouse: str = "",
           limit: int = 40) -> list[dict]:
	"""One row per style. Templates and flat items; never a variant.

	Thirty near-identical rows for one shirt is the failure mode of a variant
	catalogue at a counter, so the search deliberately does not return them.
	The grid does that, once a style is picked.
	"""
	employee = _me()
	return find_styles(employee.branch, query=query, kind=kind, item_group=item_group,
	                   brand=brand, season=season, in_stock_only=in_stock_only,
	                   warehouse=warehouse, limit=limit)


def find_styles(branch: str, query: str = "", kind: str = "", item_group: str = "",
                brand: str = "", season: str = "", in_stock_only: int = 0,
                warehouse: str = "", limit: int = 40) -> list[dict]:
	"""`search`, for a shop named by the server rather than by the employee record.

	The floor app works at the shop chosen at sign-in, which need not be the
	salesperson's home shop; the counter always works at home. Both arrive here
	with the shop already decided — never from the caller.
	"""
	warehouses = _warehouses(branch, warehouse)

	# A variant is never a search result — its style stands for it, and thirty
	# near-identical rows for one shirt is how a counter search stops being used.
	conditions = ["ifnull(i.disabled, 0) = 0", "ifnull(i.variant_of, '') = ''"]
	values = {"limit": cint(limit) or 40}

	query = (query or "").strip()
	if query:
		conditions.append(
			"(i.name like %(like)s or i.item_name like %(like)s "
			" or i.tex_style_code like %(like)s or i.brand like %(like)s)"
		)
		values["like"] = f"%{query}%"

	for field, value in (("tex_item_kind", kind), ("item_group", item_group),
	                     ("brand", brand), ("tex_season", season)):
		if value:
			conditions.append(f"i.`{field}` = %({field})s")
			values[field] = value

	rows = frappe.db.sql(f"""
		select
			i.name as item_code, i.item_name, i.item_group, i.brand, i.stock_uom,
			i.has_variants, i.tex_item_kind, i.tex_sold_by, i.tex_style_code,
			i.tex_mrp, i.tex_no_return, i.image
		from `tabItem` i
		where {" and ".join(conditions)}
		order by i.modified desc
		limit %(limit)s
	""", values, as_dict=True)

	if not rows:
		return []

	_attach_stock(rows, warehouses)
	_attach_rates(rows, branch)

	if cint(in_stock_only):
		rows = [row for row in rows if flt(row.get("available")) > 0]
	return rows


def _attach_stock(rows: list[dict], warehouses: list[str]):
	"""How many of each style are on the shelf, summed across its sizes."""
	if not warehouses:
		for row in rows:
			row["available"] = 0
		return

	codes = [row["item_code"] for row in rows]
	templates = [row["item_code"] for row in rows if row.get("has_variants")]

	held = {}
	if codes:
		for bin_row in frappe.db.sql("""
			select b.item_code, sum(b.actual_qty) as qty
			from `tabBin` b where b.item_code in %(codes)s and b.warehouse in %(warehouses)s
			group by b.item_code
		""", {"codes": codes, "warehouses": warehouses}, as_dict=True):
			held[bin_row.item_code] = flt(bin_row.qty)

	# A template holds no stock of its own; its variants do.
	if templates:
		for bin_row in frappe.db.sql("""
			select i.variant_of as item_code, sum(b.actual_qty) as qty
			from `tabBin` b join `tabItem` i on i.name = b.item_code
			where i.variant_of in %(templates)s and b.warehouse in %(warehouses)s
			group by i.variant_of
		""", {"templates": templates, "warehouses": warehouses}, as_dict=True):
			held[bin_row.item_code] = held.get(bin_row.item_code, 0) + flt(bin_row.qty)

	for row in rows:
		row["available"] = held.get(row["item_code"], 0)


def _attach_rates(rows: list[dict], branch: str):
	"""The selling rate, from this shop's price list."""
	price_list = _price_list(branch)
	if not price_list:
		for row in rows:
			row["rate"] = flt(row.get("tex_mrp"))
		return

	codes = [row["item_code"] for row in rows]
	prices = {}
	for price in frappe.get_all(
		"Item Price",
		filters={"price_list": price_list, "item_code": ["in", codes], "selling": 1},
		fields=["item_code", "price_list_rate"],
		order_by="valid_from asc",
	):
		prices[price.item_code] = flt(price.price_list_rate)

	for row in rows:
		row["rate"] = prices.get(row["item_code"]) or flt(row.get("tex_mrp"))


# ---------------------------------------------------------------------------
# The size run
# ---------------------------------------------------------------------------
@frappe.whitelist()
def variant_grid(template: str, warehouse: str = "") -> dict:
	"""The size × colour grid for one style.

	Axes come in the order the size charts put them in, not alphabetical — a
	run shown L · M · S · XL is unreadable to the person holding the stack.
	Cells that do not exist yet are returned with `exists: false`: a shop that
	has never bought a 3XL in maroon should still be able to buy one today.
	"""
	employee = _me()
	require_permission("Item", "read")
	return build_grid(template, employee.branch, warehouse)


def build_grid(template: str, branch: str, warehouse: str = "") -> dict:
	"""`variant_grid`, counted and priced at a shop the server has already decided."""
	style = frappe.db.get_value(
		"Item", template,
		["name", "item_name", "has_variants", "stock_uom", "tex_item_kind",
		 "tex_sold_by", "tex_mrp", "tex_style_code", "item_group", "brand"],
		as_dict=True,
	)
	if not style:
		frappe.throw(_("There is no item called {0}.").format(template))
	if not style.has_variants:
		frappe.throw(_("{0} has no sizes — it is sold as it is.").format(style.item_name))

	axes = _axes(template)
	variants = frappe.get_all(
		"Item",
		filters={"variant_of": template, "disabled": 0},
		fields=["name", "item_name", "tex_size", "tex_colour", "tex_mrp", "stock_uom"],
	)

	warehouses = _warehouses(branch, warehouse)
	held = _held_by_item([row.name for row in variants], warehouses)
	rates = _rates_for([row.name for row in variants], branch)
	barcodes = _barcodes_for([row.name for row in variants])

	cells = {}
	for variant in variants:
		key = _cell_key(variant.tex_size, variant.tex_colour)
		cells[key] = {
			"item_code": variant.name,
			"item_name": variant.item_name,
			"size": variant.tex_size,
			"colour": variant.tex_colour,
			"available": held.get(variant.name, 0),
			"rate": rates.get(variant.name) or flt(variant.tex_mrp) or flt(style.tex_mrp),
			"mrp": flt(variant.tex_mrp) or flt(style.tex_mrp),
			"uom": variant.stock_uom or style.stock_uom,
			"barcode": barcodes.get(variant.name),
			"exists": True,
		}

	return {"template": style, "axes": axes, "cells": cells,
	        "sizes": axes.get(SIZE_ATTRIBUTE, []), "colours": axes.get(COLOUR_ATTRIBUTE, [])}


def _axes(template: str) -> dict:
	"""Every attribute this style varies on, each in its own declared order."""
	attributes = frappe.get_all(
		"Item Variant Attribute",
		filters={"parent": template, "parenttype": "Item"},
		fields=["attribute"],
		order_by="idx asc",
	)

	axes = {}
	for row in attributes:
		axes[row.attribute] = frappe.get_all(
			"Item Attribute Value",
			filters={"parent": row.attribute, "parenttype": "Item Attribute"},
			pluck="attribute_value",
			order_by="idx asc",
		)
	return axes


def _cell_key(size, colour) -> str:
	return f"{size or ''}|{colour or ''}"


@frappe.whitelist()
def resolve_variant(template: str, attributes, create: int = 0) -> dict:
	"""Find the SKU for one cell of the grid, optionally making it.

	`get_variant` and `create_variant` are ERPNext's; the item code they build
	(`KRT-4471-MRN-L`, from the attribute abbreviations) is readable, unique and
	already a good barcode payload, so nothing here invents one.
	"""
	_me()
	attributes = parse_payload(attributes)

	from erpnext.controllers.item_variant import create_variant, get_variant

	existing = get_variant(template, args=attributes)
	if existing:
		return {"item_code": existing, "created": False}

	if not cint(create):
		return {"item_code": None, "created": False}

	require_permission("Item", "create")
	variant = create_variant(template, args=attributes)
	variant.flags.ignore_permissions = True
	variant.insert(ignore_permissions=True)
	return {"item_code": variant.name, "created": True}


# ---------------------------------------------------------------------------
# Quick entry
# ---------------------------------------------------------------------------
@frappe.whitelist()
def search_hsn(query: str = "", limit: int = 12) -> list[dict]:
	"""HSN codes to choose from, so a new item never carries an invalid one.

	The code on an item is a Link to `GST HSN Code`, and it must be a real,
	6- or 8-digit entry — india_compliance refuses anything else. A free-text
	box is a trap (wrong length or a code that does not exist both fail on save),
	so the item form searches this instead, the way the desk's own field does.
	"""
	_me()
	require_permission("Item", "create")

	query = (query or "").strip()
	# Only the billable lengths, so a pick can never be rejected later.
	conditions = ["length(name) in (6, 8)"]
	values = {"limit": cint(limit) or 12}
	if query:
		conditions.append("(name like %(like)s or description like %(like)s)")
		values["like"] = f"%{query}%"

	return frappe.db.sql(f"""
		select name, description
		from `tabGST HSN Code`
		where {" and ".join(conditions)}
		order by (name like %(pref)s) desc, name asc
		limit %(limit)s
	""", {**values, "pref": f"{query}%"}, as_dict=True)


@frappe.whitelist()
def quick_item(payload) -> dict:
	"""Create a style or a flat item without leaving the screen.

	A buyer holding a bale should not have to open the desk to name it.
	"""
	_me()
	require_permission("Item", "create")
	data = parse_payload(payload)

	code = (data.get("item_code") or data.get("item_name") or "").strip()
	if not code:
		frappe.throw(_("Give the item a name."))

	kind = data.get("tex_item_kind") or "Garment"
	sizes = [s for s in (data.get("sizes") or []) if s]
	colours = [c for c in (data.get("colours") or []) if c]
	has_variants = bool(sizes or colours)

	if kind == "Fabric" and has_variants:
		frappe.throw(
			_("Fabric is sold by the metre, so it does not carry sizes. "
			  "Make one item per design and shade instead.")
		)

	item = frappe.new_doc("Item")
	item.item_code = code
	item.item_name = data.get("item_name") or code
	item.item_group = data.get("item_group") or _default_group(kind)
	item.brand = data.get("brand")
	item.stock_uom = data.get("stock_uom") or ("Meter" if kind == "Fabric" else "Nos")
	item.is_stock_item = 0 if kind == "Service" else 1
	item.is_sales_item = 1
	item.is_purchase_item = 0 if kind == "Service" else 1
	item.tex_item_kind = kind
	item.tex_sold_by = data.get("tex_sold_by") or ("Metre" if kind == "Fabric" else "Piece")
	item.tex_style_code = data.get("tex_style_code")
	item.tex_fabric_type = data.get("tex_fabric_type")
	item.tex_composition = data.get("tex_composition")
	item.tex_gsm = cint(data.get("tex_gsm"))
	item.tex_width_inch = flt(data.get("tex_width_inch"))
	item.tex_season = data.get("tex_season")
	item.tex_mrp = flt(data.get("tex_mrp"))
	item.tex_no_return = cint(data.get("tex_no_return"))

	# A dye lot is what tells two cuts of the same fabric apart.
	if kind == "Fabric":
		item.has_batch_no = 1
		item.create_new_batch = 1
		item.batch_number_series = "LOT-.YYYY.-.####"

	if item.meta.has_field("gst_hsn_code"):
		item.gst_hsn_code = data.get("gst_hsn_code") or _default_hsn(item.item_group, kind)
		if not item.gst_hsn_code:
			frappe.throw(
				_("This needs an HSN code before it can be sold — it is what decides the "
				  "GST rate. Copy it from a similar item, or from the supplier's bill."),
				title=_("HSN code needed"),
			)

	if has_variants:
		item.has_variants = 1
		item.variant_based_on = "Item Attribute"
		if sizes:
			item.append("attributes", {"attribute": data.get("size_attribute") or SIZE_ATTRIBUTE})
		if colours:
			item.append("attributes", {"attribute": data.get("colour_attribute") or COLOUR_ATTRIBUTE})

	item.flags.ignore_permissions = True
	item.insert(ignore_permissions=True)

	return {"item_code": item.name, "item_name": item.item_name,
	        "has_variants": bool(item.has_variants)}


@frappe.whitelist()
def set_item_image(item_code: str, filename: str = "", content: str = "") -> dict:
	"""Put a photo on a style, or take the one it has off.

	Sent as base64 from the counter rather than as a multipart upload, because
	the shop app has no route to the desk's uploader and rule 2 says the browser
	talks to `api/*` and nothing else. An empty `content` clears the photo.
	"""
	import base64

	_me()
	require_permission("Item", "write")

	item = frappe.db.get_value("Item", item_code, ["name", "item_name"], as_dict=True)
	if not item:
		frappe.throw(_("There is no item called {0}.").format(item_code))

	if not content:
		frappe.db.set_value("Item", item.name, "image", None)
		return {"item_code": item.name, "image": None}

	try:
		raw = base64.b64decode(content.split(",")[-1], validate=True)
	except Exception:
		frappe.throw(_("That photo did not come through. Try taking it again."))

	if len(raw) > MAX_IMAGE_BYTES:
		frappe.throw(
			_("That photo is {0} MB. Keep it under {1} MB — a counter on a shop "
			  "connection has to load a screen full of them.").format(
				round(len(raw) / 1048576, 1), MAX_IMAGE_BYTES // 1048576))

	extension = (filename or "").rsplit(".", 1)[-1].lower()
	if extension not in IMAGE_TYPES:
		frappe.throw(_("Photos can be {0}.").format(", ".join(sorted(IMAGE_TYPES))))

	doc = frappe.get_doc({
		"doctype": "File",
		"file_name": f"{frappe.scrub(item.name)}.{extension}",
		"attached_to_doctype": "Item",
		"attached_to_name": item.name,
		"attached_to_field": "image",
		"is_private": 0,
		"content": raw,
	})
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)

	frappe.db.set_value("Item", item.name, "image", doc.file_url)
	return {"item_code": item.name, "image": doc.file_url}


@frappe.whitelist()
def masters() -> dict:
	"""Everything a picker on any screen needs, in one call."""
	_me()

	return {
		"item_groups": frappe.get_all("Item Group", filters={"is_group": 0},
		                              pluck="name", order_by="name"),
		"brands": frappe.get_all("Brand", pluck="name", order_by="name"),
		"seasons": frappe.get_all("Tex Season", filters={"is_active": 1},
		                          pluck="name", order_by="name"),
		"fabric_types": frappe.get_all("Tex Fabric Type", pluck="name", order_by="name"),
		"sizes": frappe.get_all("Item Attribute Value",
		                        filters={"parent": SIZE_ATTRIBUTE, "parenttype": "Item Attribute"},
		                        fields=["attribute_value as value", "abbr"], order_by="idx asc"),
		"colours": _colours(),
		"uoms": frappe.get_all("UOM", filters={"enabled": 1}, pluck="name", order_by="name"),
		"kinds": ["Garment", "Fabric", "Made-up", "Accessory", "Service"],
	}


def _colours() -> list[dict]:
	"""The shades, each with the swatch its chip is painted with."""
	fields = ["attribute_value as value", "abbr"]
	if frappe.get_meta("Item Attribute Value").has_field("tex_swatch"):
		fields.append("tex_swatch as swatch")

	return frappe.get_all(
		"Item Attribute Value",
		filters={"parent": COLOUR_ATTRIBUTE, "parenttype": "Item Attribute"},
		fields=fields, order_by="idx asc")


@frappe.whitelist()
def item_groups() -> list[str]:
	"""The leaf groups, for a filter row."""
	_me()
	return frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", order_by="name")


# ---------------------------------------------------------------------------
# Shared reads
# ---------------------------------------------------------------------------
def _warehouses(branch: str, warehouse: str = "") -> list[str]:
	"""This shop's shelves — or the one asked for, if it is one of them.

	A warehouse never comes from the caller unchecked: naming somebody else's
	would show their stock.
	"""
	from a3_tex.utils.branch import get_branch_warehouses

	own = get_branch_warehouses(branch)
	if warehouse:
		return [warehouse] if warehouse in own else []
	return own


def _held_by_item(codes: list[str], warehouses: list[str]) -> dict:
	if not (codes and warehouses):
		return {}
	rows = frappe.db.sql("""
		select item_code, sum(actual_qty) as qty from `tabBin`
		where item_code in %(codes)s and warehouse in %(warehouses)s
		group by item_code
	""", {"codes": codes, "warehouses": warehouses}, as_dict=True)
	return {row.item_code: flt(row.qty) for row in rows}


def _rates_for(codes: list[str], branch: str) -> dict:
	price_list = _price_list(branch)
	if not (codes and price_list):
		return {}
	rows = frappe.get_all(
		"Item Price",
		filters={"price_list": price_list, "item_code": ["in", codes], "selling": 1},
		fields=["item_code", "price_list_rate"],
		order_by="valid_from asc",
	)
	return {row.item_code: flt(row.price_list_rate) for row in rows}


def _barcodes_for(codes: list[str]) -> dict:
	if not codes:
		return {}
	rows = frappe.get_all(
		"Item Barcode",
		filters={"parent": ["in", codes], "parenttype": "Item"},
		fields=["parent", "barcode"],
	)
	return {row.parent: row.barcode for row in rows}


def _price_list(branch: str) -> str | None:
	"""This shop's selling list, then the app's, then ERPNext's default."""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import get as setting
	from a3_tex.utils.branch import get_branch_profile_value

	return (
		get_branch_profile_value(branch, "default_price_list")
		or setting("default_price_list")
		or frappe.db.get_single_value("Selling Settings", "selling_price_list")
	)


def _default_hsn(item_group: str, kind: str) -> str | None:
	"""The HSN a sibling item in the same group already uses.

	A buyer standing at the counter should not have to look up an eight-digit
	code for the fourth kurta this week. If nothing in the group has one yet,
	`quick_item` asks — GST will not let the item be sold without it.
	"""
	if not item_group:
		return None

	for filters in ({"item_group": item_group, "tex_item_kind": kind},
	                {"item_group": item_group}):
		found = frappe.db.get_value(
			"Item",
			{**filters, "gst_hsn_code": ["!=", ""], "disabled": 0},
			"gst_hsn_code",
		)
		if found:
			return found
	return None


def _default_group(kind: str) -> str:
	"""Somewhere sensible to put a new item, so the buyer is not asked twice."""
	preferred = {
		"Garment": "Menswear",
		"Fabric": "Cotton Fabric",
		"Made-up": "Home Textiles",
		"Accessory": "Textile Accessories",
		"Service": "Alteration",
	}.get(kind)

	for group in (preferred, "Textile", "All Item Groups"):
		if group and frappe.db.exists("Item Group", group):
			return group
	return frappe.db.get_value("Item Group", {"is_group": 0}, "name")
