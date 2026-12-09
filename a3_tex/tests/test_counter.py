# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The till: opening it with a float, and balancing it at the end of the day.

The arithmetic here is the whole feature. Most of these tests exist because
each of them is a way a drawer can be wrong by a real amount of money.
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from a3_tex.tests import fixtures


class CounterBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		cls.cashier = cls.shop["cashier"]["user"]
		cls.manager = cls.shop["manager"]["user"]
		cls.shelf = cls.shop["warehouses"]["selling"]
		fixtures.ensure_customer()
		frappe.db.commit()

	def setUp(self):
		super().setUp()
		self.close_any_open_tills()

	def close_any_open_tills(self):
		"""Each test starts with no till open, whatever the last one left."""
		for name in frappe.get_all(
			"POS Opening Entry", filters={"status": "Open", "docstatus": 1}, pluck="name"
		):
			frappe.db.set_value("POS Opening Entry", name, "status", "Closed",
			                    update_modified=False)

	def a_kurta(self) -> str:
		from erpnext.controllers.item_variant import get_variant

		code = get_variant(fixtures.STYLE, args={"Tex Size": "M", "Tex Colour": "Maroon"})
		fixtures.receive_stock(code, 50, self.shelf, rate=400)
		fixtures.set_price(code, 900)
		return code

    # -- helpers -----------------------------------------------------------
	def as_cashier(self):
		frappe.set_user(self.cashier)
		self.addCleanup(frappe.set_user, "Administrator")

	def as_manager(self):
		frappe.set_user(self.manager)
		self.addCleanup(frappe.set_user, "Administrator")


class TestOpening(CounterBase):
	def test_a_till_opens_with_the_cash_it_starts_with(self):
		from a3_tex.api.counter import my_session, open_session

		self.as_cashier()
		result = open_session(fixtures.COUNTER, {"Cash": 2000})
		self.assertTrue(result["session"])

		mine = my_session()
		self.assertEqual(mine["counter"], fixtures.COUNTER)
		self.assertEqual(mine["totals"]["expected_cash"], 2000)

	def test_one_person_cannot_have_two_tills_open(self):
		from a3_tex.api.counter import open_session

		self.as_cashier()
		open_session(fixtures.COUNTER, {"Cash": 1000})
		with self.assertRaises(frappe.ValidationError) as caught:
			open_session(fixtures.COUNTER, {"Cash": 500})
		self.assertIn("already have", str(caught.exception))

	def test_two_people_cannot_share_one_till(self):
		from a3_tex.api.counter import open_session

		fixtures.open_till(self.cashier)

		self.as_manager()
		with self.assertRaises(frappe.ValidationError) as caught:
			open_session(fixtures.COUNTER, {"Cash": 500})
		self.assertIn("open", str(caught.exception).lower())

	def test_a_counter_from_another_shop_is_refused(self):
		"""The one endpoint that takes a counter name checks the shop first."""
		from a3_tex.api.counter import open_session

		other = frappe.copy_doc(frappe.get_doc("POS Profile", fixtures.COUNTER))
		other.name = "TEX-OTHER-C1"
		other.custom_branch = None
		other.flags.ignore_permissions = True
		other.flags.ignore_mandatory = True
		other.insert(ignore_permissions=True)

		self.as_cashier()
		with self.assertRaises(frappe.PermissionError):
			open_session("TEX-OTHER-C1", {"Cash": 100})

	def test_the_browser_never_gets_to_name_the_till_afterwards(self):
		"""Only `open_session` takes a counter. Everything else derives it."""
		import inspect

		from a3_tex.api import counter

		for name, fn in inspect.getmembers(counter, inspect.isfunction):
			if not getattr(fn, "__wrapped__", None) and not hasattr(fn, "_is_whitelisted"):
				continue
			if name in ("open_session", "force_close", "day_book"):
				continue
			params = set(inspect.signature(fn).parameters)
			self.assertNotIn("pos_profile", params,
			                 f"{name} accepts a counter from the caller")


