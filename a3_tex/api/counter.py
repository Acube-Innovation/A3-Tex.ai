# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The till: opening it with a float, and balancing it at the end of the day.

A **counter is a `POS Profile`**, one per physical till. It already carries the
warehouse, the price list, the payment methods it accepts, the accounts, and —
in `applicable_for_users` — who may stand at it. A new doctype would mean
permissioning, scoping and reporting on a parallel copy of all of that.

**A counter is never named by the browser.** Signing in binds nothing. The
cashier picks a till on `/tex/counter` and types the opening float, and from
then on the counter is derived server-side from the one open session for the
signed-in user. `open_session` is the only endpoint that accepts a `pos_profile`
at all, and it checks the shop and the profile's own user list first. A browser
cannot bill on somebody else's till because it cannot name one.
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, flt, now_datetime, nowdate

from a3_tex.a3_tex_counter.doctype.tex_counter_closing.tex_counter_closing import (
	session_totals as _totals,
)
from a3_tex.api import parse_payload, require_permission, require_role
from a3_tex.api.staff import _me

SUPERVISOR_ROLES = ("Tex Branch Manager", "Tex Accounts")


# ---------------------------------------------------------------------------
# Whose till is it
# ---------------------------------------------------------------------------
def _session(required: bool = True):
	"""The one open session for the signed-in user, or nothing.

	This is where the counter comes from on every request. Never the payload.
	"""
	if frappe.session.user == "Guest":
		if required:
			frappe.throw(_("Please sign in."), frappe.PermissionError)
		return None

	name = frappe.db.get_value(
		"POS Opening Entry",
		{"user": frappe.session.user, "status": "Open", "docstatus": 1},
		"name",
	)
	if not name:
		if required:
			frappe.throw(
				_("Open your till before you start. Go to Counter and put in the "
				  "cash you are starting with."),
				title=_("No till open"),
			)
		return None
	return frappe.get_doc("POS Opening Entry", name)


def _require_session():
	"""The audit's recognised guard for anything that needs a till open."""
	_me()
	return _session(required=True)


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------
@frappe.whitelist()
def bootstrap() -> dict:
	"""Everything the counter screen needs to draw itself."""
	employee = _me()
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		max_unapproved_variance, requires_denominations, requires_session,
	)

	session = _session(required=False)
	roles = set(frappe.get_roles())

	return {
		"branch": employee.branch,
		"employee_name": employee.employee_name,
		"counters": counters(),
		"session": _session_brief(session),
		"payment_modes": _payment_modes(employee.branch),
		"denominations": DENOMINATIONS,
		"requires_session": requires_session(),
		"requires_denominations": requires_denominations(),
		"variance_cap": max_unapproved_variance(),
		"can_open": bool({"Tex Cashier", *SUPERVISOR_ROLES, "A3 Tex Admin"} & roles),
		"can_force_close": bool({*SUPERVISOR_ROLES, "A3 Tex Admin"} & roles),
	}


@frappe.whitelist()
def counters() -> list[dict]:
	"""This shop's tills, and who is standing at each."""
	employee = _me()

	profiles = frappe.get_all(
		"POS Profile",
		filters={"tex_is_tex_counter": 1, "disabled": 0, "custom_branch": employee.branch},
		fields=["name", "tex_counter_code as code", "warehouse"],
		order_by="tex_counter_code asc, name asc",
	)
	if not profiles:
		return []

	open_sessions = {}
	for row in frappe.get_all(
		"POS Opening Entry",
		filters={"status": "Open", "docstatus": 1,
		         "pos_profile": ["in", [p.name for p in profiles]]},
		fields=["name", "pos_profile", "user", "period_start_date"],
	):
		open_sessions[row.pos_profile] = row

	out = []
	for profile in profiles:
		session = open_sessions.get(profile.name)
		out.append({
			"counter": profile.name,
			"code": profile.code or profile.name,
			"warehouse": profile.warehouse,
			"is_open": bool(session),
			"session": session.name if session else None,
			"cashier": session.user if session else None,
			# The login is how the server knows them; the name is how the shop
			# does. Screens that name a person should never show an email.
			"cashier_name": _who(session.user) if session else None,
			"since": str(session.period_start_date) if session else None,
			"is_mine": bool(session and session.user == frappe.session.user),
			"may_use": _may_use(profile.name),
		})
	return out


