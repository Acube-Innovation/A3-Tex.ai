# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Taking something back, and swapping it for something else."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, nowdate

from a3_tex.print_helpers import tex_posted_at

from a3_tex.tests import fixtures


class ReturnsBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		cls.cashier = cls.shop["cashier"]["user"]
		cls.manager = cls.shop["manager"]["user"]
		cls.shelf = cls.shop["warehouses"]["selling"]
		cls.damaged = cls.shop["warehouses"]["damaged"]
		fixtures.ensure_customer()

		from a3_tex.setup import tax

		tax.run(company=cls.shop["company"])
		frappe.db.commit()

	def setUp(self):
		super().setUp()
		for name in frappe.get_all("POS Opening Entry",
		                           filters={"status": "Open", "docstatus": 1}, pluck="name"):
			frappe.db.set_value("POS Opening Entry", name, "status", "Closed",
			                    update_modified=False)
		self.session = fixtures.open_till(self.cashier, cash_float=20000)
		frappe.set_user(self.cashier)
		self.addCleanup(frappe.set_user, "Administrator")

	def a_shirt(self, qty: float = 20, price: float = 900) -> str:
		from erpnext.controllers.item_variant import get_variant

		code = get_variant(fixtures.STYLE, args={"Tex Size": "L", "Tex Colour": "Maroon"})
		user = frappe.session.user
		frappe.set_user("Administrator")
		fixtures.receive_stock(code, qty, self.shelf, rate=400)
		fixtures.set_price(code, price)
		frappe.set_user(user)
		return code

	def sell(self, item: str, qty: float = 2, rate: float = 900) -> str:
		"""A bill to take something back off."""
		from a3_tex.api.pos import checkout, save_draft

		lines = [{"item_code": item, "qty": qty, "rate": rate}]
		draft = save_draft({"items": lines, "customer": fixtures.WALK_IN})
		total = flt(frappe.db.get_value("Sales Invoice", draft["invoice"], "grand_total"))
		frappe.delete_doc("Sales Invoice", draft["invoice"], force=True, ignore_permissions=True)

		return checkout({
			"items": lines, "customer": fixtures.WALK_IN,
			"tenders": [{"mode": "Cash", "amount": total}],
		})["invoice"]

	def a_reason(self, name: str = "Size Issue") -> str:
		return name

	def refund_of(self, invoice: str, qty: float = 1) -> str:
		"""Take one off a bill, the way the screen does."""
		from a3_tex.api.returns import create_return

		row = frappe.get_all("Sales Invoice Item", filters={"parent": invoice},
		                     pluck="name")[0]
		return create_return({
			"invoice": invoice, "reason": self.a_reason(), "refund_mode": "Cash",
			"lines": [{"row": row, "qty": qty}],
		})["invoice"]


class TestLookingItUp(ReturnsBase):
	def test_a_bill_can_be_found_by_its_number(self):
		from a3_tex.api.returns import find_original

		item = self.a_shirt()
		invoice = self.sell(item)
		found = [row["name"] for row in find_original(invoice)]
		self.assertIn(invoice, found)

	def test_a_hang_tag_finds_every_bill_that_piece_was_on(self):
		from a3_tex.api.labels import ensure_barcode
		from a3_tex.api.returns import find_original

		item = self.a_shirt()
		invoice = self.sell(item)

		frappe.set_user("Administrator")
		barcode = ensure_barcode(item)["barcode"]
		frappe.set_user(self.cashier)

		found = [row["name"] for row in find_original(barcode)]
		self.assertIn(invoice, found)

	def test_the_ceiling_is_shown_before_anybody_types(self):
		from a3_tex.api.returns import original

		item = self.a_shirt()
		invoice = self.sell(item, qty=3)

		line = original(invoice)["lines"][0]
		self.assertEqual(line["original_qty"], 3)
		self.assertEqual(line["already_returned"], 0)
		self.assertEqual(line["returnable"], 3)

	def test_a_refund_is_not_itself_returnable(self):
		from a3_tex.api.returns import create_return, original

		item = self.a_shirt()
		invoice = self.sell(item)
		refund = create_return({
			"invoice": invoice, "reason": self.a_reason(), "refund_mode": "Cash",
			"lines": [{"row": self._row(invoice), "qty": 1}],
		})["invoice"]

		with self.assertRaises(frappe.ValidationError):
			original(refund)

	def _row(self, invoice: str) -> str:
		return frappe.get_all("Sales Invoice Item", filters={"parent": invoice},
		                      pluck="name")[0]


