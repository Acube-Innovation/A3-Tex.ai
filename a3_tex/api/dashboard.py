# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""What the shop is doing today — /tex/dashboard.

Everything here is a read. The numbers come from ERPNext's own tables; nothing
on this page is stored anywhere of our own.
"""

import frappe
from frappe.utils import flt, nowdate

from a3_tex.api import parse_payload
from a3_tex.api.staff import _me


@frappe.whitelist()
def summary(on: str | None = None) -> dict:
	"""The tiles and the lists, in one call.

	One call rather than five: a counter screen on a shop's wifi pays for every
	round trip, and these numbers are only worth reading together anyway.
	"""
	employee = _me()
	branch = employee.branch
	day = on or nowdate()

	return {
		"as_of": frappe.utils.now(),
		"day": day,
		"branch": branch,
		"tiles": _tiles(branch, day),
		"counters": _counters(branch),
		"recent_bills": _recent_bills(branch, day),
		"low_stock": _low_stock(branch),
	}


def _tiles(branch: str, day: str) -> list[dict]:
	sales = frappe.db.sql("""
		select
			count(distinct si.name) as bills,
			ifnull(sum(case when si.is_return = 0 then si.grand_total else 0 end), 0) as gross,
			ifnull(sum(case when si.is_return = 1 then -si.grand_total else 0 end), 0) as returned,
			ifnull(sum(si.grand_total), 0) as net
		from `tabSales Invoice` si
		where si.docstatus = 1 and si.posting_date = %(day)s and si.branch = %(branch)s
	""", {"day": day, "branch": branch}, as_dict=True)[0]

	open_tills = _open_till_count(branch)

	return [
		{"key": "net", "label": "Sold today", "value": flt(sales.net), "kind": "money"},
		{"key": "bills", "label": "Bills", "value": sales.bills or 0, "kind": "count"},
		{"key": "returned", "label": "Came back", "value": flt(sales.returned), "kind": "money",
		 "tone": "warn" if flt(sales.returned) else None},
		{"key": "tills", "label": "Tills open", "value": open_tills, "kind": "count",
		 "tone": "ok" if open_tills else None},
	]


def _open_till_count(branch: str) -> int:
	"""Zero until the counter ships, rather than an error on a half-built site."""
	if not frappe.db.has_column("POS Opening Entry", "tex_branch"):
		return 0
	return frappe.db.count("POS Opening Entry",
	                       {"status": "Open", "docstatus": 1, "tex_branch": branch})


def _counters(branch: str) -> list[dict]:
	"""Every till in this shop and who, if anyone, is on it."""
	if not frappe.db.has_column("POS Profile", "tex_is_tex_counter"):
		return []

	profiles = frappe.get_all(
		"POS Profile",
		filters={"tex_is_tex_counter": 1, "disabled": 0, "custom_branch": branch},
		fields=["name", "tex_counter_code as code"],
		order_by="tex_counter_code asc, name asc",
	)
	if not profiles:
		return []

	open_by_profile = {}
	if frappe.db.has_column("POS Opening Entry", "tex_branch"):
		for row in frappe.get_all(
			"POS Opening Entry",
			filters={"status": "Open", "docstatus": 1, "pos_profile": ["in", [p.name for p in profiles]]},
			fields=["name", "pos_profile", "user", "period_start_date"],
		):
			open_by_profile[row.pos_profile] = row

	out = []
	for profile in profiles:
		session = open_by_profile.get(profile.name)
		out.append({
			"counter": profile.name,
			"code": profile.code or profile.name,
			"session": session.name if session else None,
			"user": session.user if session else None,
			"since": str(session.period_start_date) if session else None,
			"is_open": bool(session),
		})
	return out


def _recent_bills(branch: str, day: str, limit: int = 8) -> list[dict]:
	rows = frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, "posting_date": day, "branch": branch},
		fields=["name", "customer_name", "grand_total", "is_return", "posting_time", "status"],
		order_by="posting_time desc",
		limit=limit,
	)
	for row in rows:
		row["kind"] = "Return" if row.is_return else "Sale"
	return rows


def _low_stock(branch: str, limit: int = 8) -> list[dict]:
	"""What is nearly gone, so somebody can reorder before a customer asks."""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import low_stock_floor
	from a3_tex.utils.branch import get_branch_warehouses

	warehouses = get_branch_warehouses(branch)
	if not warehouses:
		return []

	return frappe.db.sql("""
		select
			b.item_code, i.item_name, i.tex_size, i.tex_colour, i.tex_style_code,
			sum(b.actual_qty) as available, i.stock_uom
		from `tabBin` b
		join `tabItem` i on i.name = b.item_code
		where b.warehouse in %(warehouses)s
		  and ifnull(i.disabled, 0) = 0
		group by b.item_code, i.item_name, i.tex_size, i.tex_colour,
		         i.tex_style_code, i.stock_uom
		having available > 0 and available <= %(floor)s
		order by available asc
		limit %(limit)s
	""", {"warehouses": warehouses, "floor": low_stock_floor(), "limit": limit}, as_dict=True)