class TestTheDrawer(CounterBase):
	"""What should be in the till, computed from the invoices."""

	def test_a_cash_sale_adds_to_the_drawer(self):
		session = fixtures.open_till(self.cashier)
		item = self.a_kurta()
		fixtures.bill(session, [{"item_code": item, "qty": 1, "rate": 900}],
		              [{"mode": "Cash", "amount": 900}])

		self.as_cashier()
		from a3_tex.api.counter import session_totals

		totals = session_totals()
		self.assertEqual(totals["expected_cash"], 2900)   # 2000 float + 900
		self.assertEqual(totals["bill_count"], 1)

	def test_change_handed_back_comes_out_of_the_drawer(self):
		"""The counter records what was *tendered*, so ERPNext can work out the
		change. Without subtracting it the drawer looks fuller than it is by
		exactly the change given — the easiest number here to get wrong."""
		session = fixtures.open_till(self.cashier)
		item = self.a_kurta()
		# Rs 900 bill, Rs 1,000 handed over, Rs 100 back.
		fixtures.bill(session, [{"item_code": item, "qty": 1, "rate": 900}],
		              [{"mode": "Cash", "amount": 1000}])

		self.as_cashier()
		from a3_tex.api.counter import session_totals

		totals = session_totals()
		self.assertEqual(totals["change_given"], 100)
		self.assertEqual(totals["expected_cash"], 2900,
		                 "the change handed back was not taken out of the drawer")

	def test_a_split_payment_lands_in_two_modes(self):
		session = fixtures.open_till(self.cashier)
		item = self.a_kurta()
		fixtures.bill(session, [{"item_code": item, "qty": 2, "rate": 900}],
		              [{"mode": "Cash", "amount": 1000}, {"mode": "UPI", "amount": 800}])

		self.as_cashier()
		from a3_tex.api.counter import session_totals

		totals = session_totals()
		modes = {row["mode_of_payment"]: row for row in totals["modes"]}
		self.assertEqual(modes["Cash"]["expected_amount"], 3000)   # 2000 + 1000
		self.assertEqual(modes["UPI"]["expected_amount"], 800)

	def test_a_cash_refund_comes_straight_out_of_today_s_drawer(self):
		"""Which is what the cashier physically does, and it makes the day-close
		honest: one query sums the minus beside the plus."""
		session = fixtures.open_till(self.cashier)
		item = self.a_kurta()
		sale = fixtures.bill(session, [{"item_code": item, "qty": 2, "rate": 900}],
		                     [{"mode": "Cash", "amount": 1800}])

		fixtures.bill(session, [{"item_code": item, "qty": -1, "rate": 900}],
		              [{"mode": "Cash", "amount": -900}], is_return_of=sale)

		self.as_cashier()
		from a3_tex.api.counter import session_totals

		totals = session_totals()
		self.assertEqual(totals["return_count"], 1)
		self.assertEqual(totals["expected_cash"], 2900)   # 2000 + 1800 - 900

	def test_an_empty_till_expects_exactly_its_float(self):
		fixtures.open_till(self.cashier, cash_float=1500)
		self.as_cashier()
		from a3_tex.api.counter import session_totals

		self.assertEqual(session_totals()["expected_cash"], 1500)


