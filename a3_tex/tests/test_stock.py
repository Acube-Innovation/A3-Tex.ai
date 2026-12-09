# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The stock ledger, and moving things about.

The arithmetic tests here are the point. A ledger that is nearly right is worse
than none — somebody will trust it.
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, flt, nowdate

from a3_tex.tests import fixtures


class StockBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		cls.keeper = cls.shop["manager"]["user"]
		cls.shelf = cls.shop["warehouses"]["selling"]
		cls.damaged = cls.shop["warehouses"]["damaged"]
		frappe.db.commit()

	def setUp(self):
		super().setUp()
		frappe.set_user(self.keeper)
		self.addCleanup(frappe.set_user, "Administrator")

	def a_shirt(self) -> str:
		"""A fresh item for each test.

		`FrappeTestCase` rolls back once per *class* (`addClassCleanup(_rollback_db)`),
		not per test, so anything received in one test is still on the shelf in the
		next. Sharing one SKU makes every absolute assertion depend on the order the
		tests happen to run in.
		"""
		code = f"TEST-LEDGER-{self._testMethodName[5:][:28]}"
		if not frappe.db.exists("Item", code):
			user = frappe.session.user
			frappe.set_user("Administrator")
			item = frappe.new_doc("Item")
			item.item_code = code
			item.item_name = "Test Ledger Kurta"
			item.item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
			item.stock_uom = "Nos"
			item.is_stock_item = 1
			item.tex_item_kind = "Garment"
			if item.meta.has_field("gst_hsn_code"):
				item.gst_hsn_code = fixtures.HSN_GARMENT
			item.flags.ignore_permissions = True
			item.flags.ignore_mandatory = True
			item.insert(ignore_permissions=True)
			frappe.set_user(user)
		return code

	def receive(self, item: str, qty: float, rate: float = 100,
	            warehouse: str | None = None):
		user = frappe.session.user
		frappe.set_user("Administrator")
		fixtures.receive_stock(item, qty, warehouse or self.shelf, rate=rate)
		frappe.set_user(user)


class TestTheLedgerArithmetic(StockBase):
	def test_opening_plus_in_minus_out_is_closing(self):
		"""Seed a known series and check the whole thing adds up."""
		from a3_tex.api.ledger import item_ledger

		item = self.a_shirt()
		self.receive(item, 10, rate=100)
		self.receive(item, 6, rate=120)

		frappe.set_user("Administrator")
		out = frappe.new_doc("Stock Entry")
		out.stock_entry_type = "Material Issue"
		out.company = self.shop["company"]
		out.append("items", {"item_code": item, "qty": 4, "s_warehouse": self.shelf})
		out.flags.ignore_permissions = True
		out.insert(ignore_permissions=True)
		out.submit()
		frappe.set_user(self.keeper)

		ledger = item_ledger(item, from_date=add_days(nowdate(), -1))
		self.assertAlmostEqual(
			flt(ledger["opening"]["qty"]) + ledger["totals"]["in"] - ledger["totals"]["out"],
			flt(ledger["closing"]["qty"]), places=3)

	def test_the_closing_matches_what_the_shelf_says(self):
		from a3_tex.api.ledger import item_ledger

		item = self.a_shirt()
		self.receive(item, 7)

		ledger = item_ledger(item, warehouse=self.shelf,
		                     from_date=add_days(nowdate(), -30))
		held = flt(frappe.db.get_value(
			"Bin", {"item_code": item, "warehouse": self.shelf}, "actual_qty"))
		self.assertAlmostEqual(flt(ledger["closing"]["qty"]), held, places=3)

	def test_the_last_row_s_balance_is_the_closing(self):
		from a3_tex.api.ledger import item_ledger

		item = self.a_shirt()
		self.receive(item, 5)
		self.receive(item, 3)

		ledger = item_ledger(item, warehouse=self.shelf,
		                     from_date=add_days(nowdate(), -30))
		self.assertTrue(ledger["rows"], "no movements came back")
		self.assertAlmostEqual(flt(ledger["rows"][-1]["balance"]),
		                       flt(ledger["closing"]["qty"]), places=3)

	def test_the_balance_is_right_across_two_warehouses(self):
		"""The test that catches anyone reaching for `qty_after_transaction` —
		that column is per warehouse, and would quietly describe one shelf while
		the rows on screen come from two."""
		from a3_tex.api.ledger import item_ledger

		item = self.a_shirt()
		self.receive(item, 10, warehouse=self.shelf)
		self.receive(item, 4, warehouse=self.damaged)

		both = item_ledger(item, from_date=add_days(nowdate(), -30))
		self.assertAlmostEqual(flt(both["closing"]["qty"]), 14.0, places=3)
		self.assertAlmostEqual(flt(both["rows"][-1]["balance"]), 14.0, places=3,
		                       msg="the running balance is not summing both shelves")

		one = item_ledger(item, warehouse=self.shelf, from_date=add_days(nowdate(), -30))
		self.assertAlmostEqual(flt(one["closing"]["qty"]), 10.0, places=3)

	def test_movements_before_the_window_land_in_opening(self):
		from a3_tex.api.ledger import item_ledger

		item = self.a_shirt()
		self.receive(item, 9)

		# A window starting tomorrow has nothing in it, and everything behind it.
		ledger = item_ledger(item, warehouse=self.shelf,
		                     from_date=add_days(nowdate(), 1),
		                     to_date=add_days(nowdate(), 2))
		self.assertAlmostEqual(flt(ledger["opening"]["qty"]), 9.0, places=3)
		self.assertEqual(ledger["rows"], [])

	def test_the_value_follows_the_quantity(self):
		from a3_tex.api.ledger import item_ledger

		item = self.a_shirt()
		self.receive(item, 10, rate=100)

		ledger = item_ledger(item, warehouse=self.shelf,
		                     from_date=add_days(nowdate(), -30))
		held = flt(frappe.db.get_value(
			"Bin", {"item_code": item, "warehouse": self.shelf}, "stock_value"))
		self.assertAlmostEqual(flt(ledger["closing"]["value"]), held, places=2)