class TestTakingItBack(ReturnsBase):
	def _row(self, invoice: str) -> str:
		return frappe.get_all("Sales Invoice Item", filters={"parent": invoice},
		                      pluck="name")[0]

	def test_a_return_points_back_at_the_bill_it_came_off(self):
		from a3_tex.api.returns import create_return

		item = self.a_shirt()
		invoice = self.sell(item, qty=2)

		result = create_return({
			"invoice": invoice, "reason": self.a_reason(), "refund_mode": "Cash",
			"lines": [{"row": self._row(invoice), "qty": 1}],
		})
		doc = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertEqual(doc.is_return, 1)
		self.assertEqual(doc.return_against, invoice)
		self.assertEqual(flt(doc.items[0].qty), -1.0)

	def test_the_goods_go_back_on_the_shelf(self):
		from a3_tex.api.returns import create_return

		item = self.a_shirt()
		invoice = self.sell(item, qty=2)
		before = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": self.shelf},
		                                 "actual_qty"))

		create_return({
			"invoice": invoice, "reason": self.a_reason(), "refund_mode": "Cash",
			"lines": [{"row": self._row(invoice), "qty": 1}],
		})
		after = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": self.shelf},
		                                "actual_qty"))
		self.assertEqual(after - before, 1, "an unworn shirt should go back on the rack")

	def test_a_damaged_piece_goes_to_the_damaged_shelf_instead(self):
		from a3_tex.api.returns import create_return

		item = self.a_shirt()
		invoice = self.sell(item, qty=2)
		before = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": self.damaged},
		                                 "actual_qty") or 0)

		result = create_return({
			"invoice": invoice, "reason": "Manufacturing Defect", "remarks": "seam split",
			"refund_mode": "Cash",
			"lines": [{"row": self._row(invoice), "qty": 1}],
		})
		doc = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertEqual(doc.items[0].warehouse, self.damaged)

		after = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": self.damaged},
		                                "actual_qty") or 0)
		self.assertEqual(after - before, 1)

	def test_returning_twice_is_stopped_by_erpnext_itself(self):
		"""`validate_returned_items` nets off what already came back — we only
		show the ceiling, we do not enforce it."""
		from a3_tex.api.returns import create_return

		item = self.a_shirt()
		invoice = self.sell(item, qty=1)
		row = self._row(invoice)

		create_return({"invoice": invoice, "reason": self.a_reason(), "refund_mode": "Cash",
		               "lines": [{"row": row, "qty": 1}]})

		with self.assertRaises(frappe.ValidationError):
			create_return({"invoice": invoice, "reason": self.a_reason(),
			               "refund_mode": "Cash", "lines": [{"row": row, "qty": 1}]})

	def test_a_partial_return_leaves_the_rest_returnable(self):
		from a3_tex.api.returns import create_return, original

		item = self.a_shirt()
		invoice = self.sell(item, qty=3)
		create_return({"invoice": invoice, "reason": self.a_reason(), "refund_mode": "Cash",
		               "lines": [{"row": self._row(invoice), "qty": 2}]})

		line = original(invoice)["lines"][0]
		self.assertEqual(line["already_returned"], 2)
		self.assertEqual(line["returnable"], 1)

	def test_cut_cloth_cannot_come_back(self):
		from a3_tex.api.returns import create_return

		frappe.set_user("Administrator")
		frappe.db.set_value("Item", fixtures.FABRIC, "tex_no_return", 1)
		fixtures.receive_stock(fixtures.FABRIC, 50, self.shelf, rate=140)
		fixtures.set_price(fixtures.FABRIC, 260)
		frappe.set_user(self.cashier)

		invoice = self.sell(fixtures.FABRIC, qty=2.5, rate=260)
		try:
			with self.assertRaises(frappe.ValidationError) as caught:
				create_return({"invoice": invoice, "reason": self.a_reason(),
				               "refund_mode": "Cash",
				               "lines": [{"row": self._row(invoice), "qty": 1}]})
			self.assertIn("cut", str(caught.exception).lower())
		finally:
			frappe.set_user("Administrator")
			frappe.db.set_value("Item", fixtures.FABRIC, "tex_no_return", 0)
			frappe.set_user(self.cashier)

	def test_a_reason_that_needs_a_note_insists_on_one(self):
		from a3_tex.api.returns import create_return

		item = self.a_shirt()
		invoice = self.sell(item)
		with self.assertRaises(frappe.ValidationError) as caught:
			create_return({"invoice": invoice, "reason": "Wrong Item Given",
			               "refund_mode": "Cash",
			               "lines": [{"row": self._row(invoice), "qty": 1}]})
		self.assertIn("what happened", str(caught.exception).lower())


