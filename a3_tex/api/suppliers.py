# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Who the shop buys from.

GSTIN is deliberately absent from everything here. india_compliance already owns
`gstin` and `gst_category` on Supplier and on every buying document; a second
column would be a second answer to "are they registered?".
"""

import frappe
from frappe import _
from frappe.utils import flt

from a3_tex.api import parse_payload, require_permission, require_role
from a3_tex.api.staff import _me


@frappe.whitelist()
def search(query: str = "", category: str = "", limit: int = 20) -> list[dict]:
	"""Type-ahead over name, GSTIN and phone."""
	_me()
	require_permission("Supplier", "read")

	filters = {"disabled": 0}
	if category:
		filters["tex_supplier_category"] = category

	query = (query or "").strip()
	if not query:
		return frappe.get_all(
			"Supplier", filters=filters,
			fields=["name", "supplier_name", "tex_supplier_category as category",
			        "tex_credit_days as credit_days"],
			order_by="modified desc", limit=int(limit))

	return frappe.db.sql("""
		select s.name, s.supplier_name, s.tex_supplier_category as category,
		       s.tex_credit_days as credit_days
		from `tabSupplier` s
		where ifnull(s.disabled, 0) = 0
		  and (s.name like %(like)s or s.supplier_name like %(like)s
		       or ifnull(s.gstin, '') like %(like)s)
		order by s.modified desc limit %(limit)s
	""", {"like": f"%{query}%", "limit": int(limit)}, as_dict=True)


def _bill_scope(supplier: str, employee) -> dict:
	"""This shop's dealings with one supplier — never the whole chain's.

	A Kochi buyer opening a mill sees Kochi's bills and Kochi's balance, the way
	rule 5 scopes everything else. A supplier is shared across shops, but what
	is owed to them is owed by a branch.
	"""
	scope = {"supplier": supplier, "docstatus": 1}
	if frappe.get_meta("Purchase Invoice").has_field("branch"):
		scope["branch"] = employee.branch
	return scope


@frappe.whitelist()
def list_suppliers(query: str = "", page: int = 1, page_size: int = 10) -> dict:
	"""The shop's suppliers, a page at a time, each with what is owed them.

	Mirrors the customers screen: the list opens showing who is there and the
	search box narrows it, rather than a blank box that must be guessed at.
	"""
	employee = _me()
	require_permission("Supplier", "read")

	page = max(1, int(page or 1))
	page_size = max(1, min(int(page_size or 10), 100))

	filters = {"disabled": 0}
	or_filters = None
	query = (query or "").strip()
	if query:
		like = ["like", f"%{query}%"]
		or_filters = {"supplier_name": like, "name": like}
		if frappe.db.has_column("Supplier", "gstin"):
			or_filters["gstin"] = like

	fields = ["name", "supplier_name", "supplier_group",
	          "tex_supplier_category as category"]
	if frappe.db.has_column("Supplier", "gstin"):
		fields.append("gstin")

	total = len(frappe.get_all("Supplier", filters=filters, or_filters=or_filters,
	                           pluck="name", limit=0))
	rows = frappe.get_all("Supplier", filters=filters, or_filters=or_filters,
	                      fields=fields, order_by="supplier_name asc",
	                      limit_start=(page - 1) * page_size, limit_page_length=page_size)

	# The pending figure per row, so the list carries a balance without a click.
	branch_col = frappe.get_meta("Purchase Invoice").has_field("branch")
	for row in rows:
		conds = "supplier = %(s)s and docstatus = 1"
		args = {"s": row["name"]}
		if branch_col:
			conds += " and branch = %(b)s"
			args["b"] = employee.branch
		row["pending"] = flt(frappe.db.sql(
			f"select ifnull(sum(outstanding_amount), 0) from `tabPurchase Invoice` "
			f"where {conds}", args)[0][0])

	return {"rows": rows, "total": total, "page": page,
	        "pages": max(1, -(-total // page_size))}


@frappe.whitelist()
def summary(supplier: str) -> dict:
	"""Total billed, paid and pending for this shop with this supplier."""
	employee = _me()
	require_permission("Purchase Invoice", "read")

	scope = _bill_scope(supplier, employee)
	where = " and ".join(f"{k} = %({k})s" for k in scope)

	total = flt(frappe.db.sql(
		f"select ifnull(sum(grand_total), 0) from `tabPurchase Invoice` "
		f"where {where} and ifnull(is_return, 0) = 0", scope)[0][0])
	returned = flt(frappe.db.sql(
		f"select ifnull(sum(abs(grand_total)), 0) from `tabPurchase Invoice` "
		f"where {where} and is_return = 1", scope)[0][0])
	pending = flt(frappe.db.sql(
		f"select ifnull(sum(outstanding_amount), 0) from `tabPurchase Invoice` "
		f"where {where}", scope)[0][0])

	return {
		"supplier": supplier,
		"bills": frappe.db.count("Purchase Invoice", scope),
		"total": total,
		"returned": returned,
		"pending": pending,
		"paid": max(total - returned - pending, 0.0),
	}


@frappe.whitelist()
def supplier_bills(supplier: str, page: int = 1, page_size: int = 8) -> dict:
	"""This supplier's bills at this shop, newest first, a page at a time."""
	employee = _me()
	require_permission("Purchase Invoice", "read")

	page = max(1, int(page or 1))
	page_size = max(1, min(int(page_size or 8), 50))

	scope = _bill_scope(supplier, employee)
	total = frappe.db.count("Purchase Invoice", scope)
	rows = frappe.get_all(
		"Purchase Invoice", filters=scope,
		fields=["name", "bill_no", "posting_date", "grand_total",
		        "outstanding_amount", "is_return", "status"],
		order_by="posting_date desc, creation desc",
		limit_start=(page - 1) * page_size, limit_page_length=page_size)
	for row in rows:
		row["kind"] = "Debit note" if row.get("is_return") else "Bill"

	return {"rows": rows, "total": total, "page": page,
	        "pages": max(1, -(-total // page_size))}


@frappe.whitelist()
def export_bills(supplier: str):
	"""Every bill for this supplier at this shop, as a spreadsheet to download.

	A GET that streams a file: the screen points a link at it, the browser saves
	it. Guarded like every read here — the branch on the bills is this buyer's.
	"""
	employee = _me()
	require_permission("Purchase Invoice", "read")

	from frappe.utils.xlsxutils import make_xlsx

	scope = _bill_scope(supplier, employee)
	rows = frappe.get_all(
		"Purchase Invoice", filters=scope,
		fields=["name", "bill_no", "posting_date", "grand_total",
		        "outstanding_amount", "is_return", "status"],
		order_by="posting_date desc, creation desc", limit=0)

	name = frappe.db.get_value("Supplier", supplier, "supplier_name") or supplier
	data = [["Document", "Their bill no", "Date", "Amount", "Outstanding",
	         "Kind", "Status"]]
	for row in rows:
		data.append([
			row.name, row.bill_no or "", str(row.posting_date or ""),
			flt(row.grand_total), flt(row.outstanding_amount),
			"Debit note" if row.is_return else "Bill", row.status or "",
		])

	xlsx = make_xlsx(data, "Bills")
	safe = "".join(c if c.isalnum() else "-" for c in name).strip("-") or "supplier"
	frappe.response["filename"] = f"{safe}-bills.xlsx"
	frappe.response["filecontent"] = xlsx.getvalue()
	frappe.response["type"] = "binary"


@frappe.whitelist()
def profile(supplier: str) -> dict:
	"""What this supplier is, and what the shop has done with them."""
	_me()
	require_permission("Supplier", "read")

	fields = ["name", "supplier_name", "supplier_group", "tex_supplier_category as category",
	          "tex_credit_days as credit_days", "tex_lead_time_days as lead_time_days",
	          "tex_accepts_returns as accepts_returns",
	          "tex_return_window_days as return_window_days",
	          "tex_default_transporter as transporter"]
	if frappe.db.has_column("Supplier", "gstin"):
		fields.append("gstin")

	row = frappe.db.get_value("Supplier", supplier, fields, as_dict=True)
	if not row:
		frappe.throw(_("There is no supplier called {0}.").format(supplier))

	row["recent"] = frappe.get_all(
		"Purchase Invoice",
		filters={"supplier": supplier, "docstatus": 1},
		fields=["name", "bill_no", "posting_date", "grand_total", "is_return", "status"],
		order_by="posting_date desc", limit=8)

	row["bought"] = frappe.db.sql("""
		select ifnull(sum(grand_total), 0) from `tabPurchase Invoice`
		where supplier = %(s)s and docstatus = 1 and ifnull(is_return, 0) = 0
	""", {"s": supplier})[0][0]

	row["returned"] = frappe.db.sql("""
		select ifnull(sum(abs(grand_total)), 0) from `tabPurchase Invoice`
		where supplier = %(s)s and docstatus = 1 and is_return = 1
	""", {"s": supplier})[0][0]

	row["outstanding"] = frappe.db.sql("""
		select ifnull(sum(outstanding_amount), 0) from `tabPurchase Invoice`
		where supplier = %(s)s and docstatus = 1
	""", {"s": supplier})[0][0]

	row["top_styles"] = frappe.db.sql("""
		select i.tex_style_code as style, i.item_name, sum(pii.qty) as qty
		from `tabPurchase Invoice Item` pii
		join `tabPurchase Invoice` pi on pi.name = pii.parent
		join `tabItem` i on i.name = pii.item_code
		where pi.supplier = %(s)s and pi.docstatus = 1 and ifnull(pi.is_return, 0) = 0
		group by i.tex_style_code, i.item_name
		order by qty desc limit 6
	""", {"s": supplier}, as_dict=True)

	return row


@frappe.whitelist()
def save(payload) -> dict:
	"""Add or update a supplier without leaving the purchase screen."""
	_me()
	require_role("Tex Purchase Officer", "Tex Branch Manager")
	data = parse_payload(payload)

	name = (data.get("supplier_name") or "").strip()
	if not name:
		frappe.throw(_("Give the supplier a name."))

	existing = data.get("supplier")
	if existing:
		require_permission("Supplier", "write")
		doc = frappe.get_doc("Supplier", existing)
	else:
		require_permission("Supplier", "create")
		doc = frappe.new_doc("Supplier")
		doc.supplier_group = (data.get("supplier_group")
		                      or frappe.db.get_value("Supplier Group", {"is_group": 0}, "name"))

	doc.supplier_name = name
	doc.tex_supplier_category = data.get("category")
	doc.tex_credit_days = data.get("credit_days") or 0
	doc.tex_lead_time_days = data.get("lead_time_days") or 0
	doc.tex_accepts_returns = 1 if data.get("accepts_returns") else 0
	doc.tex_return_window_days = data.get("return_window_days") or 0

	# GSTIN belongs to india_compliance's own field; validate it first so the
	# refusal is in English rather than a regex failure at save time.
	gstin = (data.get("gstin") or "").strip().upper()
	if gstin and doc.meta.has_field("gstin"):
		_check_gstin(gstin)
		doc.gstin = gstin
		if doc.meta.has_field("gst_category"):
			doc.gst_category = "Registered Regular"

	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save(ignore_permissions=True)
	return profile(doc.name)


def _check_gstin(gstin: str):
	"""Fifteen characters, state code first. Said plainly, before the regex."""
	if len(gstin) != 15:
		frappe.throw(
			_("A GSTIN is 15 characters. {0} has {1}.").format(gstin, len(gstin)),
			title=_("That GSTIN is not right"),
		)
	if not gstin[:2].isdigit():
		frappe.throw(
			_("A GSTIN starts with the two-digit state code. {0} does not.").format(gstin),
			title=_("That GSTIN is not right"),
		)


@frappe.whitelist()
def categories() -> list[str]:
	_me()
	meta = frappe.get_meta("Supplier")
	field = meta.get_field("tex_supplier_category")
	return [option for option in (field.options or "").split("\n") if option] if field else []