class TestTheLedgerReads(StockBase):
	def test_every_row_says_what_it_was_and_links_to_it(self):
		from a3_tex.api.ledger import item_ledger

		item = self.a_shirt()
		self.receive(item, 5)

		row = item_ledger(item, from_date=add_days(nowdate(), -30))["rows"][-1]
		self.assertEqual(row["what"], "Moved in")
		self.assertTrue(row["voucher_no"])
		self.assertTrue(row["url"], "no way through to the document behind the row")

	def test_a_sale_names_the_customer(self):
		from a3_tex.api.ledger import item_ledger

		item = self.a_shirt()
		self.receive(item, 10)
		fixtures.ensure_customer()

		session = fixtures.open_till(self.keeper, counter=fixtures.COUNTER_2)
		fixtures.bill(session, [{"item_code": item, "qty": 1, "rate": 900}],
		              [{"mode": "Cash", "amount": 900}])

		rows = item_ledger(item, from_date=add_days(nowdate(), -30))["rows"]
		sale = [row for row in rows if row["voucher_type"] == "Sales Invoice"]
		self.assertTrue(sale, "the sale is not in the ledger")
		self.assertEqual(sale[-1]["what"], "Sold")
		self.assertEqual(sale[-1]["party"], fixtures.WALK_IN)

	def test_a_refund_reads_as_coming_back_not_as_sold(self):
		"""A Sales Invoice with stock coming *in* is a refund. Labelling it "Sold"
		is how a ledger stops being believed."""
		from a3_tex.api.ledger import _movement_name

		self.assertEqual(_movement_name("Sales Invoice", -1), "Sold")
		self.assertEqual(_movement_name("Sales Invoice", 1), "Came back")
		self.assertEqual(_movement_name("Purchase Receipt", 1), "Received")
		self.assertEqual(_movement_name("Purchase Receipt", -1), "Sent back")

	def test_another_shop_s_warehouse_is_refused(self):
		from a3_tex.api.ledger import item_ledger

		item = self.a_shirt()
		self.receive(item, 3)
		with self.assertRaises(frappe.ValidationError):
			item_ledger(item, warehouse="Somebody Elses Shelf - X")

	def test_the_export_is_the_same_ledger_flat(self):
		from a3_tex.api.ledger import export_rows

		item = self.a_shirt()
		self.receive(item, 4)

		rows = export_rows(item, warehouse=self.shelf, from_date=add_days(nowdate(), -30))
		self.assertEqual(rows[0][0], "Date")
		self.assertEqual(rows[1][1], "Opening")
		self.assertEqual(rows[-1][1], "Closing")