class TestGivingTheMoneyBack(ReturnsBase):
	def _row(self, invoice: str) -> str:
		return frappe.get_all("Sales Invoice Item", filters={"parent": invoice},
		                      pluck="name")[0]

	def test_a_cash_refund_comes_out_of_today_s_drawer(self):
		from a3_tex.api.counter import session_totals
		from a3_tex.api.returns import create_return

		item = self.a_shirt()
		invoice = self.sell(item, qty=2)
		before = flt(session_totals()["expected_cash"])

		result = create_return({"invoice": invoice, "reason": self.a_reason(),
		                        "refund_mode": "Cash",
		                        "lines": [{"row": self._row(invoice), "qty": 1}]})
		after = flt(session_totals()["expected_cash"])
		self.assertAlmostEqual(before - after, flt(result["refund"]), places=2)

	def test_the_refund_lands_on_the_till_that_gave_it(self):
		"""Not the till that took the money — the cash leaves today's drawer."""
		from a3_tex.api.returns import create_return

		item = self.a_shirt()
		invoice = self.sell(item)
		result = create_return({"invoice": invoice, "reason": self.a_reason(),
		                        "refund_mode": "Cash",
		                        "lines": [{"row": self._row(invoice), "qty": 1}]})
		self.assertEqual(
			frappe.db.get_value("Sales Invoice", result["invoice"], "tex_pos_opening_entry"),
			self.session)

	def test_a_credit_note_leaves_an_outstanding_and_no_payment(self):
		"""The negative outstanding on the customer *is* the voucher."""
		from a3_tex.api.returns import create_return

		item = self.a_shirt()
		invoice = self.sell(item)
		result = create_return({"invoice": invoice, "reason": self.a_reason(),
		                        "refund_mode": "Credit Note",
		                        "lines": [{"row": self._row(invoice), "qty": 1}]})
		doc = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertEqual(len(doc.payments), 0)
		self.assertLess(flt(doc.outstanding_amount), 0)

	def test_a_cash_refund_bigger_than_the_drawer_is_refused(self):
		from a3_tex.api.returns import create_return

		item = self.a_shirt(price=9000)
		invoice = self.sell(item, qty=4, rate=9000)

		# A manager, so the refusal is about the drawer rather than about
		# authority — the cash limit is checked first, and rightly.
		frappe.set_user("Administrator")
		frappe.db.set_value("POS Opening Entry", self.session, "status", "Closed",
		                    update_modified=False)
		fixtures.open_till(self.manager, counter=fixtures.COUNTER_2, cash_float=100)
		frappe.set_user(self.manager)

		with self.assertRaises(frappe.ValidationError) as caught:
			create_return({"invoice": invoice, "reason": self.a_reason(),
			               "refund_mode": "Cash",
			               "lines": [{"row": self._row(invoice), "qty": 4}]})
		self.assertIn("only", str(caught.exception).lower(),
		              "the refusal should be about the drawer, not authority")

	def test_a_big_cash_refund_needs_a_manager(self):
		from a3_tex.api.returns import create_return

		item = self.a_shirt(price=4000)
		invoice = self.sell(item, qty=3, rate=4000)   # refund > Rs 5,000 cap

		with self.assertRaises(frappe.ValidationError) as caught:
			create_return({"invoice": invoice, "reason": self.a_reason(),
			               "refund_mode": "Cash",
			               "lines": [{"row": self._row(invoice), "qty": 3}]})
		self.assertIn("manager", str(caught.exception).lower())


