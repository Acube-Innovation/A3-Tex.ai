# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Tex Counter Closing — counting the drawer at the end of a shift.

ERPNext's own `POS Closing Entry` cannot be used here and it is worth saying why
plainly, because reaching for it is the obvious move:

  * its `pos_transactions` child table is `POS Invoice Reference`, whose
    `pos_invoice` field is a required Link to **POS Invoice**. The counter makes
    `Sales Invoice` records — because a POS Invoice posts neither GL nor stock
    until day-close, which would leave a 4 p.m. return looking up a bill with no
    ledger behind it. Those invoices physically cannot go in that table.
  * `validate_pos_invoices()` SQL-reads `tabPOS Invoice`, and `on_submit` runs
    `consolidate_pos_invoices`, whose whole job is merging POS Invoices.
  * it posts no Journal Entry for a variance at all, so reusing it would not
    even buy the accounting.

What *is* reused is the other half. `POS Opening Entry` is clean — its
`validate()` reads no invoice table; it is a plain "this till is open" record
with per-mode floats and a status machine. And `POS Opening Entry.pos_closing_entry`
is a **Data** field, not a Link, which `status_updater.py` only tests for
truthiness. So this document writes its own name into that field and ERPNext's
own state machine closes the session. No core patch, no override.

The rule this document exists to enforce: **every "should be" figure is
recomputed here from the ledger.** The browser supplies the counted cash and the
note count. Nothing else.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime, nowdate, nowtime