@frappe.whitelist()
def my_session() -> dict | None:
	"""The till this user has open, with its live drawer."""
	_me()
	session = _session(required=False)
	if not session:
		return None

	brief = _session_brief(session)
	brief["totals"] = _totals(session.name)
	return brief


@frappe.whitelist()
def floor() -> dict:
	"""What should be in every drawer in this shop, right now.

	A manager asking "how much is in C2?" has had to walk over and ask, or wait
	for the close. This is the figure the day-close will recompute — the opening
	float, plus what was taken, less refunds and less the change handed back —
	for every till on the floor at once.

	Supervisors only, and only their own shop, because a drawer total says who
	is standing in front of how much of the shop's money.
	"""
	employee = _me()
	require_role(*SUPERVISOR_ROLES)

	tills, shop = [], {"expected_cash": 0.0, "net_total": 0.0, "bills": 0, "open": 0}
	for counter in counters():
		row = {
			"counter": counter["counter"],
			"code": counter["code"],
			"is_open": counter["is_open"],
			"session": counter["session"],
			"cashier": _who(counter["cashier"]),
			"since": counter["since"],
			"ceiling": flt(frappe.db.get_value(
				"POS Profile", counter["counter"], "tex_max_cash_in_drawer")),
			"expected_cash": None, "net_total": None,
			"bills": None, "returns": None, "modes": [],
			"over_ceiling": False,
		}

		if counter["is_open"]:
			live = _totals(counter["session"])
			row.update({
				"expected_cash": flt(live["expected_cash"]),
				"net_total": flt(live["net_total"]),
				"bills": live["bill_count"],
				"returns": live["return_count"],
				# Only the modes that actually have money against them: a manager
				# glancing at a drawer does not need four rows of nil.
				"modes": [{"mode": mode["mode_of_payment"],
				           "is_cash": bool(mode["is_cash"]),
				           "expected": flt(mode["expected_amount"])}
				          for mode in live["modes"]
				          if abs(flt(mode["expected_amount"])) > 0.005],
			})
			# The ceiling is on every counter and nothing has ever read it. This
			# is what it was for: cash past it wants banking, not a day-close.
			row["over_ceiling"] = bool(
				row["ceiling"] and row["expected_cash"] > row["ceiling"] + 0.005)

			shop["expected_cash"] += row["expected_cash"]
			shop["net_total"] += row["net_total"]
			shop["bills"] += row["bills"] or 0
			shop["open"] += 1

		tills.append(row)

	return {"branch": employee.branch, "tills": tills, "shop": shop,
	        "as_of": str(now_datetime())}


def _who(user: str | None) -> str | None:
	"""A cashier's name, not their login. A manager reads a floor by faces."""
	if not user:
		return None
	return frappe.db.get_value(
		"Employee", {"user_id": user, "status": "Active"}, "employee_name") or user


@frappe.whitelist()
def session_totals(opening_entry: str | None = None) -> dict:
	"""The live drawer: what should be in it right now, per mode."""
	_me()
	session = _open_session(opening_entry)
	return _totals(session.name)


@frappe.whitelist()
def preview_close(opening_entry: str | None = None) -> dict:
	"""What the close would look like, without writing anything."""
	_me()
	session = _open_session(opening_entry)
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		max_unapproved_variance, requires_denominations,
	)

	totals = _totals(session.name)
	drafts = frappe.get_all(
		"Sales Invoice",
		filters={"tex_pos_opening_entry": session.name, "docstatus": 0},
		pluck="name",
	)

	return {
		"session": session.name,
		"counter": session.pos_profile,
		"totals": totals,
		"unfinished_bills": drafts,
		"variance_cap": max_unapproved_variance(),
		"requires_denominations": requires_denominations(),
		"denominations": DENOMINATIONS,
	}


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------
@frappe.whitelist()
def open_session(pos_profile: str, opening=None, denominations=None) -> dict:
	"""Open a till with the cash it is starting the day with."""
	employee = _me()
	require_role("Tex Cashier", *SUPERVISOR_ROLES)

	profile = _usable_counter(pos_profile, employee.branch)
	_refuse_second_session(profile.name)

	opening = parse_payload(opening) if isinstance(opening, str) else (opening or {})
	denominations = (parse_payload(denominations) if isinstance(denominations, str)
	                 else (denominations or []))

	entry = frappe.new_doc("POS Opening Entry")
	entry.period_start_date = now_datetime()
	entry.posting_date = nowdate()
	entry.company = profile.company
	entry.pos_profile = profile.name
	entry.user = frappe.session.user
	if entry.meta.has_field("tex_branch"):
		entry.tex_branch = employee.branch
	if entry.meta.has_field("tex_opened_from"):
		entry.tex_opened_from = getattr(frappe.local, "request_ip", None)

	modes = _payment_modes(employee.branch, profile.name)
	for mode in modes:
		entry.append("balance_details", {
			"mode_of_payment": mode["mode"],
			"opening_amount": flt(opening.get(mode["mode"], 0)),
		})

	for row in denominations:
		if entry.meta.has_field("tex_denominations"):
			entry.append("tex_denominations", {
				"denomination": flt(row.get("denomination")),
				"count": flt(row.get("count")),
			})

	_check_mode_accounts(entry, profile.company)

	entry.flags.ignore_permissions = True
	entry.insert(ignore_permissions=True)
	entry.submit()

	return {"session": entry.name, "counter": profile.name,
	        "code": profile.get("tex_counter_code") or profile.name,
	        "opened_at": str(entry.period_start_date)}