class TestTheWindow(ReturnsBase):
	def _row(self, invoice: str) -> str:
		return frappe.get_all("Sales Invoice Item", filters={"parent": invoice},
		                      pluck="name")[0]

	def _age(self, invoice: str, days: int):
		frappe.db.set_value("Sales Invoice", invoice, "posting_date",
		                    add_days(nowdate(), -days), update_modified=False)

	def test_an_old_bill_is_refused_with_the_numbers_in_the_message(self):
		from a3_tex.api.returns import create_return

		item = self.a_shirt()
		invoice = self.sell(item)
		frappe.set_user("Administrator")
		self._age(invoice, 40)
		frappe.set_user(self.cashier)

		with self.assertRaises(frappe.ValidationError) as caught:
			create_return({"invoice": invoice, "reason": self.a_reason(),
			               "refund_mode": "Cash",
			               "lines": [{"row": self._row(invoice), "qty": 1}]})
		self.assertIn("40 days ago", str(caught.exception))

	def test_a_manager_may_override_the_window(self):
		from a3_tex.api.returns import create_return

		item = self.a_shirt()
		invoice = self.sell(item)
		frappe.set_user("Administrator")
		self._age(invoice, 40)

		fixtures.open_till(self.manager, counter=fixtures.COUNTER_2)
		frappe.set_user(self.manager)

		result = create_return({"invoice": invoice, "reason": self.a_reason(),
		                        "refund_mode": "Cash", "override": 1,
		                        "lines": [{"row": self._row(invoice), "qty": 1}]})
		self.assertTrue(result["invoice"])


class TestExchange(ReturnsBase):
	def _row(self, invoice: str) -> str:
		return frappe.get_all("Sales Invoice Item", filters={"parent": invoice},
		                      pluck="name")[0]

	def other_shirt(self, price: float) -> str:
		from erpnext.controllers.item_variant import get_variant

		code = get_variant(fixtures.STYLE, args={"Tex Size": "S", "Tex Colour": "Navy Blue"})
		user = frappe.session.user
		frappe.set_user("Administrator")
		fixtures.receive_stock(code, 20, self.shelf, rate=400)
		fixtures.set_price(code, price)
		frappe.set_user(user)
		return code

	def test_an_exchange_makes_two_bills_and_one_journal(self):
		"""One net invoice would break `return_against` and GST reporting, and
		hand the customer a receipt they cannot read."""
		from a3_tex.api.returns import exchange

		item = self.a_shirt(price=900)
		swap = self.other_shirt(price=900)
		invoice = self.sell(item, qty=1)

		result = exchange({
			"invoice": invoice, "reason": self.a_reason(),
			"lines": [{"row": self._row(invoice), "qty": 1}],
			"new_items": [{"item_code": swap, "qty": 1, "rate": 900}],
		})

		self.assertTrue(result["return_invoice"])
		self.assertTrue(result["sale_invoice"])
		self.assertTrue(result["journal_entry"])

		ret = frappe.get_doc("Sales Invoice", result["return_invoice"])
		sale = frappe.get_doc("Sales Invoice", result["sale_invoice"])
		self.assertEqual(ret.is_return, 1)
		self.assertEqual(sale.is_return, 0)
		self.assertEqual(sale.tex_exchange_of, ret.name)

	def test_an_even_swap_leaves_nothing_owed_either_way(self):
		from a3_tex.api.returns import exchange

		item = self.a_shirt(price=900)
		swap = self.other_shirt(price=900)
		invoice = self.sell(item, qty=1)

		result = exchange({
			"invoice": invoice, "reason": self.a_reason(),
			"lines": [{"row": self._row(invoice), "qty": 1}],
			"new_items": [{"item_code": swap, "qty": 1, "rate": 900}],
		})
		self.assertAlmostEqual(result["top_up"], 0.0, places=2)
		self.assertAlmostEqual(result["refund"], 0.0, places=2)

		sale = frappe.get_doc("Sales Invoice", result["sale_invoice"])
		self.assertAlmostEqual(flt(sale.outstanding_amount), 0.0, places=2)

	def test_swapping_up_asks_for_the_difference(self):
		from a3_tex.api.returns import exchange

		item = self.a_shirt(price=900)
		swap = self.other_shirt(price=1400)
		invoice = self.sell(item, qty=1)

		# The difference is worked out server-side; handing over the wrong amount
		# is refused rather than turned into change.
		preview = exchange({
			"invoice": invoice, "reason": self.a_reason(),
			"lines": [{"row": self._row(invoice), "qty": 1}],
			"new_items": [{"item_code": swap, "qty": 1, "rate": 1400}],
			"tenders": [],   # let it take the difference in cash
		})
		self.assertGreater(preview["top_up"], 0)

		sale = frappe.get_doc("Sales Invoice", preview["sale_invoice"])
		self.assertAlmostEqual(flt(sale.outstanding_amount), 0.0, places=2)
		self.assertAlmostEqual(flt(sale.paid_amount), preview["top_up"], places=2)

	def test_the_difference_lands_in_the_drawer(self):
		"""Cash taken on an exchange has to reach the day-close, which sums the
		bill's own payment rows — a separate Payment Entry would be invisible."""
		from a3_tex.api.counter import session_totals
		from a3_tex.api.returns import exchange

		item = self.a_shirt(price=900)
		swap = self.other_shirt(price=1400)
		invoice = self.sell(item, qty=1)
		before = flt(session_totals()["expected_cash"])

		result = exchange({
			"invoice": invoice, "reason": self.a_reason(),
			"lines": [{"row": self._row(invoice), "qty": 1}],
			"new_items": [{"item_code": swap, "qty": 1, "rate": 1400}],
		})
		after = flt(session_totals()["expected_cash"])
		self.assertAlmostEqual(after - before, flt(result["top_up"]), places=2)

	def test_handing_over_the_wrong_amount_is_refused(self):
		from a3_tex.api.returns import exchange

		item = self.a_shirt(price=900)
		swap = self.other_shirt(price=1400)
		invoice = self.sell(item, qty=1)

		with self.assertRaises(frappe.ValidationError) as caught:
			exchange({
				"invoice": invoice, "reason": self.a_reason(),
				"lines": [{"row": self._row(invoice), "qty": 1}],
				"new_items": [{"item_code": swap, "qty": 1, "rate": 1400}],
				"tenders": [{"mode": "Cash", "amount": 50}],
			})
		self.assertIn("difference", str(caught.exception).lower())

	def test_an_exchange_with_nothing_going_out_is_refused(self):
		from a3_tex.api.returns import exchange

		item = self.a_shirt()
		invoice = self.sell(item)
		with self.assertRaises(frappe.ValidationError) as caught:
			exchange({"invoice": invoice, "reason": self.a_reason(),
			          "lines": [{"row": self._row(invoice), "qty": 1}],
			          "new_items": []})
		self.assertIn("refund", str(caught.exception).lower())


