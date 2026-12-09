# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""What is on the shelves, and moving it about.

An operational layer over ERPNext, not a second stock engine. Every quantity on
this page is read from `tabBin` and the stock ledger. Nothing here writes a
quantity anywhere: a transfer is a Stock Entry, a count is a Stock
Reconciliation, an ask for more is a Material Request, and each of those is
ERPNext's document doing ERPNext's work.

That sentence is A3 Retail's, and it is repeated here on purpose. It is the line
that stops a stock screen turning into a second set of books.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, nowdate

from a3_tex.api import parse_payload, require_permission, require_role
from a3_tex.api.staff import _me


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------
@frappe.whitelist()
def bootstrap() -> dict:
	employee = _me()
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		low_stock_floor,
	)
	from a3_tex.api.catalogue import masters
	from a3_tex.utils.branch import get_branch_profile, get_branch_warehouses

	profile = get_branch_profile(employee.branch)

	return {
		"branch": employee.branch,
		"warehouses": get_branch_warehouses(employee.branch),
		"default_warehouse": profile.default_warehouse if profile else None,
		"damaged_warehouse": profile.damaged_warehouse if profile else None,
		"low_stock_floor": low_stock_floor(),
		"masters": masters(),
		"can_move": _may("Stock Entry"),
		"can_count": _may("Stock Reconciliation"),
		"can_request": _may("Material Request"),
	}