@frappe.whitelist()
def close_session(payload) -> dict:
	"""Count the drawer and close the till.

	Only `counted_cash`, the per-mode counts and the note count come from the
	browser. Every expected figure is recomputed from the ledger inside
	`Tex Counter Closing.validate`.
	"""
	_me()
	data = parse_payload(payload)
	session = _open_session(data.get("opening_entry"))

	return _close(session, data, forced=False)


@frappe.whitelist()
def force_close(opening_entry: str, counted=None, reason: str = "") -> dict:
	"""A manager closing somebody else's till — a cashier who went home."""
	_me()
	require_role(*SUPERVISOR_ROLES)

	if not (reason or "").strip():
		frappe.throw(_("Say why this till is being closed for somebody else."))

	session = frappe.get_doc("POS Opening Entry", opening_entry)
	_same_shop(session)

	data = parse_payload(counted) if isinstance(counted, str) else (counted or {})
	data["force_reason"] = reason
	return _close(session, data, forced=True)


def _close(session, data: dict, forced: bool) -> dict:
	closing = frappe.new_doc("Tex Counter Closing")
	closing.pos_opening_entry = session.name
	closing.counted_cash = flt(data.get("counted_cash"))
	closing.remarks = data.get("remarks")

	if forced:
		closing.is_force_closed = 1
		closing.forced_by = frappe.session.user
		closing.force_reason = data.get("force_reason")

	for row in data.get("modes") or []:
		closing.append("payment_reconciliation", {
			"mode_of_payment": row.get("mode_of_payment"),
			"counted_amount": flt(row.get("counted_amount")),
		})

	for row in data.get("denominations") or []:
		closing.append("denominations", {
			"denomination": flt(row.get("denomination")),
			"count": flt(row.get("count")),
		})

	closing.flags.ignore_permissions = True
	closing.insert(ignore_permissions=True)
	closing.submit()

	return {
		"closing": closing.name,
		"expected_cash": flt(closing.expected_cash),
		"counted_cash": flt(closing.counted_cash),
		"variance": flt(closing.cash_variance),
		"journal_entry": closing.variance_journal_entry,
		"print_url": closing_print_url(closing.name),
	}


@frappe.whitelist()
def closing_print_url(name: str) -> str:
	_me()
	require_permission("Tex Counter Closing", "read")
	from urllib.parse import urlencode

	return "/api/method/frappe.utils.print_format.download_pdf?" + urlencode({
		"doctype": "Tex Counter Closing", "name": name,
		"format": "Tex Counter Closing Slip", "no_letterhead": 1,
	})


