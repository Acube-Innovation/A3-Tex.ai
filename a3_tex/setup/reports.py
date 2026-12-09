# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The report register: what it contains, and proof that it runs.

    bench --site <site> execute a3_tex.setup.reports.smoke_test

A report that only fails when somebody opens it is a report that fails in front
of the person who needed it. This runs every one against real data and prints a
pass/fail table.
"""

import time

import frappe

MODULES = ("A3 Tex Counter", "A3 Tex Retail", "A3 Tex Purchase", "A3 Tex Inventory")

# What each one answers, in the shop's own words. `api/reports.py` shows these
# instead of the report name, because "Slow And Dead Stock" is a title and
# "which racks nobody has touched" is a reason to click.
DESCRIPTIONS = {
	"Counter Session Summary":
		"Every shift: what it took, what was counted, and how far out it was.",
	"Daily Cash Position":
		"Where the cash went, per shop per day — float, takings, refunds, change.",
	"Cash Variance":
		"Only the tills that did not balance, and who signed them off.",
	"Tex Sales Register":
		"Every bill with its GST. The register an accountant asks for.",
	"Tex Return Register":
		"What came back and why — by reason, item and size.",
	"Size Colour Sales Matrix":
		"Style down, size across. The one a buyer reorders from.",
	"Purchase Register":
		"Every supplier bill, with the input tax on it.",
	"Purchase Return Register":
		"What went back to suppliers, why, and which debit note covered it.",
	"Item Wise Purchase And Sales":
		"Bought against sold, per style, with what is left on the shelf.",
	"Stock Ledger Report":
		"Every movement across the shop, flat, for exporting.",
	"Stock Summary":
		"What is on every shelf and what it is worth.",
	"Stock Ageing":
		"How long each thing has been sitting there.",
	"Slow And Dead Stock":
		"The racks nobody has touched, with the money standing still in them.",
	"Reorder And Low Stock":
		"What is nearly gone, and how much of it has been selling.",
}

# How a shop groups them, which is not how the modules do.
CATEGORIES = {
	"Counter Session Summary": "counter",
	"Daily Cash Position": "counter",
	"Cash Variance": "counter",
	"Tex Sales Register": "selling",
	"Tex Return Register": "selling",
	"Size Colour Sales Matrix": "selling",
	"Purchase Register": "buying",
	"Purchase Return Register": "buying",
	"Item Wise Purchase And Sales": "buying",
	"Stock Ledger Report": "stock",
	"Stock Summary": "stock",
	"Stock Ageing": "stock",
	"Slow And Dead Stock": "stock",
	"Reorder And Low Stock": "stock",
}

CATEGORY_LABELS = {
	"counter": "The till",
	"selling": "Selling",
	"buying": "Buying",
	"stock": "Stock",
}


def registered() -> list[str]:
	return frappe.get_all("Report", filters={"module": ["in", MODULES]},
	                      pluck="name", order_by="name")


def smoke_test(months: int = 12, verbose: bool = True) -> list[dict]:
	"""Run every report and report on it."""
	from frappe.desk.query_report import run
	from frappe.utils import add_months, nowdate

	filters = {"from_date": add_months(nowdate(), -months), "to_date": nowdate()}
	results = []

	for name in registered():
		started = time.time()
		try:
			out = run(name, filters=filters, ignore_prepared_report=True)
			took = time.time() - started
			results.append({
				"report": name,
				"status": "slow" if took > 3 else "ok",
				"rows": len(out.get("result") or []),
				"seconds": round(took, 2),
			})
		except Exception as error:
			results.append({"report": name, "status": f"FAILED: {error}",
			                "rows": 0, "seconds": round(time.time() - started, 2)})

	if verbose:
		for row in results:
			print(f"  {row['status']:<10} {row['seconds']:>5.2f}s "
			      f"{row['rows']:>5} rows  {row['report']}")
		failed = [row for row in results if row["status"].startswith("FAILED")]
		print(f"\n  {len(results) - len(failed)}/{len(results)} reports run.")

	return results
