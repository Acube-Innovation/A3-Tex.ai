# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The desk side: number cards, charts, and one workspace.

Counter staff never see this. Their accounts are Website Users and `/tex` is the
whole of their world — which is the point of the app. This is for the two roles
that keep the desk: **A3 Tex Admin** and **Tex Accounts**, who audit rather than
sell, and who arrive at `/app` wanting yesterday's numbers and a way into the
records behind them.

Everything is built here rather than in a browser (rule 4) and re-asserted on
every migrate, so a fresh install comes up with the same page.
"""

import json

import frappe

MODULE = "A3 Tex Dashboard"
WORKSPACE = "A3 Tex"

# (label, doctype, function, field, filters, colour)
# `filters` is a list of Frappe filter triples; a value of "__today" is swapped
# for the real date at build time so the card means "today" and not "9 September".
CARDS = [
	("Sold today", "Sales Invoice", "Sum", "grand_total",
	 [["docstatus", "=", 1], ["is_return", "=", 0], ["posting_date", "=", "__today"]],
	 "green"),
	("Bills today", "Sales Invoice", "Count", None,
	 [["docstatus", "=", 1], ["is_return", "=", 0], ["posting_date", "=", "__today"]],
	 "blue"),
	("Came back today", "Sales Invoice", "Sum", "grand_total",
	 [["docstatus", "=", 1], ["is_return", "=", 1], ["posting_date", "=", "__today"]],
	 "orange"),
	("Tills open now", "POS Opening Entry", "Count", None,
	 [["docstatus", "=", 1], ["status", "=", "Open"]], "purple"),
	("Owed by customers", "Sales Invoice", "Sum", "outstanding_amount",
	 [["docstatus", "=", 1]], "red"),
	("Owed to suppliers", "Purchase Invoice", "Sum", "outstanding_amount",
	 [["docstatus", "=", 1]], "red"),
]

# (name, doctype, chart_type, based_on/group field, value field, type, colour)
CHARTS = [
	("Tex Sales", "Sales Invoice", "Sum", "posting_date", "grand_total", "Line", "#4f46e5"),
	("Tex Purchases", "Purchase Invoice", "Sum", "posting_date", "grand_total", "Bar", "#2bb673"),
	("Tex Returns by Reason", "Sales Invoice", "Group By", "tex_return_reason", None,
	 "Donut", "#f59e0b"),
]

# The page, in the order somebody actually works through it.
# (heading, [(link type, target, label)])
SECTIONS = [
	("Every day", [
		("URL", "/tex", "The shop app"),
		("Report", "Daily Cash Position", "Daily Cash Position"),
		("Report", "Counter Session Summary", "Counter Session Summary"),
		("Report", "Cash Variance", "Cash Variance"),
	]),
	("The books", [
		("Report", "Tex Sales Register", "Sales Register"),
		("Report", "Tex Return Register", "Return Register"),
		("Report", "Purchase Register", "Purchase Register"),
		("Report", "Purchase Return Register", "Purchase Return Register"),
	]),
	("Stock", [
		("Report", "Stock Summary", "Stock Summary"),
		("Report", "Slow And Dead Stock", "Slow and Dead Stock"),
		("Report", "Reorder And Low Stock", "Reorder and Low Stock"),
		("Report", "Size Colour Sales Matrix", "Size / Colour Matrix"),
	]),
	("The records behind them", [
		("DocType", "Tex Counter Closing", "Till Closings"),
		("DocType", "Tex Purchase Return", "Purchase Returns"),
		("DocType", "Tex Branch Profile", "Shops"),
		("DocType", "A3 Tex Settings", "Settings"),
	]),
]


def run(verbose: bool = False):
	cards = ensure_cards(verbose=verbose)
	charts = ensure_charts(verbose=verbose)
	ensure_workspace(cards, charts, verbose=verbose)


# ---------------------------------------------------------------------------
def ensure_cards(verbose: bool = False) -> list[str]:
	made = []
	for label, doctype, function, field, filters, colour in CARDS:
		if not frappe.db.exists("DocType", doctype):
			continue
		if not _has_fields(doctype, [field] + [f[0] for f in filters]):
			continue

		made.append(label)
		values = {
			"label": label,
			"document_type": doctype,
			"function": function,
			"aggregate_function_based_on": field,
			"filters_json": json.dumps(_resolve(filters)),
			"is_public": 1,
			"show_percentage_stats": 0,
			"module": MODULE,
			"type": "Document Type",
			"color": colour,
		}

		if frappe.db.exists("Number Card", label):
			frappe.db.set_value("Number Card", label, values, update_modified=False)
			continue

		doc = frappe.new_doc("Number Card")
		doc.name = label
		doc.update(values)
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		if verbose:
			print(f"  card  {label}")
	return made


def ensure_charts(verbose: bool = False) -> list[str]:
	made = []
	for name, doctype, chart_type, based_on, value_field, kind, colour in CHARTS:
		if not frappe.db.exists("DocType", doctype):
			continue
		if not _has_fields(doctype, [based_on, value_field]):
			continue

		made.append(name)
		values = {
			"chart_name": name,
			"chart_type": chart_type,
			"document_type": doctype,
			"type": kind,
			"color": colour,
			"is_public": 1,
			"module": MODULE,
			"filters_json": json.dumps([["docstatus", "=", 1]]),
		}

		if chart_type == "Group By":
			values.update({
				"group_by_type": "Count",
				"group_by_based_on": based_on,
				"number_of_groups": 8,
				"timeseries": 0,
			})
		else:
			values.update({
				"based_on": based_on,
				"value_based_on": value_field,
				"timeseries": 1,
				"timespan": "Last Month",
				"time_interval": "Daily",
			})

		if frappe.db.exists("Dashboard Chart", name):
			frappe.db.set_value("Dashboard Chart", name, values, update_modified=False)
			continue

		doc = frappe.new_doc("Dashboard Chart")
		doc.name = name
		doc.update(values)
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)
		if verbose:
			print(f"  chart {name}")
	return made


def ensure_workspace(cards: list[str], charts: list[str], verbose: bool = False):
	"""One page, in sections.

	Shortcuts are filtered to targets that exist. Frappe hides a shortcut whose
	doctype or report the signed-in user cannot open, so an accountant and an
	administrator see different pages without either being told off.
	"""
	sections = [(heading, [row for row in rows if _target_exists(row[0], row[1])])
	            for heading, rows in SECTIONS]
	sections = [(heading, rows) for heading, rows in sections if rows]

	doc = (frappe.get_doc("Workspace", WORKSPACE)
	       if frappe.db.exists("Workspace", WORKSPACE) else frappe.new_doc("Workspace"))

	doc.name = WORKSPACE
	doc.label = WORKSPACE
	doc.title = WORKSPACE
	doc.module = MODULE
	doc.public = 1
	doc.icon = "retail"
	doc.is_hidden = 0
	if doc.meta.has_field("sequence_id"):
		doc.sequence_id = 20.0

	doc.set("shortcuts", [])
	for _heading, rows in sections:
		for link_type, target, label in rows:
			row = {"type": link_type, "label": label}
			if link_type == "URL":
				row["url"] = target
			else:
				# `doc_view` is only for DocType shortcuts, and "Report" is not one of
				# its options — a Report shortcut opens the report by being one.
				row["link_to"] = target
			doc.append("shortcuts", row)

	doc.set("number_cards", [])
	for card in cards:
		doc.append("number_cards", {"number_card_name": card, "label": card})

	doc.set("charts", [])
	for chart in charts:
		doc.append("charts", {"chart_name": chart, "label": chart})

	doc.content = _content(sections, cards, charts)
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.save(ignore_permissions=True)

	if verbose:
		print(f"  workspace {WORKSPACE}: {len(doc.shortcuts)} shortcuts, "
		      f"{len(cards)} cards, {len(charts)} charts")


# ---------------------------------------------------------------------------
def _content(sections: list, cards: list[str], charts: list[str]) -> str:
	"""The page itself: the numbers first, then the trends, then the way in."""
	blocks = []

	if cards:
		blocks.append(_block("header", {"text": "<span class='h4'>Today</span>", "col": 12}))
		for card in cards:
			blocks.append(_block("number_card", {"number_card_name": card, "col": 4}))

	if charts:
		blocks.append(_block("header", {"text": "<span class='h4'>Trends</span>", "col": 12}))
		for chart in charts:
			blocks.append(_block("chart", {"chart_name": chart, "col": 12}))

	for heading, rows in sections:
		blocks.append(_block("header", {"text": f"<span class='h4'>{heading}</span>", "col": 12}))
		for _type, _target, label in rows:
			blocks.append(_block("shortcut", {"shortcut_name": label, "col": 3}))

	return json.dumps(blocks)


def _block(kind: str, data: dict) -> dict:
	return {"id": frappe.generate_hash(length=10), "type": kind, "data": data}


def _resolve(filters: list) -> list:
	"""Swap the `__today` marker for the real date.

	A card reading "Sold today" has to *mean* today, not the day it was built.
	Frappe re-evaluates a Number Card's filters on every load, so the stored
	date would otherwise freeze.
	"""
	from frappe.utils import nowdate

	return [[field, operator, nowdate() if value == "__today" else value]
	        for field, operator, value in filters]


def _has_fields(doctype: str, fieldnames: list) -> bool:
	meta = frappe.get_meta(doctype)
	for fieldname in fieldnames:
		if not fieldname:
			continue
		if fieldname in ("docstatus", "name", "owner", "creation", "modified"):
			continue
		if not meta.has_field(fieldname):
			return False
	return True


def _target_exists(link_type: str, target: str) -> bool:
	if link_type == "URL":
		return True
	doctype = {"Report": "Report", "DocType": "DocType", "Page": "Page"}[link_type]
	return bool(frappe.db.exists(doctype, target))


def refresh_today(verbose: bool = False):
	"""Re-date the "today" cards.

	    bench --site <site> execute a3_tex.setup.dashboards.refresh_today

	Wired to the scheduler so the desk's numbers say today rather than the day
	the app was installed.
	"""
	for label, _dt, _fn, _field, filters, _colour in CARDS:
		if not any(value == "__today" for _f, _o, value in filters):
			continue
		if not frappe.db.exists("Number Card", label):
			continue
		frappe.db.set_value("Number Card", label, "filters_json",
		                    json.dumps(_resolve(filters)), update_modified=False)
		if verbose:
			print(f"  re-dated {label}")