@frappe.whitelist()
def live_stock(query: str = "", kind: str = "", item_group: str = "",
               warehouse: str = "", low_only: int = 0,
               page: int = 1, page_size: int = 50) -> dict:
	"""One row per item per shelf, straight off `tabBin`."""
	employee = _me()
	require_permission("Bin", "read")

	warehouses = _warehouses(employee.branch, warehouse)
	if not warehouses:
		return {"rows": [], "total": 0, "page": 1, "pages": 1}

	page, page_size = max(cint(page), 1), min(cint(page_size) or 50, 200)
	conditions, values = _filters(query, kind, item_group)
	values.update({"warehouses": warehouses, "limit": page_size,
	               "start": (page - 1) * page_size})

	having = ""
	if cint(low_only):
		from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
			low_stock_floor,
		)

		values["floor"] = low_stock_floor()
		having = "having available > 0 and available <= %(floor)s"

	rows = frappe.db.sql(f"""
		select
			b.item_code, i.item_name, i.item_group, i.brand, i.stock_uom,
			i.tex_size, i.tex_colour, i.tex_style_code, i.tex_item_kind, i.tex_mrp,
			i.variant_of,
			sum(b.actual_qty) as available,
			sum(b.reserved_qty) as reserved,
			sum(b.stock_value) as value
		from `tabBin` b
		join `tabItem` i on i.name = b.item_code
		where b.warehouse in %(warehouses)s and ifnull(i.disabled, 0) = 0 {conditions}
		group by b.item_code, i.item_name, i.item_group, i.brand, i.stock_uom,
		         i.tex_size, i.tex_colour, i.tex_style_code, i.tex_item_kind,
		         i.tex_mrp, i.variant_of
		{having}
		order by available desc, i.item_name asc
		limit %(start)s, %(limit)s
	""", values, as_dict=True)

	total = frappe.db.sql(f"""
		select count(distinct b.item_code)
		from `tabBin` b join `tabItem` i on i.name = b.item_code
		where b.warehouse in %(warehouses)s and ifnull(i.disabled, 0) = 0 {conditions}
	""", values)[0][0]

	return {"rows": rows, "total": total, "page": page,
	        "pages": max(1, -(-total // page_size))}


@frappe.whitelist()
def by_style(query: str = "", item_group: str = "", warehouse: str = "") -> list[dict]:
	"""The shelf as a shop pictures it: a style, with its sizes across.

	The same shape `catalogue.variant_grid` returns, so one component draws the
	counter's picker, the buyer's order and this.
	"""
	employee = _me()
	require_permission("Bin", "read")

	warehouses = _warehouses(employee.branch, warehouse)
	if not warehouses:
		return []

	conditions, values = _filters(query, "", item_group)
	values["warehouses"] = warehouses

	rows = frappe.db.sql(f"""
		select
			i.variant_of as template, i.tex_size as size, i.tex_colour as colour,
			b.item_code, sum(b.actual_qty) as available
		from `tabBin` b
		join `tabItem` i on i.name = b.item_code
		where b.warehouse in %(warehouses)s and ifnull(i.variant_of, '') != ''
		  and ifnull(i.disabled, 0) = 0 {conditions}
		group by i.variant_of, i.tex_size, i.tex_colour, b.item_code
		having available != 0
		order by i.variant_of
	""", values, as_dict=True)

	styles: dict[str, dict] = {}
	for row in rows:
		style = styles.get(row.template)
		if not style:
			head = frappe.db.get_value(
				"Item", row.template, ["item_name", "tex_style_code", "brand"],
				as_dict=True) or frappe._dict()
			style = styles[row.template] = {
				"template": row.template,
				"item_name": head.item_name or row.template,
				"style_code": head.tex_style_code,
				"brand": head.brand,
				"sizes": [], "colours": [], "cells": {}, "total": 0.0,
			}
		if row.size and row.size not in style["sizes"]:
			style["sizes"].append(row.size)
		if row.colour and row.colour not in style["colours"]:
			style["colours"].append(row.colour)
		style["cells"][f"{row.size or ''}|{row.colour or ''}"] = {
			"item_code": row.item_code, "available": flt(row.available)}
		style["total"] += flt(row.available)

	order = _size_order()
	for style in styles.values():
		style["sizes"].sort(key=lambda size: order.get(size, 999))
		style["colours"].sort()

	return sorted(styles.values(), key=lambda style: -style["total"])


@frappe.whitelist()
def kpis() -> dict:
	"""Four numbers a shop manager glances at."""
	employee = _me()
	require_permission("Bin", "read")

	warehouses = _warehouses(employee.branch)
	if not warehouses:
		return {}

	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		low_stock_floor,
	)

	row = frappe.db.sql("""
		select
			count(distinct b.item_code) as item_lines,
			ifnull(sum(b.actual_qty), 0) as pieces,
			ifnull(sum(b.stock_value), 0) as value
		from `tabBin` b join `tabItem` i on i.name = b.item_code
		where b.warehouse in %(warehouses)s and ifnull(i.disabled, 0) = 0
	""", {"warehouses": warehouses}, as_dict=True)[0]

	low = frappe.db.sql("""
		select count(*) from (
			select b.item_code, sum(b.actual_qty) as available
			from `tabBin` b join `tabItem` i on i.name = b.item_code
			where b.warehouse in %(warehouses)s and ifnull(i.disabled, 0) = 0
			group by b.item_code having available > 0 and available <= %(floor)s
		) as short
	""", {"warehouses": warehouses, "floor": low_stock_floor()})[0][0]

	return {
		"lines": row.item_lines or 0,
		"pieces": flt(row.pieces),
		"value": flt(row.value),
		"low": low or 0,
	}


@frappe.whitelist()
def movements(days: int = 7, limit: int = 40) -> list[dict]:
	"""What has moved lately, across the shop."""
	employee = _me()
	require_permission("Stock Ledger Entry", "read")

	warehouses = _warehouses(employee.branch)
	if not warehouses:
		return []

	from frappe.utils import add_days

	return frappe.db.sql("""
		select
			sle.posting_datetime, sle.item_code, i.item_name, i.tex_size, i.tex_colour,
			sle.warehouse, sle.actual_qty, sle.voucher_type, sle.voucher_no
		from `tabStock Ledger Entry` sle
		join `tabItem` i on i.name = sle.item_code
		where sle.warehouse in %(warehouses)s and sle.is_cancelled = 0
		  and sle.posting_datetime >= %(since)s
		order by sle.posting_datetime desc
		limit %(limit)s
	""", {"warehouses": warehouses, "limit": int(limit),
	      "since": f"{add_days(nowdate(), -int(days))} 00:00:00"}, as_dict=True)


@frappe.whitelist()
def search_items(query: str = "", limit: int = 20) -> list[dict]:
	"""Find a specific SKU — a ledger is always about one thing."""
	employee = _me()
	require_permission("Item", "read")

	query = (query or "").strip()
	if len(query) < 2:
		return []

	warehouses = _warehouses(employee.branch)
	rows = frappe.db.sql("""
		select i.name as item_code, i.item_name, i.stock_uom, i.tex_size, i.tex_colour,
		       i.tex_style_code, i.has_batch_no
		from `tabItem` i
		left join `tabItem Barcode` bc on bc.parent = i.name
		where ifnull(i.disabled, 0) = 0 and ifnull(i.has_variants, 0) = 0
		  and (i.name like %(like)s or i.item_name like %(like)s
		       or i.tex_style_code like %(like)s or bc.barcode = %(exact)s)
		group by i.name
		order by i.item_name limit %(limit)s
	""", {"like": f"%{query}%", "exact": query, "limit": int(limit)}, as_dict=True)

	held = {}
	if rows and warehouses:
		for row in frappe.db.sql("""
			select item_code, sum(actual_qty) as qty from `tabBin`
			where item_code in %(codes)s and warehouse in %(warehouses)s
			group by item_code
		""", {"codes": [r.item_code for r in rows], "warehouses": warehouses},
		                         as_dict=True):
			held[row.item_code] = flt(row.qty)

	for row in rows:
		row["available"] = held.get(row.item_code, 0)
	return rows


# ---------------------------------------------------------------------------
# Moving it
# ---------------------------------------------------------------------------
@frappe.whitelist()
def move_stock(payload) -> dict:
	"""Shelf to shelf — a Stock Entry, never a Bin write."""
	employee = _me()
	require_role("Tex Store Keeper", "Tex Branch Manager", "Tex Purchase Officer")
	require_permission("Stock Entry", "create")

	data = parse_payload(payload)
	source = data.get("from_warehouse")
	target = data.get("to_warehouse")
	items = data.get("items") or []

	own = _warehouses(employee.branch)
	for warehouse in (source, target):
		if warehouse and warehouse not in own:
			frappe.throw(_("{0} is not one of this shop's warehouses.").format(warehouse),
			             frappe.PermissionError)
	if not (source and target):
		frappe.throw(_("Say which shelf it is coming off and which it is going on."))
	if source == target:
		frappe.throw(_("Those are the same shelf."))
	if not items:
		frappe.throw(_("Nothing to move."))

	entry = frappe.new_doc("Stock Entry")
	entry.stock_entry_type = "Material Transfer"
	entry.company = _company(employee.branch)
	entry.posting_date = nowdate()
	entry.set_posting_time = 1
	for row in items:
		line = entry.append("items", {
			"item_code": row.get("item_code"),
			"qty": flt(row.get("qty")),
			"s_warehouse": source,
			"t_warehouse": target,
		})
		if row.get("batch_no"):
			line.use_serial_batch_fields = 1
			line.batch_no = row["batch_no"]

	entry.flags.ignore_permissions = True
	entry.insert(ignore_permissions=True)
	entry.submit()
	return {"entry": entry.name, "moved": len(entry.items)}


@frappe.whitelist()
def write_off(payload) -> dict:
	"""Damaged or lost: off the selling shelf, onto the damaged one."""
	employee = _me()
	require_role("Tex Store Keeper", "Tex Branch Manager")

	from a3_tex.utils.branch import get_branch_profile_value

	data = parse_payload(payload)
	damaged = get_branch_profile_value(employee.branch, "damaged_warehouse")
	if not damaged:
		frappe.throw(
			_("This shop has no damaged-goods shelf set up, so there is nowhere to "
			  "put these. Ask a manager."))

	return move_stock({
		"from_warehouse": data.get("from_warehouse")
		                  or get_branch_profile_value(employee.branch, "default_warehouse"),
		"to_warehouse": damaged,
		"items": data.get("items") or [],
	})


@frappe.whitelist()
def adjust_stock(payload) -> dict:
	"""A physical count — a Stock Reconciliation, which is what one is."""
	employee = _me()
	require_role("Tex Store Keeper", "Tex Branch Manager")
	require_permission("Stock Reconciliation", "create")

	data = parse_payload(payload)
	warehouse = data.get("warehouse")
	if warehouse not in _warehouses(employee.branch):
		frappe.throw(_("{0} is not one of this shop's warehouses.").format(warehouse),
		             frappe.PermissionError)

	counted = [row for row in (data.get("items") or []) if row.get("item_code")]
	if not counted:
		frappe.throw(_("Nothing was counted."))

	doc = frappe.new_doc("Stock Reconciliation")
	doc.purpose = "Stock Reconciliation"
	doc.company = _company(employee.branch)
	doc.posting_date = nowdate()
	doc.set_posting_time = 1
	if doc.meta.has_field("expense_account"):
		doc.expense_account = _difference_account(doc.company)

	for row in counted:
		line = doc.append("items", {
			"item_code": row["item_code"],
			"warehouse": warehouse,
			"qty": flt(row.get("qty")),
		})
		if row.get("batch_no"):
			line.batch_no = row["batch_no"]

	doc.flags.ignore_permissions = True
	try:
		doc.insert(ignore_permissions=True)
		doc.submit()
	except frappe.ValidationError as error:
		# ERPNext refuses a reconciliation whose every line already matches.
		if "EmptyStockReconciliationItems" in str(type(error)) \
				or "no difference" in str(error).lower():
			frappe.throw(
				_("The count matches what the shop already has — nothing to adjust."))
		raise

	return {"entry": doc.name, "counted": len(doc.items)}


@frappe.whitelist()
def request_procurement(payload) -> dict:
	"""Ask head office to buy more — a Material Request."""
	employee = _me()
	require_permission("Material Request", "create")

	data = parse_payload(payload)
	items = data.get("items") or []
	if not items:
		frappe.throw(_("Nothing to ask for."))

	from a3_tex.utils.branch import get_branch_profile_value
	from frappe.utils import add_days

	request = frappe.new_doc("Material Request")
	request.material_request_type = "Purchase"
	request.company = _company(employee.branch)
	request.transaction_date = nowdate()
	request.schedule_date = add_days(nowdate(), 7)

	warehouse = get_branch_profile_value(employee.branch, "default_warehouse")
	for row in items:
		request.append("items", {
			"item_code": row.get("item_code"),
			"qty": flt(row.get("qty")) or 1,
			"warehouse": warehouse,
			"schedule_date": add_days(nowdate(), 7),
		})

	request.flags.ignore_permissions = True
	request.insert(ignore_permissions=True)
	request.submit()
	return {"request": request.name, "lines": len(request.items)}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _warehouses(branch: str, warehouse: str = "") -> list[str]:
	from a3_tex.utils.branch import get_branch_warehouses

	own = get_branch_warehouses(branch)
	if warehouse:
		return [warehouse] if warehouse in own else []
	return own


def _filters(query: str, kind: str, item_group: str) -> tuple:
	conditions, values = "", {}
	query = (query or "").strip()
	if query:
		conditions += (" and (i.name like %(like)s or i.item_name like %(like)s"
		               " or i.tex_style_code like %(like)s or i.brand like %(like)s)")
		values["like"] = f"%{query}%"
	if kind:
		conditions += " and i.tex_item_kind = %(kind)s"
		values["kind"] = kind
	if item_group:
		conditions += " and i.item_group = %(group)s"
		values["group"] = item_group
	return conditions, values


def _size_order() -> dict:
	values = frappe.get_all(
		"Item Attribute Value",
		filters={"parent": "Tex Size", "parenttype": "Item Attribute"},
		pluck="attribute_value", order_by="idx asc")
	return {value: index for index, value in enumerate(values)}


def _company(branch: str) -> str:
	from a3_tex.utils.branch import get_branch_profile_value

	return (get_branch_profile_value(branch, "company")
	        or frappe.db.get_single_value("Global Defaults", "default_company"))


def _difference_account(company: str) -> str | None:
	return (frappe.db.get_value("Company", company, "stock_adjustment_account")
	        or frappe.db.get_value(
		        "Account",
		        {"company": company, "account_type": "Stock Adjustment", "is_group": 0},
		        "name"))


def _may(doctype: str) -> bool:
	return bool(frappe.has_permission(doctype, "create"))
