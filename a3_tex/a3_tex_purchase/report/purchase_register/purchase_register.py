# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Every supplier bill, with the input tax on it."""

from a3_tex.reporting import add_total_row, col, run_query

COLUMNS = [
	col("Bill", "name", "Link", 140, "Purchase Invoice"),
	col("Date", "posting_date", "Date", 100),
	col("Shop", "branch", "Link", 110, "Branch"),
	col("Supplier", "supplier_name", "Data", 180),
	col("GSTIN", "supplier_gstin", "Data", 150),
	col("Their bill", "bill_no", "Data", 130),
	col("Pieces", "total_qty", "Float", 80),
	col("Taxable", "net_total", "Currency", 120),
	col("GST", "total_taxes_and_charges", "Currency", 110),
	col("Total", "grand_total", "Currency", 120),
	col("Outstanding", "outstanding_amount", "Currency", 120),
	col("Status", "status", "Data", 100),
]

SQL = """
	select
		pi.name, pi.posting_date, pi.branch, pi.supplier_name,
		pi.bill_no, pi.total_qty, pi.net_total, pi.total_taxes_and_charges,
		pi.grand_total, pi.outstanding_amount, pi.status,
		{gstin} as supplier_gstin
	from `tabPurchase Invoice` pi
	where pi.docstatus = 1 and ifnull(pi.is_return, 0) = 0 {conditions}
	order by pi.posting_date desc
"""


def execute(filters=None):
	import frappe

	gstin = ("pi.supplier_gstin"
	         if frappe.db.has_column("Purchase Invoice", "supplier_gstin") else "''")
	return run_query(
		COLUMNS, SQL.replace("{gstin}", gstin), filters,
		alias="pi", date_field="pi.posting_date",
		post=lambda data, _f: add_total_row(
			data, "name",
			["total_qty", "net_total", "total_taxes_and_charges", "grand_total",
			 "outstanding_amount"]),
	)
