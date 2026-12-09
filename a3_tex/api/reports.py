# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The report register, as a shop reads it.

Grouped the way a shop thinks — the till, selling, buying, stock — rather than by
module, and shown with a line saying what each answers instead of its title.
"Slow And Dead Stock" is a name; "the racks nobody has touched" is a reason to
click.

Nothing here decides who may see what. `_may_run` defers to Frappe's own answer,
and every report narrows itself to the reader's shops through
`reporting.branch_conditions` — which is why they are Script Reports.
"""

import json
import os
import re

import frappe
from frappe import _

from a3_tex.api import parse_payload
from a3_tex.api.staff import _me
from a3_tex.setup.reports import (
	CATEGORIES, CATEGORY_LABELS, DESCRIPTIONS, MODULES, registered,
)

FAVOURITES_KEY = "a3_tex_favourite_reports"


@frappe.whitelist()
def catalogue() -> dict:
	"""Every report this person may run, grouped the way a shop thinks."""
	employee = _me()
	favourites = set(_favourites())

	groups: dict[str, list] = {}
	for name in registered():
		if not _may_run(name):
			continue

		category = CATEGORIES.get(name, "stock")
		groups.setdefault(category, []).append({
			"name": name,
			"answers": DESCRIPTIONS.get(name, ""),
			"category": category,
			"favourite": name in favourites,
			"last_run": _last_run(name),
		})

	return {
		"branch": employee.branch,
		"groups": [
			{"key": key, "label": CATEGORY_LABELS.get(key, key.title()),
			 "reports": sorted(groups[key], key=lambda row: row["name"])}
			for key in ("counter", "selling", "buying", "stock") if key in groups
		],
		"favourites": sorted(favourites),
	}


@frappe.whitelist()
def definition(name: str) -> dict:
	"""What this report asks for before it will run."""
	_me()
	_require(name)

	from a3_tex.utils.permissions import get_permitted_branches

	return {
		"name": name,
		"answers": DESCRIPTIONS.get(name, ""),
		"filters": _filters_of(name),
		"sees_every_shop": not get_permitted_branches(),
	}


@frappe.whitelist()
def run(name: str, filters=None) -> dict:
	"""Run it, narrowed to the shops this person may see.

	A reader who is not a manager gets their own shop put on the filter whatever
	they asked for — the report would narrow itself anyway, but saying so on the
	filter is honest about what they are looking at.
	"""
	employee = _me()
	_require(name)

	filters = parse_payload(filters) if isinstance(filters, str) else (filters or {})

	# Whoever is narrowed gets their shop *shown* on the filter, not just applied
	# behind it. `branch_conditions` narrows either way; leaving the filter blank
	# would put "all shops" on screen above one shop's numbers, which is the kind
	# of quiet mismatch somebody eventually quotes in a meeting.
	#
	# The question is not "is this a manager" — a branch manager manages one
	# branch — but "does this person see everything", which is exactly what
	# `get_permitted_branches` answers with an empty list.
	from a3_tex.utils.permissions import get_permitted_branches

	permitted = get_permitted_branches()
	if permitted:
		filters["branch"] = employee.branch if employee.branch in permitted else permitted[0]

	from frappe.desk.query_report import run as query_report_run

	result = query_report_run(name, filters=filters, ignore_prepared_report=True)

	return {
		"name": name,
		"columns": result.get("columns") or [],
		"rows": result.get("result") or [],
		"filters": filters,
		"message": result.get("message"),
	}


@frappe.whitelist()
def toggle_favourite(name: str) -> list[str]:
	"""The four or five somebody actually opens, kept at the top."""
	_me()
	_require(name)

	favourites = _favourites()
	if name in favourites:
		favourites.remove(name)
	else:
		favourites.append(name)

	frappe.db.set_default(FAVOURITES_KEY, json.dumps(favourites))
	return favourites


# ---------------------------------------------------------------------------
def _require(name: str):
	if not _may_run(name):
		frappe.throw(
			_("You are not allowed to open {0}.").format(name), frappe.PermissionError)


def _may_run(name: str) -> bool:
	"""Frappe's own answer, not a second opinion.

	`Report.is_permitted` is the check that matters — it reads the report's own
	`roles` table, which is what every report's JSON declares.
	`has_permission("Report", ...)` asks a different question (may this person
	edit report definitions?) and answers no for everybody at a counter.
	"""
	report = frappe.db.get_value("Report", name, ["name", "module"], as_dict=True)
	if not report or report.module not in MODULES:
		return False
	try:
		return bool(frappe.get_cached_doc("Report", name).is_permitted())
	except Exception:
		return False


def _filters_of(name: str) -> list[dict]:
	"""Read the filter block off the report's own `.js`.

	The alternative is declaring every filter twice and watching the two drift.
	"""
	report = frappe.db.get_value("Report", name, ["module", "report_name"], as_dict=True)
	if not report:
		return []

	path = os.path.join(
		frappe.get_app_path("a3_tex"), frappe.scrub(report.module),
		"report", frappe.scrub(report.report_name),
		f"{frappe.scrub(report.report_name)}.js")
	if not os.path.exists(path):
		return []

	source = open(path).read()
	filters = []
	for block in re.findall(r"\{([^{}]*fieldname[^{}]*)\}", source):
		row = {}
		for key in ("fieldname", "fieldtype", "options"):
			found = re.search(rf'{key}:\s*"([^"]+)"', block)
			if found:
				row[key] = found.group(1)
		label = re.search(r'label:\s*__\("([^"]+)"\)', block)
		if label:
			row["label"] = label.group(1)
		if row.get("fieldname"):
			row.setdefault("fieldtype", "Data")
			filters.append(row)
	return filters


def _favourites() -> list[str]:
	raw = frappe.db.get_default(FAVOURITES_KEY)
	if not raw:
		return []
	try:
		return list(json.loads(raw))
	except ValueError:
		return []


def _last_run(name: str) -> str | None:
	"""When this person last opened it, so the list sorts itself by use."""
	return frappe.db.get_value(
		"Access Log",
		{"reference_document": name, "user": frappe.session.user},
		"creation", order_by="creation desc") if frappe.db.exists("DocType", "Access Log") else None