class TexCounterClosing(Document):
	# ------------------------------------------------------------- validate
	def validate(self):
		self.load_session()
		self.recompute()
		self.validate_no_open_bills()
		self.validate_denominations()
		self.validate_variance_allowed()

	def load_session(self):
		"""Copy the shift's own details off the opening entry, never off the payload."""
		session = frappe.get_doc("POS Opening Entry", self.pos_opening_entry)

		if session.docstatus != 1:
			frappe.throw(_("That till was never properly opened."))

		if session.pos_closing_entry and session.pos_closing_entry != self.name:
			frappe.throw(
				_("{0} has already been closed off by {1}.").format(
					session.pos_profile, session.pos_closing_entry)
			)

		self.pos_profile = session.pos_profile
		self.company = session.company
		self.cashier = session.user
		self.period_start_date = session.period_start_date
		self.branch = session.get("tex_branch") or frappe.db.get_value(
			"POS Profile", session.pos_profile, "custom_branch")
		self.counter_code = frappe.db.get_value(
			"POS Profile", session.pos_profile, "tex_counter_code") or session.pos_profile
		self.cashier_employee = frappe.db.get_value(
			"Employee", {"user_id": session.user, "status": "Active"}, "name")

		if not self.period_end_date:
			self.period_end_date = now_datetime()
		if not self.posting_date:
			self.posting_date = nowdate()
		if not self.posting_time:
			self.posting_time = nowtime()

	def recompute(self):
		"""Rebuild every expected figure from the invoices, keeping only counts."""
		counted = {row.mode_of_payment: flt(row.counted_amount)
		           for row in (self.payment_reconciliation or [])}

		totals = session_totals(self.pos_opening_entry)

		self.bill_count = totals["bill_count"]
		self.return_count = totals["return_count"]
		self.total_qty = totals["total_qty"]
		self.gross_total = totals["gross_total"]
		self.return_total = totals["return_total"]
		self.net_total = totals["net_total"]
		self.tax_total = totals["tax_total"]

		self.set("payment_reconciliation", [])
		for mode in totals["modes"]:
			# Only cash is physically counted. Card and UPI are confirmed by the
			# machine, so an uncounted card line means "as the machine says", not
			# "nothing came in" — which would print an alarming false shortfall on
			# the slip the cashier hands their manager.
			if mode["mode_of_payment"] in counted:
				amount = counted[mode["mode_of_payment"]]
			elif mode["is_cash"]:
				amount = 0.0
			else:
				amount = flt(mode["expected_amount"])
			self.append("payment_reconciliation", {
				"mode_of_payment": mode["mode_of_payment"],
				"is_cash": mode["is_cash"],
				"opening_amount": mode["opening_amount"],
				"sales_amount": mode["sales_amount"],
				"refund_amount": mode["refund_amount"],
				"change_given": mode["change_given"],
				"expected_amount": mode["expected_amount"],
				"counted_amount": amount,
				"difference": flt(amount) - flt(mode["expected_amount"]),
			})

		self.expected_cash = totals["expected_cash"]
		for row in self.denominations or []:
			row.amount = flt(row.denomination) * flt(row.count)

		if self.denominations:
			self.counted_cash = sum(flt(row.amount) for row in self.denominations)
		self.cash_variance = flt(self.counted_cash) - flt(self.expected_cash)

		# Keep the cash row and the cash summary telling the same story.
		for row in self.payment_reconciliation:
			if row.is_cash:
				row.counted_amount = flt(self.counted_cash)
				row.difference = flt(self.counted_cash) - flt(row.expected_amount)

	def validate_no_open_bills(self):
		"""A draft bill is money nobody has decided about yet."""
		draft = frappe.db.get_value(
			"Sales Invoice",
			{"tex_pos_opening_entry": self.pos_opening_entry, "docstatus": 0},
			"name",
		)
		if draft:
			frappe.throw(
				_("Bill {0} is still a draft. Finish it or delete it before closing the till.")
				.format(draft),
				title=_("A bill is unfinished"),
			)

	def validate_denominations(self):
		from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
			requires_denominations,
		)

		if not requires_denominations() or not self.denominations:
			return

		counted = sum(flt(row.amount) for row in self.denominations)
		if abs(counted - flt(self.counted_cash)) > 0.005:
			frappe.throw(
				_("The notes add up to {0} but the counted cash says {1}. "
				  "Count again — they have to agree.").format(
					frappe.format_value(counted, {"fieldtype": "Currency"}),
					frappe.format_value(self.counted_cash, {"fieldtype": "Currency"}),
				)
			)

	def validate_variance_allowed(self):
		"""A cashier may close a small difference. A big one needs a manager."""
		from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
			max_unapproved_variance,
		)

		cap = max_unapproved_variance()
		variance = abs(flt(self.cash_variance))
		if variance <= cap or self.is_force_closed:
			return

		if _is_supervisor():
			self.variance_approved_by = frappe.session.user
			return

		short = flt(self.cash_variance) < 0
		frappe.throw(
			_("The till is {0} by {1}. Count again, then ask your manager to close it.").format(
				_("short") if short else _("over"),
				frappe.format_value(variance, {"fieldtype": "Currency"}),
			),
			title=_("A manager has to close this"),
		)

	# ------------------------------------------------------------- submit
	def on_submit(self):
		self.status = "Submitted"
		self.db_set("status", "Submitted", update_modified=False)
		self.post_variance()
		self.close_session()

	def post_variance(self):
		"""One Journal Entry for the cash short or over.

		This is the only thing this document posts, and it posts it through a
		Journal Entry rather than writing a GL row — the money still moves
		through an ERPNext controller.
		"""
		from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
			posts_variance_journal,
		)

		variance = flt(self.cash_variance)
		if not posts_variance_journal() or abs(variance) < 0.005:
			return

		cash_account, variance_account = self.accounts()
		if not (cash_account and variance_account):
			frappe.msgprint(
				_("The till is out by {0}, but this counter has no cash or short/over account "
				  "set, so it could not be written to the books. Ask your accountant.").format(
					frappe.format_value(abs(variance), {"fieldtype": "Currency"})),
				title=_("Not posted to the books"),
				indicator="orange",
			)
			return

		entry = frappe.new_doc("Journal Entry")
		entry.voucher_type = "Journal Entry"
		entry.company = self.company
		entry.posting_date = self.posting_date
		entry.user_remark = _("Cash {0} at {1} on {2}, counted by {3}").format(
			_("short") if variance < 0 else _("over"),
			self.counter_code, self.posting_date, self.cashier)

		# Short: the drawer holds less than it should, so cash goes down and the
		# difference lands in short/over. Over: the other way round.
		short = variance < 0
		amount = abs(variance)
		rows = [
			(variance_account, amount, 0.0) if short else (cash_account, amount, 0.0),
			(cash_account, 0.0, amount) if short else (variance_account, 0.0, amount),
		]
		for account, debit, credit in rows:
			row = entry.append("accounts", {
				"account": account,
				"debit_in_account_currency": debit,
				"credit_in_account_currency": credit,
			})
			if row.meta.has_field("cost_center"):
				row.cost_center = self.cost_center()
			if row.meta.has_field("branch"):
				row.branch = self.branch

		entry.flags.ignore_permissions = True
		entry.insert(ignore_permissions=True)
		entry.submit()

		self.db_set("variance_journal_entry", entry.name, update_modified=False)

	def accounts(self) -> tuple:
		"""The counter's own accounts, falling back to the shop's settings.

		The variance account must never fall back to the cash account. An entry
		that debits and credits the same ledger balances perfectly and records
		nothing — which is worse than not posting, because it looks like it did.
		"""
		from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import get

		profile = frappe.db.get_value(
			"POS Profile", self.pos_profile,
			["tex_cash_account", "tex_variance_account"], as_dict=True) or frappe._dict()

		cash = profile.tex_cash_account or _cash_account(self.company)
		variance = (profile.tex_variance_account or get("variance_account")
		            or _variance_account(self.company))

		if variance and cash and variance == cash:
			variance = None
		return cash, variance

	def cost_center(self) -> str | None:
		from a3_tex.utils.branch import get_branch_profile_value

		return (get_branch_profile_value(self.branch, "cost_center")
		        or frappe.db.get_value("POS Profile", self.pos_profile, "cost_center")
		        or frappe.db.get_value("Company", self.company, "cost_center"))

	def close_session(self):
		"""Hand our name to ERPNext's status machine and let it close the till.

		`POS Opening Entry.pos_closing_entry` is a Data field, and
		`status_updater.py` maps status "Closed" to
		`docstatus == 1 and self.pos_closing_entry`. Writing the name is the
		whole handshake.
		"""
		session = frappe.get_doc("POS Opening Entry", self.pos_opening_entry)
		session.db_set("pos_closing_entry", self.name, update_modified=False)
		session.set_status(update=True)

	# ------------------------------------------------------------- cancel
	def on_cancel(self):
		self.status = "Cancelled"
		self.db_set("status", "Cancelled", update_modified=False)
		self.reopen_session()
		self.cancel_variance()

	def reopen_session(self):
		session = frappe.get_doc("POS Opening Entry", self.pos_opening_entry)
		session.db_set("pos_closing_entry", None, update_modified=False)
		session.set_status(update=True)

	def cancel_variance(self):
		if not self.variance_journal_entry:
			return
		entry = frappe.get_doc("Journal Entry", self.variance_journal_entry)
		if entry.docstatus == 1:
			entry.flags.ignore_permissions = True
			entry.cancel()


