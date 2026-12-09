# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The stock ledger, for the person at the counter.

ERPNext has a stock ledger; what it does not have is a way for a shop assistant
to answer "where did the six maroon larges go?" without opening the desk. This
puts opening, every movement, and closing on one screen, each row clickable
through to the document behind it.

It reads. Nothing here writes a quantity anywhere — the movements themselves are
`api/stock.py`, and even there it is a Stock Entry or a Stock Reconciliation
doing the work.

Two things about this that look like details and are not:

  * **The running balance is accumulated here, in Python.** The obvious column,
    `qty_after_transaction`, is only correct per `(item, warehouse)` pair. The
    moment somebody unticks the warehouse filter — which is the most useful
    thing they can do — that column starts telling a story about one shelf while
    the rows on screen come from several. It would look right and be wrong.
  * **Everything orders and ranges on `posting_datetime`**, which carries an
    index. `posting_date` does not, and a shop with a year of movements notices.
"""

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, getdate, nowdate

from a3_tex.api import require_permission
from a3_tex.api.staff import _me

# Where the other party's name lives, per kind of movement.
PARTY_FIELDS = {
	"Sales Invoice": ("customer_name", _("Sold to")),
	"Delivery Note": ("customer_name", _("Delivered to")),
	"Purchase Invoice": ("supplier_name", _("Bought from")),
	"Purchase Receipt": ("supplier_name", _("Received from")),
	"Stock Entry": ("stock_entry_type", _("Moved")),
	"Stock Reconciliation": ("purpose", _("Counted")),
}

# What a movement is called on screen, rather than by doctype — and it depends
# on which way the goods went. A refund is a Sales Invoice too, and a line
# reading "Sold" beside a quantity coming *in* is how a stock ledger stops being
# believed. (going out, coming in)
MOVEMENT_NAMES = {
	"Sales Invoice": (_("Sold"), _("Came back")),
	"POS Invoice": (_("Sold"), _("Came back")),
	"Delivery Note": (_("Delivered"), _("Came back")),
	"Purchase Invoice": (_("Sent back"), _("Bought")),
	"Purchase Receipt": (_("Sent back"), _("Received")),
	"Stock Entry": (_("Moved out"), _("Moved in")),
	"Stock Reconciliation": (_("Counted"), _("Counted")),
}


def _movement_name(voucher_type: str, qty: float) -> str:
	names = MOVEMENT_NAMES.get(voucher_type)
	if not names:
		return voucher_type
	return names[1] if qty > 0 else names[0]


@frappe.whitelist()
def item_ledger(item_code: str, warehouse: str = "", from_date: str = "",
                to_date: str = "", batch_no: str = "",
                page: int = 1, page_size: int = 100) -> dict:
	"""Opening, every movement, closing — for one item."""
	employee = _me()
	require_permission("Stock Ledger Entry", "read")

	warehouses = _warehouses(employee.branch, warehouse)
	if not warehouses:
		frappe.throw(_("This shop has no warehouses set up yet. Ask a manager."))

	from_date = from_date or str(add_months(nowdate(), -3))
	to_date = to_date or nowdate()
	page, page_size = max(cint(page), 1), min(cint(page_size) or 100, 500)

	item = frappe.db.get_value(
		"Item", item_code,
		["name as item_code", "item_name", "stock_uom", "item_group", "brand",
		 "tex_size", "tex_colour", "tex_style_code", "tex_item_kind", "has_batch_no"],
		as_dict=True)
	if not item:
		frappe.throw(_("There is no item called {0}.").format(item_code))

	conditions, values = _conditions(item_code, warehouses, batch_no)
	opening = _opening(conditions, values, from_date)

	values.update({"from": _start(from_date), "to": _end(to_date)})
	total = frappe.db.sql(f"""
		select count(*) from `tabStock Ledger Entry` sle
		where {conditions} and sle.posting_datetime between %(from)s and %(to)s
	""", values)[0][0]

	values.update({"limit": page_size, "start": (page - 1) * page_size})
	rows = frappe.db.sql(f"""
		select
			sle.name, sle.posting_datetime, sle.warehouse, sle.batch_no,
			sle.actual_qty, sle.valuation_rate, sle.stock_value_difference,
			sle.voucher_type, sle.voucher_no
		from `tabStock Ledger Entry` sle
		where {conditions} and sle.posting_datetime between %(from)s and %(to)s
		order by sle.posting_datetime asc, sle.creation asc
		limit %(start)s, %(limit)s
	""", values, as_dict=True)

	# Anything before this page, so the running balance starts in the right place.
	carried = opening
	if page > 1:
		values["page_start"] = _start(from_date)
		before = frappe.db.sql(f"""
			select ifnull(sum(sle.actual_qty), 0) as qty,
			       ifnull(sum(sle.stock_value_difference), 0) as value
			from `tabStock Ledger Entry` sle
			where {conditions} and sle.posting_datetime between %(page_start)s and %(to)s
			order by sle.posting_datetime asc, sle.creation asc
			limit %(start)s
		""", values, as_dict=True)[0]
		carried = {"qty": flt(opening["qty"]) + flt(before.qty),
		           "value": flt(opening["value"]) + flt(before.value)}

	parties = _parties(rows)
	balance = flt(carried["qty"])
	value = flt(carried["value"])
	moved_in = moved_out = 0.0

	out = []
	for row in rows:
		qty = flt(row.actual_qty)
		balance += qty
		value += flt(row.stock_value_difference)
		moved_in += qty if qty > 0 else 0
		moved_out += -qty if qty < 0 else 0

		out.append({
			"datetime": str(row.posting_datetime),
			"what": _movement_name(row.voucher_type, qty),
			"voucher_type": row.voucher_type,
			"voucher_no": row.voucher_no,
			"party": parties.get((row.voucher_type, row.voucher_no)),
			"warehouse": row.warehouse,
			"batch_no": row.batch_no,
			"qty_in": qty if qty > 0 else None,
			"qty_out": -qty if qty < 0 else None,
			"balance": balance,
			"rate": flt(row.valuation_rate),
			"value_change": flt(row.stock_value_difference),
			"value": value,
			"url": _voucher_url(row.voucher_type, row.voucher_no),
		})

	closing = _closing(conditions, values, to_date)

	return {
		"item": item,
		"filters": {"warehouse": warehouse, "warehouses": warehouses,
		            "from_date": from_date, "to_date": to_date, "batch_no": batch_no},
		"opening": opening,
		"rows": out,
		"closing": closing,
		"totals": {"in": moved_in, "out": moved_out,
		           "net": moved_in - moved_out},
		"page": page,
		"pages": max(1, -(-total // page_size)),
		"total": total,
		"showing": len(out),
	}


@frappe.whitelist()
def batches(item_code: str, warehouse: str = "") -> list[dict]:
	"""Which dye lots are on the shelf — the question fabric actually raises."""
	employee = _me()
	require_permission("Stock Ledger Entry", "read")

	warehouses = _warehouses(employee.branch, warehouse)
	if not warehouses:
		return []

	return frappe.db.sql("""
		select sle.batch_no, sle.warehouse, sum(sle.actual_qty) as available,
		       max(sle.posting_datetime) as last_moved
		from `tabStock Ledger Entry` sle
		where sle.item_code = %(item)s and sle.warehouse in %(warehouses)s
		  and sle.is_cancelled = 0 and ifnull(sle.batch_no, '') != ''
		group by sle.batch_no, sle.warehouse
		having available > 0
		order by sle.batch_no
	""", {"item": item_code, "warehouses": warehouses}, as_dict=True)


@frappe.whitelist()
def export_rows(item_code: str, warehouse: str = "", from_date: str = "",
                to_date: str = "", batch_no: str = "") -> list[list]:
	"""The same ledger, flat, for somebody who wants it in a spreadsheet."""
	# `item_ledger` guards too, but a guard has to be visible in the function that
	# carries the decorator — `setup/audit.py` reads the source, and an endpoint
	# whose permission check is one call away is an endpoint nobody can review.
	_me()
	require_permission("Stock Ledger Entry", "read")

	data = item_ledger(item_code, warehouse, from_date, to_date, batch_no,
	                   page=1, page_size=500)

	rows = [["Date", "What", "Document", "Who", "Warehouse", "Lot",
	         "In", "Out", "Balance", "Rate", "Value"]]
	rows.append([data["filters"]["from_date"], "Opening", "", "", "", "",
	             "", "", data["opening"]["qty"], "", data["opening"]["value"]])
	for row in data["rows"]:
		rows.append([
			row["datetime"], row["what"], row["voucher_no"], row["party"] or "",
			row["warehouse"], row["batch_no"] or "",
			row["qty_in"] or "", row["qty_out"] or "",
			row["balance"], row["rate"], row["value"],
		])
	rows.append([data["filters"]["to_date"], "Closing", "", "", "", "",
	             data["totals"]["in"], data["totals"]["out"],
	             data["closing"]["qty"], "", data["closing"]["value"]])
	return rows


# ---------------------------------------------------------------------------
# The arithmetic
# ---------------------------------------------------------------------------
def _conditions(item_code: str, warehouses: list[str], batch_no: str) -> tuple:
	conditions = ["sle.item_code = %(item)s", "sle.warehouse in %(warehouses)s",
	              "sle.is_cancelled = 0"]
	values = {"item": item_code, "warehouses": warehouses}
	if batch_no:
		conditions.append("sle.batch_no = %(batch)s")
		values["batch"] = batch_no
	return " and ".join(conditions), values


def _opening(conditions: str, values: dict, from_date: str) -> dict:
	"""What was on the shelf before the window opened.

	One aggregate, not a `qty_after_transaction` read: that column is per
	warehouse, and this may be summing several.
	"""
	row = frappe.db.sql(f"""
		select ifnull(sum(sle.actual_qty), 0) as qty,
		       ifnull(sum(sle.stock_value_difference), 0) as value
		from `tabStock Ledger Entry` sle
		where {conditions} and sle.posting_datetime < %(before)s
	""", {**values, "before": _start(from_date)}, as_dict=True)[0]

	qty, value = flt(row.qty), flt(row.value)
	return {"qty": qty, "value": value, "rate": (value / qty) if qty else 0.0}


def _closing(conditions: str, values: dict, to_date: str) -> dict:
	row = frappe.db.sql(f"""
		select ifnull(sum(sle.actual_qty), 0) as qty,
		       ifnull(sum(sle.stock_value_difference), 0) as value
		from `tabStock Ledger Entry` sle
		where {conditions} and sle.posting_datetime <= %(until)s
	""", {**values, "until": _end(to_date)}, as_dict=True)[0]

	qty, value = flt(row.qty), flt(row.value)
	return {"qty": qty, "value": value, "rate": (value / qty) if qty else 0.0}


def _parties(rows: list[dict]) -> dict:
	"""Who each movement was with — one query per kind, never one per row."""
	by_type: dict[str, set] = {}
	for row in rows:
		by_type.setdefault(row.voucher_type, set()).add(row.voucher_no)

	found = {}
	for voucher_type, names in by_type.items():
		field = PARTY_FIELDS.get(voucher_type)
		if not field or not frappe.db.exists("DocType", voucher_type):
			continue
		fieldname = field[0]
		if not frappe.db.has_column(voucher_type, fieldname):
			continue

		for row in frappe.get_all(voucher_type, filters={"name": ["in", list(names)]},
		                          fields=["name", fieldname]):
			found[(voucher_type, row["name"])] = row.get(fieldname)
	return found


def _voucher_url(voucher_type: str, voucher_no: str) -> str | None:
	"""Straight to the document behind the row.

	The shop's own screens where there is one; ERPNext's print route otherwise.
	There is no second print system here.
	"""
	from urllib.parse import urlencode

	shop_pages = {
		"Sales Invoice": "/tex/bills?bill=",
		"Purchase Receipt": "/tex/purchases?doc=",
		"Purchase Invoice": "/tex/purchases?doc=",
	}
	if voucher_type in shop_pages:
		return shop_pages[voucher_type] + voucher_no

	return "/api/method/frappe.utils.print_format.download_pdf?" + urlencode(
		{"doctype": voucher_type, "name": voucher_no})


def _warehouses(branch: str, warehouse: str = "") -> list[str]:
	"""This shop's shelves — or the one asked for, if it is one of them."""
	from a3_tex.utils.branch import get_branch_warehouses

	own = get_branch_warehouses(branch)
	if warehouse:
		return [warehouse] if warehouse in own else []
	return own


def _start(day: str) -> str:
	return f"{getdate(day)} 00:00:00"


def _end(day: str) -> str:
	return f"{getdate(day)} 23:59:59"