# ---------------------------------------------------------------------------
# The daily balance
# ---------------------------------------------------------------------------
@frappe.whitelist()
def day_book(on: str | None = None, pos_profile: str | None = None) -> dict:
	"""Every till in the shop for a day: opened, closed, took, counted, out by.

	A cashier sees their own shifts; a manager sees the whole shop.
	"""
	employee = _me()
	day = on or nowdate()
	mine_only = not _is_supervisor()

	filters = {"tex_branch": employee.branch, "docstatus": ["<", 2]}
	if pos_profile:
		filters["pos_profile"] = pos_profile
	if mine_only:
		filters["user"] = frappe.session.user

	sessions = frappe.get_all(
		"POS Opening Entry",
		filters={**filters, "posting_date": day},
		fields=["name", "pos_profile", "user", "status",
		        "period_start_date", "pos_closing_entry"],
		order_by="period_start_date asc",
	)

	rows, totals = [], {"expected_cash": 0.0, "counted_cash": 0.0, "variance": 0.0,
	                    "net_total": 0.0, "bills": 0}
	for entry in sessions:
		live = _totals(entry.name)
		closing = None
		if entry.pos_closing_entry:
			closing = frappe.db.get_value(
				"Tex Counter Closing", entry.pos_closing_entry,
				["name", "counted_cash", "expected_cash", "cash_variance",
				 "is_force_closed", "period_end_date", "variance_journal_entry"],
				as_dict=True,
			)

		rows.append({
			"session": entry.name,
			"counter": entry.pos_profile,
			"code": frappe.db.get_value("POS Profile", entry.pos_profile, "tex_counter_code")
			        or entry.pos_profile,
			"cashier": entry.user,
			"status": entry.status,
			"opened_at": str(entry.period_start_date),
			"closed_at": str(closing.period_end_date) if closing else None,
			"bills": live["bill_count"],
			"returns": live["return_count"],
			"net_total": live["net_total"],
			"expected_cash": live["expected_cash"],
			"counted_cash": flt(closing.counted_cash) if closing else None,
			"variance": flt(closing.cash_variance) if closing else None,
			"forced": bool(closing and closing.is_force_closed),
			"closing": closing.name if closing else None,
			"journal_entry": closing.variance_journal_entry if closing else None,
		})

		totals["expected_cash"] += live["expected_cash"]
		totals["net_total"] += live["net_total"]
		totals["bills"] += live["bill_count"]
		if closing:
			totals["counted_cash"] += flt(closing.counted_cash)
			totals["variance"] += flt(closing.cash_variance)

	return {"day": day, "branch": employee.branch, "rows": rows, "totals": totals,
	        "is_supervisor": not mine_only}


# ---------------------------------------------------------------------------
# Hooks
# ---------------------------------------------------------------------------
def on_invoice_submit(doc, method=None):
	"""No till open, no bill. The guard that makes the day-close mean anything."""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import requires_session

	if not doc.get("is_pos") or not requires_session():
		return
	if doc.get("tex_pos_opening_entry"):
		return

	frappe.throw(
		_("This bill is not on any till, so it would never be counted at the end of "
		  "the day. Open your counter and start again."),
		title=_("No till open"),
	)


def on_invoice_cancel(doc, method=None):
	"""A closed shift has been counted and signed for; it cannot change underneath."""
	session = doc.get("tex_pos_opening_entry")
	if not session:
		return

	status = frappe.db.get_value("POS Opening Entry", session, "status")
	if status == "Closed":
		frappe.throw(
			_("That till has already been closed and counted for the day. "
			  "Ask a manager to reopen it before changing this bill."),
			title=_("The till is closed"),
		)


def flag_stale_sessions():
	"""Nag about a till left open overnight. Never closes one by itself.

	Nobody but the person who counted it may say what was in a drawer.
	"""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		stale_session_hours,
	)

	cutoff = add_to_date(now_datetime(), hours=-stale_session_hours())
	stale = frappe.get_all(
		"POS Opening Entry",
		filters={"status": "Open", "docstatus": 1, "period_start_date": ["<", cutoff]},
		fields=["name", "pos_profile", "user", "period_start_date"],
	)
	for entry in stale:
		frappe.publish_realtime(
			"a3_tex_stale_session",
			{"session": entry.name, "counter": entry.pos_profile, "cashier": entry.user},
		)
	return stale


# ---------------------------------------------------------------------------
# Guards and helpers
# ---------------------------------------------------------------------------
def _open_session(opening_entry: str | None):
	"""The caller's own open session, or a named one if they may see it."""
	if not opening_entry:
		return _session(required=True)

	session = frappe.get_doc("POS Opening Entry", opening_entry)
	if session.user != frappe.session.user and not _is_supervisor():
		frappe.throw(_("That is somebody else's till."), frappe.PermissionError)
	_same_shop(session)
	return session


def _same_shop(session):
	employee = _me()
	branch = session.get("tex_branch") or frappe.db.get_value(
		"POS Profile", session.pos_profile, "custom_branch")
	if branch and branch != employee.branch:
		frappe.throw(_("That till belongs to {0}, not your shop.").format(branch),
		             frappe.PermissionError)


