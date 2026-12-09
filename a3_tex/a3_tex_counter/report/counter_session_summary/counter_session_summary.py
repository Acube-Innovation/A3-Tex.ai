# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""One row per shift: what it took, what was counted, and how far out it was."""

from a3_tex.reporting import add_total_row, col, run_query

COLUMNS = [
	col("Slip", "name", "Link", 130, "Tex Counter Closing"),
	col("Shop", "branch", "Link", 110, "Branch"),
	col("Till", "counter_code", "Data", 70),
	col("Cashier", "cashier", "Link", 170, "User"),
	col("Opened", "period_start_date", "Datetime", 150),
	col("Closed", "period_end_date", "Datetime", 150),
	col("Bills", "bill_count", "Int", 70),
	col("Returns", "return_count", "Int", 80),
	col("Sold", "gross_total", "Currency", 120),
	col("Came back", "return_total", "Currency", 120),
	col("Net", "net_total", "Currency", 120),
	col("Cash should be", "expected_cash", "Currency", 130),
	col("Counted", "counted_cash", "Currency", 120),
	col("Out by", "cash_variance", "Currency", 110),
	col("Forced", "is_force_closed", "Check", 70),
]

SQL = """
	select
		t.name, t.branch, t.counter_code, t.cashier,
		t.period_start_date, t.period_end_date,
		t.bill_count, t.return_count, t.gross_total, t.return_total, t.net_total,
		t.expected_cash, t.counted_cash, t.cash_variance, t.is_force_closed
	from `tabTex Counter Closing` t
	where t.docstatus = 1 {conditions}
	order by t.period_start_date desc
"""


def execute(filters=None):
	return run_query(
		COLUMNS, SQL, filters, alias="t", date_field="t.posting_date",
		post=lambda data, _f: add_total_row(
			data, "name",
			["bill_count", "return_count", "gross_total", "return_total", "net_total",
			 "expected_cash", "counted_cash", "cash_variance"]),
	)