class TestClosing(CounterBase):
	def test_a_till_that_balances_closes_cleanly(self):
		session = fixtures.open_till(self.cashier)
		item = self.a_kurta()
		fixtures.bill(session, [{"item_code": item, "qty": 1, "rate": 900}],
		              [{"mode": "Cash", "amount": 900}])

		self.as_cashier()
		from a3_tex.api.counter import close_session

		result = close_session({"counted_cash": 2900})
		self.assertEqual(flt(result["variance"]), 0.0)
		self.assertIsNone(result["journal_entry"], "a balanced till posted a journal entry")

	def test_closing_marks_the_session_closed_through_erpnext_s_own_machine(self):
		"""`POS Opening Entry.pos_closing_entry` is a Data field, and the status
		map only tests it for truthiness. Writing our name is the handshake."""
		session = fixtures.open_till(self.cashier)
		self.as_cashier()
		from a3_tex.api.counter import close_session

		result = close_session({"counted_cash": 2000})

		entry = frappe.db.get_value(
			"POS Opening Entry", session, ["status", "pos_closing_entry"], as_dict=True)
		self.assertEqual(entry.status, "Closed")
		self.assertEqual(entry.pos_closing_entry, result["closing"])

	def test_a_short_till_posts_a_balanced_journal_entry(self):
		session = fixtures.open_till(self.cashier)
		item = self.a_kurta()
		fixtures.bill(session, [{"item_code": item, "qty": 1, "rate": 900}],
		              [{"mode": "Cash", "amount": 900}])

		self.as_cashier()
		from a3_tex.api.counter import close_session

		result = close_session({"counted_cash": 2880})   # Rs 20 short
		self.assertEqual(flt(result["variance"]), -20.0)
		self.assertTrue(result["journal_entry"], "the short was not written to the books")

		entry = frappe.get_doc("Journal Entry", result["journal_entry"])
		self.assertEqual(entry.docstatus, 1)
		debit = sum(flt(row.debit_in_account_currency) for row in entry.accounts)
		credit = sum(flt(row.credit_in_account_currency) for row in entry.accounts)
		self.assertEqual(debit, credit, "the variance entry does not balance")
		self.assertEqual(debit, 20.0)

	def test_an_over_till_posts_the_other_way_round(self):
		fixtures.open_till(self.cashier)
		self.as_cashier()
		from a3_tex.api.counter import close_session

		result = close_session({"counted_cash": 2050})   # Rs 50 over
		self.assertEqual(flt(result["variance"]), 50.0)

		entry = frappe.get_doc("Journal Entry", result["journal_entry"])
		cash_account = frappe.db.get_value(
			"Account", {"company": self.shop["company"], "account_type": "Cash",
			            "is_group": 0}, "name")
		cash_row = next(r for r in entry.accounts if r.account == cash_account)
		self.assertEqual(flt(cash_row.debit_in_account_currency), 50.0,
		                 "an over till should put more cash in, not less")

	def test_a_big_difference_needs_a_manager(self):
		fixtures.open_till(self.cashier)
		self.as_cashier()
		from a3_tex.api.counter import close_session

		with self.assertRaises(frappe.ValidationError) as caught:
			close_session({"counted_cash": 1200})   # Rs 800 short, cap is Rs 100
		self.assertIn("short", str(caught.exception).lower())

	def test_a_manager_may_close_the_same_difference(self):
		fixtures.open_till(self.cashier)
		self.as_manager()
		from a3_tex.api.counter import close_session

		session = frappe.db.get_value(
			"POS Opening Entry", {"user": self.cashier, "status": "Open"}, "name")
		result = close_session({"opening_entry": session, "counted_cash": 1200})
		self.assertEqual(flt(result["variance"]), -800.0)

		approved = frappe.db.get_value(
			"Tex Counter Closing", result["closing"], "variance_approved_by")
		self.assertEqual(approved, self.manager)

	def test_an_unfinished_bill_blocks_the_close(self):
		"""A draft bill is money nobody has decided about yet."""
		session = fixtures.open_till(self.cashier)
		item = self.a_kurta()

		draft = frappe.new_doc("Sales Invoice")
		draft.customer = fixtures.ensure_customer()
		draft.company = self.shop["company"]
		draft.is_pos = 1
		draft.pos_profile = fixtures.COUNTER
		draft.append("items", {"item_code": item, "qty": 1, "rate": 900,
		                       "warehouse": self.shelf})
		draft.append("payments", {"mode_of_payment": "Cash", "amount": 900})
		draft.tex_pos_opening_entry = session
		draft.flags.ignore_permissions = True
		draft.insert(ignore_permissions=True)

		self.as_cashier()
		from a3_tex.api.counter import close_session

		with self.assertRaises(frappe.ValidationError) as caught:
			close_session({"counted_cash": 2000})
		self.assertIn("draft", str(caught.exception).lower())