class TestTheShelf(StockBase):
	def test_live_stock_reads_the_bin(self):
		from a3_tex.api.stock import live_stock

		item = self.a_shirt()
		self.receive(item, 12)

		rows = live_stock(query="Kurta")["rows"]
		mine = [row for row in rows if row["item_code"] == item]
		self.assertTrue(mine)
		self.assertEqual(flt(mine[0]["available"]), 12.0)

	def test_by_style_lays_the_shelf_out_as_a_size_run(self):
		from a3_tex.api.stock import by_style
		from erpnext.controllers.item_variant import get_variant

		before = {}
		for size in ("S", "M", "L"):
			code = get_variant(fixtures.STYLE, args={"Tex Size": size,
			                                         "Tex Colour": "Navy Blue"})
			before[size] = flt(frappe.db.get_value(
				"Bin", {"item_code": code, "warehouse": self.shelf}, "actual_qty"))
			self.receive(code, 4)

		styles = by_style(query="Kurta")
		mine = [s for s in styles if s["template"] == fixtures.STYLE]
		self.assertTrue(mine)
		grid = mine[0]
		self.assertLess(grid["sizes"].index("S"), grid["sizes"].index("M"),
		                "sizes are not in chart order")
		self.assertEqual(
			flt(grid["cells"]["M|Navy Blue"]["available"]) - before["M"], 4.0)

	def test_the_kpis_add_up(self):
		from a3_tex.api.stock import kpis

		item = self.a_shirt()
		self.receive(item, 6, rate=250)

		numbers = kpis()
		self.assertGreaterEqual(numbers["pieces"], 6)
		self.assertGreater(numbers["value"], 0)


class TestMoving(StockBase):
	def test_stock_moves_between_shelves(self):
		from a3_tex.api.stock import move_stock

		item = self.a_shirt()
		self.receive(item, 10)

		move_stock({"from_warehouse": self.shelf, "to_warehouse": self.damaged,
		            "items": [{"item_code": item, "qty": 3}]})

		self.assertEqual(flt(frappe.db.get_value(
			"Bin", {"item_code": item, "warehouse": self.damaged}, "actual_qty")), 3.0)

	def test_a_write_off_goes_to_the_damaged_shelf(self):
		from a3_tex.api.stock import write_off

		item = self.a_shirt()
		self.receive(item, 8)

		write_off({"items": [{"item_code": item, "qty": 2}]})
		self.assertEqual(flt(frappe.db.get_value(
			"Bin", {"item_code": item, "warehouse": self.damaged}, "actual_qty")), 2.0)

	def test_moving_to_another_shop_is_refused(self):
		from a3_tex.api.stock import move_stock

		item = self.a_shirt()
		self.receive(item, 5)
		with self.assertRaises(frappe.PermissionError):
			move_stock({"from_warehouse": self.shelf,
			            "to_warehouse": "Somebody Elses Shelf - X",
			            "items": [{"item_code": item, "qty": 1}]})

	def test_moving_onto_the_same_shelf_is_refused(self):
		from a3_tex.api.stock import move_stock

		item = self.a_shirt()
		self.receive(item, 5)
		with self.assertRaises(frappe.ValidationError):
			move_stock({"from_warehouse": self.shelf, "to_warehouse": self.shelf,
			            "items": [{"item_code": item, "qty": 1}]})

	def test_a_physical_count_corrects_the_shelf(self):
		from a3_tex.api.stock import adjust_stock

		item = self.a_shirt()
		self.receive(item, 10)

		adjust_stock({"warehouse": self.shelf,
		              "items": [{"item_code": item, "qty": 8}]})
		self.assertEqual(flt(frappe.db.get_value(
			"Bin", {"item_code": item, "warehouse": self.shelf}, "actual_qty")), 8.0)

	def test_a_count_that_matches_says_so_plainly(self):
		from a3_tex.api.stock import adjust_stock

		item = self.a_shirt()
		self.receive(item, 6)

		with self.assertRaises(frappe.ValidationError) as caught:
			adjust_stock({"warehouse": self.shelf,
			              "items": [{"item_code": item, "qty": 6}]})
		self.assertIn("nothing to adjust", str(caught.exception).lower())

	def test_asking_for_more_raises_a_material_request(self):
		from a3_tex.api.stock import request_procurement

		item = self.a_shirt()
		result = request_procurement({"items": [{"item_code": item, "qty": 20}]})
		self.assertTrue(result["request"])
		self.assertEqual(
			frappe.db.get_value("Material Request", result["request"],
			                    "material_request_type"), "Purchase")
