# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""One row per shop per day: where the cash went.

Change given is subtracted, because the counter records what was *tendered* —
without it the drawer reads high by exactly the change handed back.
"""

from a3_tex.reporting import add_total_row, col, run_query

COLUMNS = [
	col("Day", "posting_date", "Date", 100),
	col("Shop", "branch", "Link", 120, "Branch"),
	col("Tills", "tills", "Int", 70),
	col("Opening float", "opening_float", "Currency", 130),
	col("Cash taken", "cash_in", "Currency", 130),
	col("Cash refunded", "cash_out", "Currency", 130),
	col("Change given", "change_given", "Currency", 130),
	col("Should be", "expected_cash", "Currency", 130),
	col("Counted", "counted_cash", "Currency", 120),
	col("Out by", "variance", "Currency", 110),
]

SQL = """
	select
		t.posting_date, t.branch,
		count(distinct t.name) as tills,
		ifnull(sum(d.opening_amount), 0) as opening_float,
		ifnull(sum(d.sales_amount), 0) as cash_in,
		ifnull(sum(d.refund_amount), 0) as cash_out,
		ifnull(sum(d.change_given), 0) as change_given,
		ifnull(sum(t.expected_cash), 0) as expected_cash,
		ifnull(sum(t.counted_cash), 0) as counted_cash,
		ifnull(sum(t.cash_variance), 0) as variance
	from `tabTex Counter Closing` t
	join `tabTex Counter Closing Detail` d
		on d.parent = t.name and d.is_cash = 1
	where t.docstatus = 1 {conditions}
	group by t.posting_date, t.branch
	order by t.posting_date desc
"""


def execute(filters=None):
	return run_query(
		COLUMNS, SQL, filters, alias="t", date_field="t.posting_date",
		post=lambda data, _f: add_total_row(
			data, "posting_date",
			["tills", "opening_float", "cash_in", "cash_out", "change_given",
			 "expected_cash", "counted_cash", "variance"]),
	)
