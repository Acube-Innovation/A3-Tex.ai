# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Every bill, with its GST — the register an accountant asks for."""

from a3_tex.reporting import add_total_row, col, run_query

COLUMNS = [
	col("Bill", "name", "Link", 140, "Sales Invoice"),
	col("Date", "posting_date", "Date", 100),
	col("Shop", "branch", "Link", 110, "Branch"),
	col("Till", "counter_code", "Data", 60),
	col("Customer", "customer_name", "Data", 180),
	col("Pieces", "total_qty", "Float", 80),
	col("Net", "net_total", "Currency", 120),
	col("GST", "total_taxes_and_charges", "Currency", 110),
	col("Total", "grand_total", "Currency", 120),
	col("Paid", "paid_amount", "Currency", 110),
	col("Outstanding", "outstanding_amount", "Currency", 120),
	col("Cashier", "cashier_name", "Data", 150),
]

SQL = """
	select
		si.name, si.posting_date, si.branch, si.customer_name,
		si.total_qty, si.net_total, si.total_taxes_and_charges,
		si.grand_total, si.paid_amount, si.outstanding_amount,
		pos.tex_counter_code as counter_code,
		emp.employee_name as cashier_name
	from `tabSales Invoice` si
	left join `tabPOS Profile` pos on pos.name = si.tex_counter
	left join `tabEmployee` emp on emp.name = si.tex_cashier
	where si.docstatus = 1 and ifnull(si.is_return, 0) = 0 {conditions}
	order by si.posting_date desc, si.creation desc
"""


def execute(filters=None):
	return run_query(
		COLUMNS, SQL, filters, alias="si", date_field="si.posting_date",
		post=lambda data, _f: add_total_row(
			data, "name",
			["total_qty", "net_total", "total_taxes_and_charges", "grand_total",
			 "paid_amount", "outstanding_amount"]),
	)