class TestForceClose(CounterBase):
	def test_a_cashier_cannot_force_somebody_else_s_till(self):
		session = fixtures.open_till(self.cashier)

		frappe.set_user(self.cashier)
		self.addCleanup(frappe.set_user, "Administrator")
		from a3_tex.api.counter import force_close

		with self.assertRaises(frappe.PermissionError):
			force_close(session, {"counted_cash": 2000}, reason="they went home")

	def test_a_manager_can_and_it_is_recorded_as_forced(self):
		session = fixtures.open_till(self.cashier)

		self.as_manager()
		from a3_tex.api.counter import force_close

		result = force_close(session, {"counted_cash": 2000}, reason="cashier went home")
		closing = frappe.get_doc("Tex Counter Closing", result["closing"])
		self.assertTrue(closing.is_force_closed)
		self.assertEqual(closing.forced_by, self.manager)
		self.assertIn("went home", closing.force_reason)

	def test_forcing_a_close_still_needs_a_reason(self):
		session = fixtures.open_till(self.cashier)
		self.as_manager()
		from a3_tex.api.counter import force_close

		with self.assertRaises(frappe.ValidationError):
			force_close(session, {"counted_cash": 2000}, reason="  ")


class TestCancelling(CounterBase):
	def test_cancelling_a_close_reopens_the_till_and_reverses_the_journal(self):
		fixtures.open_till(self.cashier)
		self.as_cashier()
		from a3_tex.api.counter import close_session

		result = close_session({"counted_cash": 1950})   # Rs 50 short
		journal = result["journal_entry"]
		self.assertTrue(journal)

		frappe.set_user("Administrator")
		closing = frappe.get_doc("Tex Counter Closing", result["closing"])
		closing.flags.ignore_permissions = True
		closing.cancel()

		entry = frappe.db.get_value(
			"POS Opening Entry", closing.pos_opening_entry,
			["status", "pos_closing_entry"], as_dict=True)
		self.assertEqual(entry.status, "Open", "the till was not reopened")
		self.assertFalse(entry.pos_closing_entry)
		self.assertEqual(frappe.db.get_value("Journal Entry", journal, "docstatus"), 2)


class TestBillingNeedsATill(CounterBase):
	def test_a_bill_with_no_till_is_refused(self):
		"""Otherwise a sale exists that the day-close would never count."""
		item = self.a_kurta()

		doc = frappe.new_doc("Sales Invoice")
		doc.customer = fixtures.ensure_customer()
		doc.company = self.shop["company"]
		doc.is_pos = 1
		doc.update_stock = 1
		doc.pos_profile = fixtures.COUNTER
		doc.append("items", {"item_code": item, "qty": 1, "rate": 900,
		                     "warehouse": self.shelf})
		doc.append("payments", {"mode_of_payment": "Cash", "amount": 900})
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError) as caught:
			doc.submit()
		self.assertIn("till", str(caught.exception).lower())

	def test_a_bill_on_a_closed_till_cannot_be_cancelled_underneath_it(self):
		session = fixtures.open_till(self.cashier)
		item = self.a_kurta()
		invoice = fixtures.bill(session, [{"item_code": item, "qty": 1, "rate": 900}],
		                        [{"mode": "Cash", "amount": 900}])

		self.as_cashier()
		from a3_tex.api.counter import close_session

		close_session({"counted_cash": 2900})

		frappe.set_user("Administrator")
		doc = frappe.get_doc("Sales Invoice", invoice)
		with self.assertRaises(frappe.ValidationError) as caught:
			doc.cancel()
		self.assertIn("closed", str(caught.exception).lower())


