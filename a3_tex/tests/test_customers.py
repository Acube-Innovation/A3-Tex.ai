# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The customers screen: a list you can open, not a search box you must guess at."""

import frappe
from frappe.tests.utils import FrappeTestCase

from frappe.utils import flt

from a3_tex.tests import fixtures
from a3_tex.utils import parties


class CustomersBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		cls.cashier = cls.shop["cashier"]["user"]
		fixtures.ensure_customer()
		frappe.db.commit()

	def setUp(self):
		super().setUp()
		frappe.set_user(self.cashier)
		self.addCleanup(frappe.set_user, "Administrator")

	def someone(self, name: str, mobile: str) -> str:
		frappe.set_user("Administrator")
		if not frappe.db.exists("Customer", name):
			doc = frappe.new_doc("Customer")
			doc.customer_name = name
			doc.customer_type = "Individual"
			doc.customer_group = parties.customer_group()
			doc.territory = parties.territory()
			if doc.meta.has_field("tex_mobile_no"):
				doc.tex_mobile_no = mobile
			doc.flags.ignore_permissions = True
			doc.insert(ignore_permissions=True)
		frappe.set_user(self.cashier)
		return name


class TestTheListOpensWithSomethingOnIt(CustomersBase):
	"""The screen used to render nothing until two characters were typed.

	`search` is a type-ahead and answers nothing below two characters, and the
	page had no other source — so a counter opening Customers saw a blank page
	and no way to tell whether the shop had any customers at all.
	"""

	def test_it_lists_without_being_asked_anything(self):
		from a3_tex.api.customer import list_customers

		self.someone("Devika Suresh", "9061225577")
		data = list_customers()

		self.assertGreater(data["total"], 0)
		self.assertTrue(data["rows"], "the list must open with rows on it")

	def test_a_search_narrows_the_same_list(self):
		from a3_tex.api.customer import list_customers

		self.someone("Thomas Varghese", "9744332210")
		everyone = list_customers()["total"]
		found = list_customers(query="Varghese")

		self.assertEqual([r["customer_name"] for r in found["rows"]], ["Thomas Varghese"])
		self.assertLess(found["total"], everyone)

	def test_a_mobile_number_finds_the_person(self):
		"""What a counter actually types when somebody reads out their number."""
		from a3_tex.api.customer import list_customers

		self.someone("Sameera Beevi", "9846778890")
		found = list_customers(query="9846778890")

		self.assertEqual([r["customer_name"] for r in found["rows"]], ["Sameera Beevi"])

	def test_it_pages_rather_than_returning_the_whole_shop(self):
		from a3_tex.api.customer import list_customers

		for i in range(4):
			self.someone("Pager Test %d" % i, "90000000%02d" % i)

		first = list_customers(page=1, page_size=2)
		self.assertEqual(len(first["rows"]), 2)
		self.assertEqual(first["pages"], max(1, -(-first["total"] // 2)))

		if first["pages"] > 1:
			second = list_customers(page=2, page_size=2)
			self.assertNotEqual([r["name"] for r in first["rows"]],
			                    [r["name"] for r in second["rows"]])

	def test_the_type_ahead_still_says_nothing_to_one_letter(self):
		"""The POS picker relies on that; this change must not have moved it."""
		from a3_tex.api.customer import search

		self.assertEqual(search(query="a"), [])


class TestANewCustomerIsFiledAsAPerson(CustomersBase):
	"""`customer_group` is what a Pricing Rule matches on, so the default matters."""

	def test_the_default_group_is_the_retail_one(self):
		if not frappe.db.exists("Customer Group", parties.RETAIL_GROUP):
			self.skipTest("no customer group tree on this site")
		self.assertEqual(parties.customer_group(), parties.RETAIL_GROUP)

	def test_a_customer_saved_at_the_counter_gets_a_group(self):
		from a3_tex.api.customer import save

		frappe.set_user(self.cashier)
		row = save({"customer_name": "Counter Made Customer", "mobile_no": "9812345670"})
		group = frappe.db.get_value("Customer", row["name"], "customer_group")
		self.assertTrue(group, "a customer with no group groups into a blank forever")


class TheCounterPanel(CustomersBase):
	"""The two cards and the "Lately" list under them must tell one story."""

	def setUp(self):
		super().setUp()
		for name in frappe.get_all("POS Opening Entry",
		                           filters={"status": "Open", "docstatus": 1}, pluck="name"):
			frappe.db.set_value("POS Opening Entry", name, "status", "Closed",
			                    update_modified=False)
		self.session = fixtures.open_till(self.cashier)
		frappe.set_user(self.cashier)

	def shopper(self) -> str:
		"""Somebody with a history: two purchases, one of them partly returned."""
		who = self.someone("Panel Test Shopper", "9800011122")
		frappe.set_user("Administrator")
		item = fixtures.ensure_style()
		from erpnext.controllers.item_variant import get_variant

		code = get_variant(item, args={"Tex Size": "M", "Tex Colour": "Maroon"})
		fixtures.receive_stock(code, 20, self.shop["warehouses"]["selling"], rate=400)
		fixtures.set_price(code, 500)

		first = fixtures.bill(self.session, [{"item_code": code, "qty": 2, "rate": 500}],
		                      [{"mode": "Cash", "amount": 1000}], customer=who)
		fixtures.bill(self.session, [{"item_code": code, "qty": 1, "rate": 500}],
		              [{"mode": "Cash", "amount": 500}], customer=who)
		fixtures.bill(self.session, [{"item_code": code, "qty": -1, "rate": 500}],
		              [{"mode": "Cash", "amount": -500}], customer=who, is_return_of=first)
		# No commit: FrappeTestCase rolls the class back, and committing here
		# would leave this shopper's stock and bills behind for whatever runs next.
		frappe.set_user(self.cashier)
		return who

	def test_a_return_is_not_another_visit(self):
		"""Counting it would make an unhappy customer look like a regular."""
		from a3_tex.api.customer import customer_bills, profile

		who = self.shopper()
		card = profile(who)
		listed = customer_bills(who, page_size=50)

		sales = [row for row in listed["rows"] if not row["is_return"]]
		self.assertEqual(card["visits"], len(sales))
		self.assertLess(card["visits"], listed["total"], "the return must not count as a visit")

	def test_a_refund_comes_off_what_they_spent(self):
		from a3_tex.api.customer import customer_bills, profile

		who = self.shopper()
		card = profile(who)
		rows = customer_bills(who, page_size=50)["rows"]

		self.assertAlmostEqual(card["spent"],
		                       sum(flt(row["grand_total"]) for row in rows), places=2)
		self.assertLess(card["spent"],
		                sum(flt(r["grand_total"]) for r in rows if not r["is_return"]))

	def test_the_card_counts_this_shop_only(self):
		"""Rule 5. The list below is branch-scoped; a summary that is not would
		put a figure on screen that the rows visibly contradict."""
		from a3_tex.api.customer import customer_bills, profile

		who = self.shopper()
		if not frappe.get_meta("Sales Invoice").has_field("branch"):
			self.skipTest("no branch dimension on this site")

		mine = profile(who)["visits"]
		everywhere = frappe.db.count(
			"Sales Invoice", {"customer": who, "docstatus": 1, "is_return": 0})
		listed = customer_bills(who, page_size=50)["total"]

		self.assertLessEqual(mine, everywhere)
		self.assertEqual(listed, frappe.db.count("Sales Invoice", {
			"customer": who, "docstatus": 1, "branch": self.shop["branch"]}))

	def test_lately_pages_at_eight(self):
		from a3_tex.api.customer import customer_bills

		who = self.shopper()
		page = customer_bills(who, page=1, page_size=8)
		self.assertLessEqual(len(page["rows"]), 8)
		self.assertEqual(page["pages"], max(1, -(-page["total"] // 8)))

	def test_a_bill_opens_without_leaving_the_screen(self):
		"""The row calls bills.bill, which must answer for this shop's invoice."""
		from a3_tex.api.bills import bill as bill_detail
		from a3_tex.api.customer import customer_bills

		who = self.shopper()
		first = customer_bills(who)["rows"][0]["name"]
		doc = bill_detail(first)

		self.assertEqual(doc["name"], first)
		self.assertTrue(doc["items"], "the modal has nothing to show without lines")
		self.assertIn("grand", doc["totals"])