# ---------------------------------------------------------------------------
# The arithmetic — used by the document and by the live drawer on screen
# ---------------------------------------------------------------------------
def session_totals(opening_entry: str) -> dict:
	"""What a shift took, per payment mode, straight from the invoices.

	The one figure that is easy to get wrong is change. The counter records the
	*tendered* amount on the cash row so ERPNext can work out the change, which
	means the drawer looks fuller than it is by exactly the change handed back
	unless it is subtracted here.

	Returns are already negative: `make_return_doc` negates the payment rows it
	copies, so one grouped query picks up sales and refunds together.
	"""
	session = frappe.get_doc("POS Opening Entry", opening_entry)

	head = frappe.db.sql("""
		select
			count(distinct si.name) as bill_count,
			sum(case when si.is_return = 1 then 1 else 0 end) as return_count,
			ifnull(sum(case when si.is_return = 0 then si.grand_total else 0 end), 0) as gross_total,
			ifnull(sum(case when si.is_return = 1 then si.grand_total else 0 end), 0) as return_total,
			ifnull(sum(si.grand_total), 0) as net_total,
			ifnull(sum(si.total_taxes_and_charges), 0) as tax_total,
			ifnull(sum(si.total_qty), 0) as total_qty,
			ifnull(sum(si.change_amount), 0) as change_given
		from `tabSales Invoice` si
		where si.docstatus = 1 and si.tex_pos_opening_entry = %(session)s
	""", {"session": opening_entry}, as_dict=True)[0]

	by_mode = frappe.db.sql("""
		select
			p.mode_of_payment,
			ifnull(sum(case when si.is_return = 0 then p.amount else 0 end), 0) as sales_amount,
			ifnull(sum(case when si.is_return = 1 then p.amount else 0 end), 0) as refund_amount
		from `tabSales Invoice Payment` p
		join `tabSales Invoice` si on si.name = p.parent
		where si.docstatus = 1 and si.tex_pos_opening_entry = %(session)s
		group by p.mode_of_payment
	""", {"session": opening_entry}, as_dict=True)
	taken = {row.mode_of_payment: row for row in by_mode}

	floats = {row.mode_of_payment: flt(row.opening_amount)
	          for row in (session.balance_details or [])}

	modes, expected_cash = [], 0.0
	for mode in sorted(set(floats) | set(taken)):
		row = taken.get(mode) or frappe._dict(sales_amount=0.0, refund_amount=0.0)
		is_cash = frappe.db.get_value("Mode of Payment", mode, "type") == "Cash"

		# Change comes out of the drawer, so only cash carries it.
		change = flt(head.change_given) if is_cash else 0.0
		expected = (flt(floats.get(mode, 0.0)) + flt(row.sales_amount)
		            + flt(row.refund_amount) - change)

		modes.append({
			"mode_of_payment": mode,
			"is_cash": 1 if is_cash else 0,
			"opening_amount": flt(floats.get(mode, 0.0)),
			"sales_amount": flt(row.sales_amount),
			"refund_amount": flt(row.refund_amount),
			"change_given": change,
			"expected_amount": expected,
		})
		if is_cash:
			expected_cash += expected

	return {
		"opening_entry": opening_entry,
		"pos_profile": session.pos_profile,
		"cashier": session.user,
		"opened_at": str(session.period_start_date),
		"bill_count": head.bill_count or 0,
		"return_count": head.return_count or 0,
		"total_qty": flt(head.total_qty),
		"gross_total": flt(head.gross_total),
		"return_total": flt(head.return_total),
		"net_total": flt(head.net_total),
		"tax_total": flt(head.tax_total),
		"change_given": flt(head.change_given),
		"modes": modes,
		"expected_cash": expected_cash,
	}


def _is_supervisor(user: str | None = None) -> bool:
	roles = set(frappe.get_roles(user or frappe.session.user))
	return bool({"Tex Branch Manager", "Tex Accounts", "A3 Tex Admin", "System Manager"} & roles)


def _cash_account(company: str) -> str | None:
	return frappe.db.get_value(
		"Account", {"company": company, "account_type": "Cash", "is_group": 0}, "name")


def _variance_account(company: str) -> str | None:
	"""Where a cash short or over lands, made once per company if missing.

	No standard chart of accounts ships one, and a shop that counts its drawer
	needs somewhere for the difference to go. It is an indirect expense: an
	overage credits it back, which is exactly how a short/over account behaves.
	"""
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"Cash Short or Over - {abbr}"
	if frappe.db.exists("Account", name):
		return name

	parent = (
		frappe.db.get_value("Account", f"Indirect Expenses - {abbr}", "name")
		or frappe.db.get_value(
			"Account", {"company": company, "root_type": "Expense", "is_group": 1}, "name")
	)
	if not parent:
		return None

	doc = frappe.new_doc("Account")
	doc.account_name = "Cash Short or Over"
	doc.parent_account = parent
	doc.company = company
	doc.root_type = "Expense"
	doc.is_group = 0
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name