class TestWhatThePaperSays(ReturnsBase):
	"""The slip in the customer's hand is what gets argued about later."""

	def test_a_slip_prints_the_posting_date_not_the_typing_date(self):
		"""`creation` and `posting_date` agree only on the day it was typed."""
		ret = self.refund_of(self.sell(self.a_shirt()))

		doc = frappe.get_doc("Sales Invoice", ret)
		# Post it to a different day than the row was made on.
		frappe.db.set_value("Sales Invoice", ret, "posting_date", "2026-01-09",
		                    update_modified=False)
		doc.reload()

		shown = tex_posted_at(doc)
		self.assertIn("09 Jan 2026", shown)
		self.assertNotIn(str(doc.creation)[:4] + "-", shown)

	def test_the_helper_survives_a_document_with_no_time(self):
		doc = frappe._dict({"posting_date": "2026-03-04", "posting_time": None})
		self.assertEqual(tex_posted_at(doc), "04 Mar 2026")


class TestLookingARefundUpAgain(ReturnsBase):
	"""The popup on Lately, and the slip it reprints."""

	def test_a_refund_reports_why_and_how(self):
		from a3_tex.api.bills import bill

		sale = self.sell(self.a_shirt())
		ret = self.refund_of(sale)

		doc = bill(ret)
		self.assertTrue(doc["is_return"])
		self.assertEqual(doc["return_against"], sale)
		self.assertTrue(doc["reason"], "the popup has nothing to show without it")
		self.assertTrue(doc["refund_mode"])

	def test_the_reprint_points_at_the_refund_slip(self):
		"""Not the sale receipt — a refund that prints as a sale is a wrong slip."""
		from a3_tex.api.bills import bill

		sale = self.sell(self.a_shirt())
		ret = self.refund_of(sale)

		url = bill(ret)["print_url"]
		self.assertIn("Tex+Return+Receipt", url.replace("%20", "+"))
		self.assertIn(ret, url)

	def test_a_plain_refund_is_not_reported_as_a_swap(self):
		from a3_tex.api.bills import bill

		ret = self.refund_of(self.sell(self.a_shirt()))
		self.assertIsNone(bill(ret)["exchanged_for"])
