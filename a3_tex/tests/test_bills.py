# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Bills already rung up, and the shop's own rules."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, nowdate

from a3_tex.tests import fixtures


class BillsBase(FrappeTestCase):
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
		for name in frappe.get_all("POS Opening Entry",
		                           filters={"status": "Open", "docstatus": 1}, pluck="name"):
			frappe.db.set_value("POS Opening Entry", name, "status", "Closed",
			                    update_modified=False)
		self.session = fixtures.open_till(self.cashier)
		frappe.set_user(self.cashier)
		self.addCleanup(frappe.set_user, "Administrator")

	def an_item(self) -> str:
		code = f"TEST-BILLS-{self._testMethodName[5:][:26]}"
		if not frappe.db.exists("Item", code):
			frappe.set_user("Administrator")
			item = frappe.new_doc("Item")
			item.item_code = code
			item.item_name = "Test Bills Shirt"
			item.item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
			item.stock_uom = "Nos"
			item.is_stock_item = 1
			item.tex_item_kind = "Garment"
			if item.meta.has_field("gst_hsn_code"):
				item.gst_hsn_code = fixtures.HSN_GARMENT
			item.flags.ignore_permissions = True
			item.flags.ignore_mandatory = True
			item.insert(ignore_permissions=True)
			frappe.set_user(self.cashier)

		frappe.set_user("Administrator")
		fixtures.receive_stock(code, 20, self.shelf, rate=300)
		fixtures.set_price(code, 900)
		frappe.set_user(self.cashier)
		return code

	def a_bill(self) -> str:
		from a3_tex.api.pos import checkout, save_draft

		item = self.an_item()
		lines = [{"item_code": item, "qty": 1, "rate": 900}]
		draft = save_draft({"items": lines})
		total = flt(frappe.db.get_value("Sales Invoice", draft["invoice"], "grand_total"))
		frappe.delete_doc("Sales Invoice", draft["invoice"], force=True,
		                  ignore_permissions=True)
		return checkout({"items": lines,
		                 "tenders": [{"mode": "Cash", "amount": total}]})["invoice"]


class TestLookingABillOut(BillsBase):
	def test_a_bill_can_be_found_by_its_number(self):
		from a3_tex.api.bills import list_bills

		invoice = self.a_bill()
		found = [row["name"] for row in list_bills(query=invoice)["rows"]]
		self.assertIn(invoice, found)

	def test_a_bill_comes_back_whole(self):
		from a3_tex.api.bills import bill

		invoice = self.a_bill()
		doc = bill(invoice)
		self.assertEqual(doc["name"], invoice)
		self.assertEqual(len(doc["items"]), 1)
		self.assertTrue(doc["payments"])
		self.assertTrue(doc["taxes"], "the rate breakup is what the receipt prints")
		self.assertTrue(doc["print_url"])

	def test_the_default_view_is_every_bill_this_shop_has_rung_up(self):
		"""A counter that opens Bills the morning after should not see an empty
		screen. Yesterday's bill is still this shop's bill."""
		from a3_tex.api.bills import list_bills, summary

		invoice = self.a_bill()
		older = add_days(nowdate(), -3)

		whole_book = list_bills()["total"]
		today_only = list_bills(on=nowdate())["total"]
		today_tiles = summary()["bills"]

		frappe.set_user("Administrator")
		frappe.db.set_value("Sales Invoice", invoice, "posting_date", older,
		                    update_modified=False)
		frappe.set_user(self.cashier)

		# Counts, not page one: a shop with a busy day pushes an older bill off it.
		self.assertEqual(list_bills()["total"], whole_book,
		                 "a bill that is not today's is still this shop's bill")
		self.assertEqual(list_bills(on=nowdate())["total"], today_only - 1)
		self.assertEqual(summary()["bills"], today_tiles - 1,
		                 "the tiles are still one day's takings")
		self.assertIn(invoice, [row["name"] for row in list_bills(on=older)["rows"]])

	def test_a_day_can_still_be_asked_for(self):
		from a3_tex.api.bills import list_bills

		invoice = self.a_bill()
		self.assertIn(invoice, [row["name"] for row in list_bills(on=nowdate())["rows"]])

		older = add_days(nowdate(), -3)
		self.assertNotIn(invoice, [row["name"] for row in list_bills(on=older)["rows"]])

	def test_another_shops_bill_stays_out_of_the_list(self):
		"""The list is wider than a day now, so the shop fence is what holds."""
		from a3_tex.api.bills import list_bills

		invoice = self.a_bill()
		frappe.set_user("Administrator")
		frappe.db.set_value("Sales Invoice", invoice, "branch", "Somewhere Else",
		                    update_modified=False)
		frappe.set_user(self.cashier)

		self.assertNotIn(invoice, [row["name"] for row in list_bills()["rows"]])

	def test_a_bill_from_another_shop_is_refused(self):
		from a3_tex.api.bills import bill

		invoice = self.a_bill()
		frappe.db.set_value("Sales Invoice", invoice, "branch", "Somewhere Else",
		                    update_modified=False)
		with self.assertRaises(frappe.PermissionError):
			bill(invoice)