def _usable_counter(pos_profile: str, branch: str):
	"""A till in this shop, switched on, that this person may stand at."""
	profile = frappe.db.get_value(
		"POS Profile", pos_profile,
		["name", "company", "disabled", "custom_branch", "tex_is_tex_counter",
		 "tex_counter_code"],
		as_dict=True,
	)
	if not profile:
		frappe.throw(_("There is no counter called {0}.").format(pos_profile))
	if not profile.tex_is_tex_counter:
		frappe.throw(_("{0} is not an A3-Tex counter.").format(pos_profile))
	if profile.disabled:
		frappe.throw(_("{0} is switched off. Ask your manager.").format(pos_profile))
	if profile.custom_branch != branch:
		frappe.throw(_("{0} belongs to another shop.").format(pos_profile),
		             frappe.PermissionError)
	if not _may_use(pos_profile):
		frappe.throw(_("You are not on the list for {0}. Ask your manager to add you.")
		             .format(pos_profile), frappe.PermissionError)
	return profile


def _may_use(pos_profile: str) -> bool:
	"""An empty user list on a counter means anyone in the shop may use it."""
	allowed = frappe.get_all(
		"POS Profile User", filters={"parent": pos_profile, "parenttype": "POS Profile"},
		pluck="user")
	return (not allowed) or frappe.session.user in allowed


def _refuse_second_session(pos_profile: str):
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		one_session_per_counter,
	)

	mine = frappe.db.get_value(
		"POS Opening Entry",
		{"user": frappe.session.user, "status": "Open", "docstatus": 1},
		["name", "pos_profile"], as_dict=True)
	if mine:
		frappe.throw(
			_("You already have {0} open. Close it before you open another.")
			.format(mine.pos_profile),
			title=_("A till is already open"),
		)

	if not one_session_per_counter():
		return

	theirs = frappe.db.get_value(
		"POS Opening Entry",
		{"pos_profile": pos_profile, "status": "Open", "docstatus": 1},
		["name", "user"], as_dict=True)
	if theirs:
		frappe.throw(
			_("{0} has {1} open. Ask them to close it, or ask your manager to close it "
			  "for them.").format(theirs.user, pos_profile),
			title=_("Somebody else is on this till"),
		)


def _check_mode_accounts(entry, company: str):
	"""Money taken in a mode that banks nowhere is money missing at close.

	ERPNext checks this too, in words that name a doctype. This says it first,
	in words a cashier can act on.
	"""
	missing = [
		row.mode_of_payment for row in entry.balance_details
		if not frappe.db.get_value(
			"Mode of Payment Account",
			{"parent": row.mode_of_payment, "company": company}, "default_account")
	]
	if missing:
		frappe.throw(
			_("{0} has no account set up for {1}, so money taken that way could not be "
			  "banked. Ask your accountant before opening this till.").format(
				", ".join(missing), company),
			title=_("A payment method is not set up"),
		)


def _payment_modes(branch: str, pos_profile: str | None = None) -> list[dict]:
	"""What this counter accepts, in the order a counter reaches for them."""
	if pos_profile:
		rows = frappe.get_all(
			"POS Payment Method",
			filters={"parent": pos_profile, "parenttype": "POS Profile"},
			fields=["mode_of_payment as mode", "default", "allow_in_returns"],
			order_by="idx asc",
		)
		if rows:
			for row in rows:
				row["is_cash"] = frappe.db.get_value(
					"Mode of Payment", row["mode"], "type") == "Cash"
			return rows

	preferred = ("Cash", "UPI", "Credit Card", "Debit Card")
	modes = frappe.get_all("Mode of Payment", filters={"enabled": 1}, pluck="name")
	ordered = [m for m in preferred if m in modes] + [m for m in modes if m not in preferred]
	return [{"mode": mode, "default": 1 if mode == "Cash" else 0, "allow_in_returns": 1,
	         "is_cash": frappe.db.get_value("Mode of Payment", mode, "type") == "Cash"}
	        for mode in ordered]


def _session_brief(session) -> dict | None:
	if not session:
		return None
	return {
		"session": session.name,
		"counter": session.pos_profile,
		"code": frappe.db.get_value("POS Profile", session.pos_profile, "tex_counter_code")
		        or session.pos_profile,
		"cashier": session.user,
		"opened_at": str(session.period_start_date),
		"status": session.status,
	}


def _is_supervisor() -> bool:
	return bool({*SUPERVISOR_ROLES, "A3 Tex Admin", "System Manager"} & set(frappe.get_roles()))


# What a drawer is counted in.
DENOMINATIONS = [500, 200, 100, 50, 20, 10, 5, 2, 1]
