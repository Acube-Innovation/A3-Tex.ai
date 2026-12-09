# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""What went back to suppliers, and why.

The answer to "why did we debit-note forty thousand rupees to Surat Textiles in
July", which is the question `Tex Purchase Return` exists to make answerable.
"""

from a3_tex.reporting import add_total_row, col, run_query

COLUMNS = [
	col("Record", "name", "Link", 140, "Tex Purchase Return"),
	col("Date", "posting_date", "Date", 100),
	col("Shop", "branch", "Link", 110, "Branch"),
	col("Supplier", "supplier_name", "Data", 170),
	col("Against", "return_against", "Data", 140),
	col("Reason", "reason", "Data", 150),
	col("Pieces", "total_qty", "Float", 80),
	col("Value", "grand_total", "Currency", 120),
	col("Went back on", "return_receipt", "Link", 140, "Purchase Receipt"),
	col("Debited by", "debit_note", "Link", 140, "Purchase Invoice"),
	col("Status", "status", "Data", 120),
	col("What happened", "remarks", "Small Text", 220),
]

SQL = """
	select
		t.name, t.posting_date, t.branch, t.supplier_name, t.return_against,
		t.reason, t.total_qty, t.grand_total, t.return_receipt, t.debit_note,
		t.status, t.remarks
	from `tabTex Purchase Return` t
	where t.docstatus = 1 {conditions}
	order by t.posting_date desc
"""


def execute(filters=None):
	return run_query(
		COLUMNS, SQL, filters, alias="t", date_field="t.posting_date",
		post=lambda data, _f: add_total_row(data, "name", ["total_qty", "grand_total"]),
	)