class TestTheFloor(CounterBase):
	"""A manager seeing what should be in every drawer without walking over."""

	def test_a_manager_sees_the_cash_in_every_open_till(self):
		from a3_tex.api.counter import floor

		mine = fixtures.open_till(self.cashier, counter=fixtures.COUNTER)
		frappe.set_user(self.manager)

		view = floor()
		codes = {t["code"]: t for t in view["tills"]}
		self.assertTrue(codes, "the floor showed no tills at all")

		open_tills = [t for t in view["tills"] if t["is_open"]]
		self.assertTrue(open_tills, "the till just opened is not on the floor")
		for till in open_tills:
			self.assertIsNotNone(till["expected_cash"],
			                     "an open till with no cash figure is the whole point")
		self.assertEqual(view["shop"]["open"], len(open_tills))
		self.assertAlmostEqual(
			view["shop"]["expected_cash"],
			sum(t["expected_cash"] for t in open_tills), places=2)
		self.assertTrue(mine)

	def test_the_figure_is_the_one_the_close_will_expect(self):
		"""If these two ever disagree, the manager is watching a number that is
		not the number the cashier will be held to."""
		from a3_tex.api.counter import floor, preview_close

		fixtures.open_till(self.cashier, counter=fixtures.COUNTER)
		frappe.set_user(self.cashier)
		expected = flt(preview_close()["totals"]["expected_cash"])

		frappe.set_user(self.manager)
		mine = [t for t in floor()["tills"] if t["is_open"]]
		self.assertAlmostEqual(flt(mine[0]["expected_cash"]), expected, places=2)

	def test_a_closed_till_shows_no_cash_rather_than_zero(self):
		"""Nil in a drawer nobody is standing at is not a fact, it is a blank."""
		from a3_tex.api.counter import floor

		frappe.set_user(self.manager)
		shut = [t for t in floor()["tills"] if not t["is_open"]]
		for till in shut:
			self.assertIsNone(till["expected_cash"])

	def test_a_cashier_may_not_read_the_floor(self):
		"""A drawer total says who is standing in front of how much of the
		shop's money."""
		from a3_tex.api.counter import floor

		fixtures.open_till(self.cashier, counter=fixtures.COUNTER)
		frappe.set_user(self.cashier)
		with self.assertRaises(frappe.PermissionError):
			floor()

	def test_a_drawer_past_its_ceiling_is_marked(self):
		"""The ceiling has been on every counter since day one and nothing has
		ever read it."""
		from a3_tex.api.counter import floor

		fixtures.open_till(self.cashier, counter=fixtures.COUNTER, cash_float=5000)
		frappe.set_user("Administrator")
		frappe.db.set_value("POS Profile", fixtures.COUNTER,
		                    "tex_max_cash_in_drawer", 100, update_modified=False)
		self.addCleanup(frappe.db.set_value, "POS Profile", fixtures.COUNTER,
		                "tex_max_cash_in_drawer", 0, update_modified=False)

		frappe.set_user(self.manager)
		till = [t for t in floor()["tills"] if t["counter"] == fixtures.COUNTER][0]
		self.assertTrue(till["over_ceiling"],
		                "Rs 5,000 in a drawer capped at Rs 100 was not flagged")


class TestDayBook(CounterBase):
	def test_the_day_book_shows_every_till_for_a_manager(self):
		session = fixtures.open_till(self.cashier)
		item = self.a_kurta()
		fixtures.bill(session, [{"item_code": item, "qty": 1, "rate": 900}],
		              [{"mode": "Cash", "amount": 900}])

		self.as_manager()
		from a3_tex.api.counter import day_book

		book = day_book()
		self.assertTrue(book["is_supervisor"])
		mine = [row for row in book["rows"] if row["session"] == session]
		self.assertEqual(len(mine), 1)
		self.assertEqual(mine[0]["expected_cash"], 2900)
		self.assertEqual(book["totals"]["bills"], 1)

	def test_a_cashier_sees_only_their_own_shifts(self):
		fixtures.open_till(self.cashier)
		self.as_cashier()
		from a3_tex.api.counter import day_book

		book = day_book()
		self.assertFalse(book["is_supervisor"])
		for row in book["rows"]:
			self.assertEqual(row["cashier"], self.cashier)
