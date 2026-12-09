# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Only the tills that did not balance, and who signed them off.

The point of this one is that it is usually empty. A shop where it is not is a
shop with a habit worth looking at.
"""

from frappe.utils import flt

from a3_tex.reporting import col, run_query

COLUMNS = [
	col("Slip", "name", "Link", 130, "Tex Counter Closing"),
	col("Day", "posting_date", "Date", 100),
	col("Shop", "branch", "Link", 110, "Branch"),
	col("Till", "counter_code", "Data", 70),
	col("Cashier", "cashier", "Link", 170, "User"),
	col("Short / over", "cash_variance", "Currency", 120),
	col("Which", "direction", "Data", 80),
	col("Forced closed", "is_force_closed", "Check", 110),
	col("Closed by", "forced_by", "Link", 160, "User"),
	col("Approved by", "variance_approved_by", "Link", 160, "User"),
	col("Posted as", "variance_journal_entry", "Link", 150, "Journal Entry"),
	col("Why", "force_reason", "Small Text", 200),
]

SQL = """
	select
		t.name, t.posting_date, t.branch, t.counter_code, t.cashier,
		t.cash_variance, t.is_force_closed, t.forced_by,
		t.variance_approved_by, t.variance_journal_entry, t.force_reason
	from `tabTex Counter Closing` t
	where t.docstatus = 1 and abs(ifnull(t.cash_variance, 0)) > 0.005 {conditions}
	order by abs(t.cash_variance) desc
"""


def _direction(data, _filters):
	for row in data:
		row["direction"] = "Short" if flt(row.get("cash_variance")) < 0 else "Over"
	return data


def execute(filters=None):
	return run_query(COLUMNS, SQL, filters, alias="t",
	                 date_field="t.posting_date", post=_direction)