class TestTakingWhatIsOwed(BillsBase):
	def _part_paid(self) -> str:
		"""A bill left short, the way a credit sale leaves one."""
		from a3_tex.api.pos import _build_invoice
		from a3_tex.api.staff import _me

		item = self.an_item()
		session = frappe.get_doc("POS Opening Entry", self.session)
		doc, _cc = _build_invoice({"items": [{"item_code": item, "qty": 2, "rate": 900}]},
		                          _me(), session, draft=False)
		doc.is_pos = 0
		doc.set("payments", [])
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		doc.submit()
		return doc.name

	def test_what_is_owed_can_be_collected(self):
		from a3_tex.api.bills import collect

		invoice = self._part_paid()
		owed = flt(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"))
		self.assertGreater(owed, 0)

		result = collect(invoice, owed)
		self.assertAlmostEqual(flt(result["still_owed"]), 0.0, places=2)
		self.assertTrue(result["payment"])

	def test_more_than_is_owed_is_refused(self):
		from a3_tex.api.bills import collect

		invoice = self._part_paid()
		owed = flt(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount"))
		with self.assertRaises(frappe.ValidationError) as caught:
			collect(invoice, owed + 500)
		self.assertIn("owed", str(caught.exception).lower())

	def test_a_paid_bill_says_so(self):
		from a3_tex.api.bills import collect

		invoice = self.a_bill()
		with self.assertRaises(frappe.ValidationError) as caught:
			collect(invoice, 100)
		self.assertIn("paid in full", str(caught.exception).lower())

	def test_collecting_needs_a_till_open(self):
		"""Money taken at a counter the drawer never hears about is the whole
		failure this app exists to avoid."""
		from a3_tex.api.bills import collect

		invoice = self._part_paid()
		frappe.set_user("Administrator")
		frappe.db.set_value("POS Opening Entry", self.session, "status", "Closed",
		                    update_modified=False)
		frappe.set_user(self.cashier)

		with self.assertRaises(frappe.ValidationError) as caught:
			collect(invoice, 100)
		self.assertIn("till", str(caught.exception).lower())


class TestTheShopsRules(BillsBase):
	def test_a_manager_sees_what_they_may_change(self):
		from a3_tex.api.settings import get_settings

		frappe.set_user(self.manager)
		data = get_settings()
		self.assertTrue(data["can_edit"])
		self.assertTrue(data["groups"])
		self.assertIn("return_window_days", data["fields"])

	def test_a_cashier_may_look_but_not_change(self):
		from a3_tex.api.settings import get_settings, save_settings

		data = get_settings()
		self.assertFalse(data["can_edit"], "a cashier was offered the shop's rules")

		with self.assertRaises(frappe.PermissionError):
			save_settings({"return_window_days": 30})

	def test_a_manager_can_change_a_rule(self):
		from a3_tex.api.settings import save_settings

		frappe.set_user(self.manager)
		self.addCleanup(frappe.db.set_single_value, "A3 Tex Settings",
		                "return_window_days", 7)

		result = save_settings({"return_window_days": 21})
		self.assertIn("return_window_days", result["changed"])
		self.assertEqual(
			frappe.db.get_single_value("A3 Tex Settings", "return_window_days"), 21)

	def test_only_the_listed_rules_can_be_changed(self):
		"""The rest point at accounts and price lists, and belong in the desk."""
		from a3_tex.api.settings import save_settings

		frappe.set_user(self.manager)
		before = frappe.db.get_single_value("A3 Tex Settings", "variance_account")
		save_settings({"variance_account": "Something Made Up"})
		self.assertEqual(
			frappe.db.get_single_value("A3 Tex Settings", "variance_account"), before)

	def _remove_counter(self, name: str):
		"""Take a test till back out, along with any shift opened on it."""
		frappe.set_user("Administrator")
		for entry in frappe.get_all("POS Opening Entry",
		                            filters={"pos_profile": name}, pluck="name"):
			for closing in frappe.get_all("Tex Counter Closing",
			                              filters={"pos_opening_entry": entry}, pluck="name"):
				doc = frappe.get_doc("Tex Counter Closing", closing)
				if doc.docstatus == 1:
					doc.flags.ignore_permissions = True
					doc.cancel()
				frappe.delete_doc("Tex Counter Closing", closing, force=True,
				                  ignore_permissions=True)
			doc = frappe.get_doc("POS Opening Entry", entry)
			if doc.docstatus == 1:
				doc.flags.ignore_permissions = True
				doc.cancel()
			frappe.delete_doc("POS Opening Entry", entry, force=True,
			                  ignore_permissions=True)
		frappe.delete_doc("POS Profile", name, force=True, ignore_permissions=True)

	def test_a_manager_can_put_another_till_on_the_floor(self):
		"""The shop used to have to ring the back office for this."""
		from a3_tex.api.settings import create_counter

		frappe.set_user(self.manager)
		made = create_counter({"code": "C9", "drawer_ceiling": 25000})
		self.addCleanup(self._remove_counter, made["counter"])

		doc = frappe.get_doc("POS Profile", made["counter"])
		self.assertEqual(doc.tex_counter_code, "C9")
		self.assertEqual(doc.custom_branch, self.shop["branch"])
		self.assertTrue(doc.tex_is_tex_counter, "the counter screen would not see it")
		self.assertEqual(doc.warehouse, self.shelf)
		self.assertTrue(doc.payments, "a till that takes no money is not a till")

	def test_the_new_till_takes_money_the_same_ways_as_the_others(self):
		"""A till accepting a different set of tenders from the one beside it is a
		day-close that will not reconcile."""
		from a3_tex.api.settings import create_counter

		frappe.set_user(self.manager)
		made = create_counter({"code": "C8"})
		self.addCleanup(self._remove_counter, made["counter"])

		theirs = set(frappe.get_all(
			"POS Payment Method", filters={"parent": fixtures.COUNTER}, pluck="mode_of_payment"))
		mine = set(frappe.get_all(
			"POS Payment Method", filters={"parent": made["counter"]}, pluck="mode_of_payment"))
		self.assertEqual(mine, theirs)

	def test_a_shift_can_be_opened_on_it_straight_away(self):
		"""The proof: not that a record was written, but that somebody can stand
		at it and bill."""
		from a3_tex.api.counter import close_session, open_session
		from a3_tex.api.settings import create_counter

		frappe.set_user(self.manager)
		made = create_counter({"code": "C7"})
		self.addCleanup(self._remove_counter, made["counter"])

		# This cashier is already holding the fixture till, and one person holds
		# one drawer — so put that one down before picking up the new one.
		frappe.set_user("Administrator")
		frappe.db.set_value("POS Opening Entry", self.session, "status", "Closed",
		                    update_modified=False)
		frappe.set_user(self.cashier)

		session = open_session(made["counter"], {"Cash": 1000})
		self.assertEqual(session["counter"], made["counter"])
		self.assertEqual(session["code"], "C7")
		close_session({"counted_cash": 1000})

	def test_a_cashier_may_not_add_one(self):
		from a3_tex.api.settings import create_counter

		with self.assertRaises(frappe.PermissionError):
			create_counter({"code": "C6"})

	def test_two_tills_cannot_share_a_code(self):
		"""The code is what a cashier and every report call the till."""
		from a3_tex.api.settings import create_counter

		frappe.set_user(self.manager)
		existing = frappe.db.get_value("POS Profile", fixtures.COUNTER, "tex_counter_code")
		with self.assertRaises(frappe.ValidationError) as caught:
			create_counter({"code": existing})
		self.assertIn("already", str(caught.exception).lower())

	def test_a_till_needs_a_code(self):
		from a3_tex.api.settings import create_counter

		frappe.set_user(self.manager)
		with self.assertRaises(frappe.ValidationError):
			create_counter({"code": "   "})

	def test_another_shops_shelf_is_refused(self):
		"""Selling from a shelf the shop does not hold would show stock it cannot
		reach and post movements out of somebody else's godown."""
		from a3_tex.api.settings import create_counter

		frappe.set_user(self.manager)
		with self.assertRaises(frappe.PermissionError):
			create_counter({"code": "C5", "warehouse": "Somewhere Else - XX"})

	def test_a_counter_with_a_till_open_cannot_be_changed(self):
		from a3_tex.api.settings import save_counter

		frappe.set_user(self.manager)
		with self.assertRaises(frappe.ValidationError) as caught:
			save_counter({"counter": fixtures.COUNTER, "code": "XX"})
		self.assertIn("open", str(caught.exception).lower())

	def test_a_counter_from_another_shop_is_refused(self):
		from a3_tex.api.settings import save_counter

		frappe.set_user(self.manager)
		with self.assertRaises(frappe.ValidationError):
			save_counter({"counter": "TEX-NOWHERE-C9", "code": "XX"})
