# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Shared plumbing for the report register.

Every report is one SQL statement with a `{conditions}` placeholder. `run_query`
fills that in with the date range, the shop the reader chose, and — always — the
shops that reader is actually permitted to see.

That last part is why these are **Script Reports** rather than Query Reports: a
static query cannot narrow itself to the caller's User Permissions, and a stock
report that quietly shows another shop's numbers is worse than no report.
"""

import frappe
from frappe.utils import add_months, flt, nowdate

from a3_tex.utils.permissions import get_permitted_branches


def col(label: str, fieldname: str, fieldtype: str = "Data", width: int = 120,
        options: str | None = None) -> dict:
	column = {"label": label, "fieldname": fieldname, "fieldtype": fieldtype, "width": width}
	if options:
		column["options"] = options
	return column


def default_period(filters) -> frappe._dict:
	"""Last month, unless the reader says otherwise."""
	filters = frappe._dict(filters or {})
	if not filters.get("from_date"):
		filters.from_date = add_months(nowdate(), -1)
	if not filters.get("to_date"):
		filters.to_date = nowdate()
	return filters


def branch_conditions(filters, alias: str, branch_field: str = "branch") -> tuple:
	"""`branch = %(branch)s` when one is chosen, always narrowed to what may be seen.

	A blank shop stays visible: a document that has not been stamped yet is a bug
	to fix, not a row to hide from the person who just created it.
	"""
	conditions, values = [], {}

	if filters.get("branch"):
		conditions.append(f"{alias}.`{branch_field}` = %(branch)s")
		values["branch"] = filters.branch

	permitted = get_permitted_branches()
	if permitted:
		names = ", ".join(frappe.db.escape(branch) for branch in permitted)
		conditions.append(f"({alias}.`{branch_field}` in ({names}) "
		                  f"or ifnull({alias}.`{branch_field}`, '') = '')")

	return (" and " + " and ".join(conditions) if conditions else ""), values


def date_conditions(filters, date_field: str | None) -> tuple:
	if not date_field:
		return "", {}
	return (
		f" and date({date_field}) between %(from_date)s and %(to_date)s",
		{"from_date": filters.get("from_date"), "to_date": filters.get("to_date")},
	)


def build_conditions(filters, alias: str, branch_field: str = "branch",
                     date_field: str | None = None, extra: str = "") -> tuple:
	branch_sql, values = branch_conditions(filters, alias, branch_field)
	date_sql, date_values = date_conditions(filters, date_field)
	values.update(date_values)
	values.update({k: v for k, v in (filters or {}).items() if v not in (None, "")})
	return branch_sql + date_sql + (f" and {extra}" if extra else ""), values


def run_query(columns: list[dict], sql: str, filters=None, alias: str = "t",
              branch_field: str = "branch", date_field: str | None = None,
              extra: str = "", post=None):
	"""The body of nearly every report in the register."""
	filters = default_period(filters)
	conditions, values = build_conditions(filters, alias, branch_field, date_field, extra)
	data = frappe.db.sql(sql.format(conditions=conditions), values, as_dict=True)
	if post:
		data = post(data, filters)
	return columns, data


def percent(numerator, denominator) -> float:
	denominator = flt(denominator)
	return round(flt(numerator) / denominator * 100, 2) if denominator else 0.0


def add_total_row(data: list[dict], label_field: str, numeric_fields: list[str],
                  label: str = "Total") -> list[dict]:
	if not data:
		return data
	total = {label_field: label}
	for field in numeric_fields:
		total[field] = sum(flt(row.get(field)) for row in data)
	return data + [total]


def branch_warehouses(filters) -> list[str]:
	"""Every warehouse the reader may count, for the stock reports.

	Stock has no `branch` column of its own — `Warehouse.custom_branch` is the
	join, and a stock report that forgets it counts the whole chain.
	"""
	from a3_tex.utils.branch import get_branch_warehouses

	if filters.get("branch"):
		return get_branch_warehouses(filters.branch)

	permitted = get_permitted_branches()
	if not permitted:
		return frappe.get_all("Warehouse", filters={"is_group": 0}, pluck="name")

	warehouses = []
	for branch in permitted:
		warehouses.extend(get_branch_warehouses(branch))
	return sorted(set(warehouses)) or ["__none__"]
