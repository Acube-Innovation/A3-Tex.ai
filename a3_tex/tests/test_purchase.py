# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Buying: the size run, the chain, and the price set when goods land."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from a3_tex.tests import fixtures


class PurchaseBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		cls.buyer = cls.shop["manager"]["user"]      # holds Tex Branch Manager
		cls.shelf = cls.shop["warehouses"]["selling"]
		cls.supplier = fixtures.ensure_supplier()

		from a3_tex.setup import tax

		tax.run(company=cls.shop["company"])
		frappe.db.commit()

	def setUp(self):
		super().setUp()
		frappe.set_user(self.buyer)
		self.addCleanup(frappe.set_user, "Administrator")

	def a_run(self, colour: str = "Maroon", rate: float = 420,
	          selling: float = 999) -> dict:
		"""One style, one colour, four sizes — the shape the grid posts."""
		return {
			"template": fixtures.STYLE,
			"colour": colour,
			"rate": rate,
			"mrp": selling,
			"selling_rate": selling,
			"run": {"S": 2, "M": 4, "L": 6, "XL": 4},
		}

	def flow(self, value: str):
		frappe.db.set_single_value("A3 Tex Settings", "purchase_flow", value)
		self.addCleanup(frappe.db.set_single_value, "A3 Tex Settings", "purchase_flow",
		                "Order, Receipt then Invoice")


class TestWhatTheDeliveryComesTo(PurchaseBase):
	"""`totals` is the only way the buying screen can show GST before posting."""

	def registered(self, gstin: str) -> str:
		"""The fixture supplier, with a GSTIN on it for this test."""
		frappe.db.set_value("Supplier", self.supplier, "gstin", gstin,
		                    update_modified=False)
		frappe.db.set_value("Supplier", self.supplier, "gst_category",
		                    "Registered Regular", update_modified=False)
		self.addCleanup(frappe.db.set_value, "Supplier", self.supplier, "gstin", None,
		                update_modified=False)
		return self.supplier

	def state(self) -> str | None:
		from a3_tex.utils.branch import get_branch_profile_value

		return get_branch_profile_value(self.shop["branch"], "state_code")

	def test_the_figures_agree_with_the_document_that_would_be_posted(self):
		from a3_tex.api.purchase import save_purchase, totals

		asked = {"doctype": "Purchase Invoice", "supplier": self.supplier,
		         "rows": [self.a_run()]}
		said = totals(asked)
		saved = save_purchase(asked)
		doc = frappe.get_doc("Purchase Invoice", saved["name"])

		self.assertAlmostEqual(flt(said["before_gst"]), flt(doc.total), places=2)
		self.assertAlmostEqual(flt(said["gst"]), flt(doc.total_taxes_and_charges), places=2)
		self.assertAlmostEqual(flt(said["after_gst"]),
		                       flt(doc.rounded_total) or flt(doc.grand_total), places=2)
		self.assertAlmostEqual(flt(said["pieces"]), 16.0, places=2)

	def test_asking_what_it_comes_to_writes_nothing_down(self):
		"""It runs on every keystroke across a size run. A document number burnt
		per keystroke would fill the purchase list with abandoned drafts."""
		from a3_tex.api.purchase import totals

		before = frappe.db.count("Purchase Invoice") + frappe.db.count("Purchase Order")
		for qty in (2, 4, 6):
			run = self.a_run()
			run["run"]["M"] = qty
			totals({"doctype": "Purchase Invoice", "supplier": self.supplier,
			        "rows": [run]})

		self.assertEqual(
			frappe.db.count("Purchase Invoice") + frappe.db.count("Purchase Order"), before)

	def test_an_empty_delivery_comes_to_nothing(self):
		from a3_tex.api.purchase import totals

		said = totals({"supplier": self.supplier, "rows": []})
		self.assertEqual(flt(said["after_gst"]), 0.0)
		self.assertEqual(flt(said["gst"]), 0.0)


class TestTheInputGstOnABill(PurchaseBase):
	"""`setup/tax.py` seeds Input GST templates and nothing reached for them, so
	every purchase posted with no tax rows — the whole input credit on a
	registered mill's bill going unrecorded."""

	HOME = "32"        # Kerala, where the shop is for the length of these tests

	def setUp(self):
		super().setUp()
		profile = frappe.db.get_value(
			"Tex Branch Profile", {"branch": self.shop["branch"]}, "name")
		was = frappe.db.get_value("Tex Branch Profile", profile, "state_code")
		frappe.db.set_value("Tex Branch Profile", profile, "state_code", self.HOME,
		                    update_modified=False)
		self.addCleanup(frappe.db.set_value, "Tex Branch Profile", profile,
		                "state_code", was, update_modified=False)

	def registered(self, state: str) -> None:
		frappe.db.set_value("Supplier", self.supplier, "gstin",
		                    state + "AAACT5678K1ZZ", update_modified=False)
		self.addCleanup(frappe.db.set_value, "Supplier", self.supplier, "gstin", None,
		                update_modified=False)

	def test_a_supplier_in_this_state_brings_cgst_and_sgst(self):
		from a3_tex.api.purchase import save_purchase

		self.registered(self.HOME)
		saved = save_purchase({"doctype": "Purchase Invoice", "supplier": self.supplier,
		                       "rows": [self.a_run()]})
		doc = frappe.get_doc("Purchase Invoice", saved["name"])

		self.assertIn("In-state", doc.taxes_and_charges or "")
		self.assertGreater(flt(doc.total_taxes_and_charges), 0,
		                   "no input GST on a registered bill")

	def test_a_supplier_elsewhere_brings_igst(self):
		from a3_tex.api.purchase import save_purchase

		self.registered("33")          # Tamil Nadu: a mill across the border
		saved = save_purchase({"doctype": "Purchase Invoice", "supplier": self.supplier,
		                       "rows": [self.a_run()]})
		doc = frappe.get_doc("Purchase Invoice", saved["name"])

		self.assertIn("Out-state", doc.taxes_and_charges or "")
		self.assertTrue(doc.taxes, "an out-of-state bill carried no tax rows")

	def test_an_unregistered_supplier_charges_none(self):
		"""Nothing was charged, so there is nothing to claim back."""
		from a3_tex.api.purchase import save_purchase

		saved = save_purchase({"doctype": "Purchase Invoice", "supplier": self.supplier,
		                       "rows": [self.a_run()]})
		doc = frappe.get_doc("Purchase Invoice", saved["name"])

		self.assertFalse(doc.taxes_and_charges)
		self.assertEqual(flt(doc.total_taxes_and_charges), 0.0)


class TestTheMillsDiscount(PurchaseBase):
	def test_rupees_off_come_off_the_bill_the_mill_printed(self):
		""""Less 500" at the bottom of their bill means the total falls by 500,
		tax and all — not by 500 with the GST put back on top."""
		from a3_tex.api.purchase import totals

		frappe.db.set_value("Supplier", self.supplier, "gstin", "33AAACT5678K1ZZ",
		                    update_modified=False)
		self.addCleanup(frappe.db.set_value, "Supplier", self.supplier, "gstin", None,
		                update_modified=False)

		asked = {"doctype": "Purchase Invoice", "supplier": self.supplier,
		         "rows": [self.a_run()]}
		before = flt(totals(asked)["after_gst"])
		after = totals({**asked, "discount_amount": 500})

		self.assertAlmostEqual(flt(after["discount"]), 500.0, places=2)
		self.assertAlmostEqual(before - flt(after["after_gst"]), 500.0, delta=1.0)

	def test_a_discount_taken_back_off_does_not_linger(self):
		"""A draft re-saved without one used to keep billing the old figure."""
		from a3_tex.api.purchase import save_purchase

		asked = {"doctype": "Purchase Invoice", "supplier": self.supplier,
		         "rows": [self.a_run()], "discount_amount": 500}
		saved = save_purchase(asked)
		self.assertAlmostEqual(
			flt(frappe.db.get_value("Purchase Invoice", saved["name"], "discount_amount")),
			500.0, places=2)

		save_purchase({**asked, "name": saved["name"], "discount_amount": 0})
		self.assertAlmostEqual(
			flt(frappe.db.get_value("Purchase Invoice", saved["name"], "discount_amount")),
			0.0, places=2)


class TestTheirBillNumber(PurchaseBase):
	def test_a_receipt_keeps_the_number_the_buyer_typed(self):
		"""A receipt has no `bill_no`, so writing one there was dropped in
		silence — the number off the docket simply vanished."""
		from a3_tex.api.purchase import open_purchase, save_purchase

		self.flow("Receipt then Invoice")
		saved = save_purchase({"supplier": self.supplier, "bill_no": "MILL/DOCKET/41",
		                       "rows": [self.a_run()]})
		self.assertEqual(saved["doctype"], "Purchase Receipt")
		self.assertEqual(open_purchase("Purchase Receipt", saved["name"])["bill_no"],
		                 "MILL/DOCKET/41")

	def test_an_invoice_still_keeps_it_as_the_bill_number(self):
		from a3_tex.api.purchase import open_purchase, save_purchase

		saved = save_purchase({"doctype": "Purchase Invoice", "supplier": self.supplier,
		                       "bill_no": "MILL/2026/41", "rows": [self.a_run()]})
		self.assertEqual(
			frappe.db.get_value("Purchase Invoice", saved["name"], "bill_no"),
			"MILL/2026/41")
		self.assertEqual(open_purchase("Purchase Invoice", saved["name"])["bill_no"],
		                 "MILL/2026/41")


class TestTheSizeRun(PurchaseBase):
	def test_a_size_run_becomes_one_line_per_size(self):
		"""Eighteen pieces, five keystrokes — the whole argument for variants."""
		from a3_tex.api.purchase import save_purchase

		result = save_purchase({
			"doctype": "Purchase Order", "supplier": self.supplier,
			"rows": [self.a_run()],
		})
		self.assertEqual(result["lines"], 4, "the run should make four lines")
		self.assertEqual(flt(result["qty"]), 16.0)

		doc = frappe.get_doc("Purchase Order", result["name"])
		sizes = sorted(row.get("tex_size") for row in doc.items)
		self.assertEqual(sizes, ["L", "M", "S", "XL"])
		for row in doc.items:
			self.assertEqual(row.get("tex_colour"), "Maroon")

	def test_a_size_the_shop_has_never_bought_is_created_on_the_spot(self):
		"""A shop that has never stocked a 3XL should still be able to buy one."""
		from a3_tex.api.purchase import save_purchase
		from erpnext.controllers.item_variant import get_variant

		args = {"Tex Size": "3XL", "Tex Colour": "Mustard"}
		self.assertIsNone(get_variant(fixtures.STYLE, args=args))

		save_purchase({
			"doctype": "Purchase Order", "supplier": self.supplier,
			"rows": [{"template": fixtures.STYLE, "colour": "Mustard", "rate": 420,
			          "run": {"3XL": 3}}],
		})
		self.assertTrue(get_variant(fixtures.STYLE, args=args))

	def test_empty_cells_in_the_run_are_skipped(self):
		from a3_tex.api.purchase import save_purchase

		result = save_purchase({
			"doctype": "Purchase Order", "supplier": self.supplier,
			"rows": [{"template": fixtures.STYLE, "colour": "Navy Blue", "rate": 420,
			          "run": {"S": 0, "M": 5, "L": 0, "XL": 2}}],
		})
		self.assertEqual(result["lines"], 2)
		self.assertEqual(flt(result["qty"]), 7.0)

	def test_a_flat_item_needs_no_run(self):
		from a3_tex.api.purchase import save_purchase

		result = save_purchase({
			"doctype": "Purchase Order", "supplier": self.supplier,
			"rows": [{"item_code": fixtures.FABRIC, "qty": 120, "rate": 145}],
		})
		self.assertEqual(result["lines"], 1)
		self.assertEqual(flt(result["qty"]), 120.0)


class TestTheChain(PurchaseBase):
	def test_the_full_cycle_runs_order_receipt_bill(self):
		from a3_tex.api.purchase import (
			make_invoice_from_receipt, make_receipt_from_order, save_purchase,
			submit_purchase,
		)

		order = save_purchase({"supplier": self.supplier, "rows": [self.a_run()]})
		self.assertEqual(order["doctype"], "Purchase Order")
		submit_purchase("Purchase Order", order["name"])

		receipt = make_receipt_from_order(order["name"])
		self.assertEqual(receipt["doctype"], "Purchase Receipt")
		submit_purchase("Purchase Receipt", receipt["name"], print_labels=0)

		bill = make_invoice_from_receipt(receipt["name"], bill_no="MILL/2026/118",
		                                bill_date="2026-09-01")
		self.assertEqual(bill["doctype"], "Purchase Invoice")
		self.assertEqual(frappe.db.get_value("Purchase Invoice", bill["name"], "bill_no"),
		                 "MILL/2026/118")

	def test_receiving_goods_puts_them_on_the_shelf(self):
		from a3_tex.api.purchase import save_purchase, submit_purchase

		self.flow("Receipt then Invoice")
		receipt = save_purchase({"supplier": self.supplier, "rows": [self.a_run()]})
		self.assertEqual(receipt["doctype"], "Purchase Receipt")

		submit_purchase("Purchase Receipt", receipt["name"], print_labels=0)
		doc = frappe.get_doc("Purchase Receipt", receipt["name"])
		for row in doc.items:
			held = flt(frappe.db.get_value(
				"Bin", {"item_code": row.item_code, "warehouse": row.warehouse}, "actual_qty"))
			self.assertGreaterEqual(held, flt(row.qty))

	def test_the_one_document_flow_posts_stock_and_the_bill_together(self):
		from a3_tex.api.purchase import save_purchase, submit_purchase

		self.flow("Invoice with Stock")
		bill = save_purchase({"supplier": self.supplier, "bill_no": "MILL/2026/9",
		                      "rows": [self.a_run()]})
		self.assertEqual(bill["doctype"], "Purchase Invoice")

		submit_purchase("Purchase Invoice", bill["name"], print_labels=0)
		doc = frappe.get_doc("Purchase Invoice", bill["name"])
		self.assertEqual(doc.update_stock, 1)
		self.assertTrue(frappe.db.exists("Stock Ledger Entry",
		                                 {"voucher_no": doc.name, "is_cancelled": 0}))

	def test_the_flow_setting_decides_which_document_is_made(self):
		from a3_tex.api.purchase import bootstrap

		for flow, expected in (("Order, Receipt then Invoice", "Purchase Order"),
		                       ("Receipt then Invoice", "Purchase Receipt"),
		                       ("Invoice with Stock", "Purchase Invoice")):
			with self.subTest(flow=flow):
				self.flow(flow)
				self.assertEqual(bootstrap()["first_stage"], expected)

	def test_the_screen_can_ask_for_a_different_stage(self):
		"""The setting is a default, not a cage."""
		from a3_tex.api.purchase import save_purchase

		self.flow("Order, Receipt then Invoice")
		result = save_purchase({"doctype": "Purchase Receipt", "supplier": self.supplier,
		                        "rows": [self.a_run()]})
		self.assertEqual(result["doctype"], "Purchase Receipt")


class TestPricesAndRates(PurchaseBase):
	def test_the_rate_on_the_supplier_s_bill_wins(self):
		"""`set_missing_values` fills from `last_purchase_rate`, which rewrites
		the figure somebody is copying off a piece of paper."""
		from a3_tex.api.purchase import save_purchase, submit_purchase

		self.flow("Receipt then Invoice")
		first = save_purchase({"supplier": self.supplier,
		                       "rows": [self.a_run(rate=420)]})
		submit_purchase("Purchase Receipt", first["name"], print_labels=0)

		second = save_purchase({"supplier": self.supplier,
		                        "rows": [self.a_run(rate=455)]})
		doc = frappe.get_doc("Purchase Receipt", second["name"])
		for row in doc.items:
			self.assertEqual(flt(row.rate), 455.0,
			                 "the last purchase rate overwrote what was typed")

	def test_the_selling_price_is_published_when_the_goods_land(self):
		"""Which is when a cloth shop actually decides it."""
		from a3_tex.api.purchase import save_purchase, submit_purchase

		self.flow("Receipt then Invoice")
		receipt = save_purchase({
			"supplier": self.supplier,
			"rows": [self.a_run(colour="Navy Blue", rate=420, selling=1150)],
		})
		result = submit_purchase("Purchase Receipt", receipt["name"], print_labels=0)
		self.assertEqual(result["prices_published"], 4)

		doc = frappe.get_doc("Purchase Receipt", receipt["name"])
		item = doc.items[0].item_code
		price = frappe.db.get_value(
			"Item Price",
			{"item_code": item, "price_list": fixtures.PRICE_LIST}, "price_list_rate")
		self.assertEqual(flt(price), 1150.0)
		self.assertEqual(flt(frappe.db.get_value("Item", item, "tex_mrp")), 1150.0)

	def test_a_margin_is_worked_out_for_the_buyer_to_see(self):
		from a3_tex.api.purchase import save_purchase

		result = save_purchase({
			"doctype": "Purchase Receipt", "supplier": self.supplier,
			"rows": [self.a_run(rate=500, selling=1000)],
		})
		doc = frappe.get_doc("Purchase Receipt", result["name"])
		self.assertEqual(flt(doc.items[0].tex_margin_percent), 50.0)

	def test_a_suggested_price_warns_near_the_gst_boundary(self):
		from a3_tex.api.purchase import suggest_selling_rate
		from erpnext.controllers.item_variant import get_variant

		item = get_variant(fixtures.STYLE, args={"Tex Size": "M", "Tex Colour": "Maroon"})
		hint = suggest_selling_rate(item, purchase_rate=500, mrp=1020)
		self.assertEqual(hint["suggested"], 1020)
		self.assertIsNotNone(hint["slab_hint"], "no warning just over Rs 1,000")

	def test_cloth_bought_by_the_than_is_kept_by_the_metre(self):
		from a3_tex.api.purchase import save_purchase, submit_purchase

		self.flow("Receipt then Invoice")
		receipt = save_purchase({
			"supplier": self.supplier,
			"rows": [{"item_code": fixtures.FABRIC, "qty": 4, "rate": 4350,
			          "uom": "Than", "conversion_factor": 30}],
		})
		submit_purchase("Purchase Receipt", receipt["name"], print_labels=0)

		doc = frappe.get_doc("Purchase Receipt", receipt["name"])
		self.assertEqual(doc.items[0].uom, "Than")
		self.assertEqual(flt(doc.items[0].stock_qty), 120.0,
		                 "four than at thirty metres should be 120 metres of stock")


class TestScoping(PurchaseBase):
	def test_a_purchase_carries_the_shop_that_raised_it(self):
		from a3_tex.api.purchase import save_purchase

		result = save_purchase({"doctype": "Purchase Order", "supplier": self.supplier,
		                        "rows": [self.a_run()]})
		self.assertEqual(
			frappe.db.get_value("Purchase Order", result["name"], "branch"),
			self.shop["branch"])

	def test_a_document_from_another_shop_is_refused(self):
		from a3_tex.api.purchase import open_purchase, save_purchase

		result = save_purchase({"doctype": "Purchase Order", "supplier": self.supplier,
		                        "rows": [self.a_run()]})
		frappe.db.set_value("Purchase Order", result["name"], "branch", "Somewhere Else",
		                    update_modified=False)
		# The manager is unrestricted, so scope the check to a counter role.
		frappe.set_user(self.shop["cashier"]["user"])
		with self.assertRaises(frappe.PermissionError):
			open_purchase("Purchase Order", result["name"])

	def test_only_a_purchase_document_can_be_opened(self):
		from a3_tex.api.purchase import open_purchase

		with self.assertRaises(frappe.ValidationError):
			open_purchase("Sales Invoice", "anything")


class TestSuppliers(PurchaseBase):
	def test_a_supplier_can_be_added_from_the_screen(self):
		from a3_tex.api.suppliers import save

		result = save({"supplier_name": "Test Weavers", "category": "Wholesaler / Distributor",
		               "credit_days": 21})
		self.assertEqual(result["name"], "Test Weavers")
		self.assertEqual(result["credit_days"], 21)

	def test_a_short_gstin_is_refused_in_plain_words(self):
		from a3_tex.api.suppliers import save

		with self.assertRaises(frappe.ValidationError) as caught:
			save({"supplier_name": "Test Bad GSTIN", "gstin": "32ABC"})
		self.assertIn("15 characters", str(caught.exception))

	def test_the_profile_shows_what_has_been_bought(self):
		from a3_tex.api.purchase import save_purchase, submit_purchase
		from a3_tex.api.suppliers import profile

		self.flow("Invoice with Stock")
		bill = save_purchase({"supplier": self.supplier, "bill_no": "MILL/2026/77",
		                      "rows": [self.a_run(rate=400)]})
		submit_purchase("Purchase Invoice", bill["name"], print_labels=0)

		row = profile(self.supplier)
		self.assertGreater(flt(row["bought"]), 0)
		self.assertTrue(any(r["name"] == bill["name"] for r in row["recent"]))


class TestThePaperwork(PurchaseBase):
	def test_the_goods_receipt_note_renders(self):
		from frappe.www.printview import get_html_and_style

		from a3_tex.api.purchase import save_purchase, submit_purchase

		self.flow("Receipt then Invoice")
		receipt = save_purchase({
			"supplier": self.supplier,
			"rows": [self.a_run(), {"item_code": fixtures.FABRIC, "qty": 60, "rate": 145}],
		})
		submit_purchase("Purchase Receipt", receipt["name"], print_labels=0)

		frappe.set_user("Administrator")
		html = get_html_and_style(doc="Purchase Receipt", name=receipt["name"],
		                          print_format="Tex Goods Receipt Note")["html"]
		self.assertIn("GOODS RECEIVED", html)
		self.assertIn("Maroon", html, "the size run should be grouped by colour")

	def test_labels_come_out_of_a_receipt(self):
		from a3_tex.api.purchase import save_purchase, submit_purchase

		self.flow("Receipt then Invoice")
		receipt = save_purchase({"supplier": self.supplier, "rows": [self.a_run()]})
		result = submit_purchase("Purchase Receipt", receipt["name"], print_labels=1)

		self.assertIn("labels", result)
		self.assertEqual(result["labels"]["copies"], 16, "one sticker per garment")


class TestFindingAPurchase(PurchaseBase):
	"""The list behind /tex/purchases: searching it, and paging it."""

	def _some_orders(self, count: int = 6) -> list[str]:
		from a3_tex.api.purchase import save_purchase, submit_purchase

		made = []
		for index in range(count):
			order = save_purchase({
				"doctype": "Purchase Order", "supplier": self.supplier,
				"bill_no": f"MILL/PAGE/{index}",
				"rows": [self.a_run(colour="Maroon", rate=400 + index)],
			})
			submit_purchase("Purchase Order", order["name"])
			made.append(order["name"])
		return made

	def test_the_total_is_the_real_total_not_the_page(self):
		"""`len(rows)` would only ever describe what was fetched, and a pager
		built on it walks off the end of a list it thinks is short."""
		from a3_tex.api.purchase import list_purchases

		self._some_orders(6)
		page = list_purchases(stage="Purchase Order", page_size=2)
		self.assertEqual(len(page["rows"]), 2)
		self.assertGreaterEqual(page["total"], 6)
		self.assertGreaterEqual(page["pages"], 3)

	def test_paging_walks_through_without_repeating(self):
		from a3_tex.api.purchase import list_purchases

		self._some_orders(6)
		first = list_purchases(stage="Purchase Order", page=1, page_size=2)
		second = list_purchases(stage="Purchase Order", page=2, page_size=2)

		self.assertEqual(second["page"], 2)
		self.assertFalse(
			{row["name"] for row in first["rows"]}
			& {row["name"] for row in second["rows"]},
			"the same document came back on two pages")

	def test_a_document_can_be_found_by_its_own_number(self):
		from a3_tex.api.purchase import list_purchases

		names = self._some_orders(2)
		found = list_purchases(query=names[0])
		self.assertIn(names[0], [row["name"] for row in found["rows"]])

	def test_a_document_can_be_found_by_the_suppliers_bill_number(self):
		"""Which is the number a buyer usually has in their hand."""
		from a3_tex.api.purchase import save_purchase, submit_purchase

		self.flow("Receipt then Invoice")
		receipt = save_purchase({"supplier": self.supplier, "rows": [self.a_run()]})
		submit_purchase("Purchase Receipt", receipt["name"], print_labels=0)

		from a3_tex.api.purchase import list_purchases, make_invoice_from_receipt

		bill = make_invoice_from_receipt(receipt["name"], bill_no="SURAT/2026/9911")
		submit_purchase("Purchase Invoice", bill["name"], print_labels=0)

		found = list_purchases(query="SURAT/2026/9911")
		self.assertIn(bill["name"], [row["name"] for row in found["rows"]])

	def test_a_document_can_be_found_by_supplier_name(self):
		from a3_tex.api.purchase import list_purchases

		self._some_orders(1)
		found = list_purchases(query=self.supplier[:6])
		self.assertTrue(found["rows"])

	def test_a_search_that_matches_nothing_says_none(self):
		from a3_tex.api.purchase import list_purchases

		self._some_orders(2)
		found = list_purchases(query="NO-SUCH-DOCUMENT-ANYWHERE")
		self.assertEqual(found["rows"], [])
		self.assertEqual(found["total"], 0)

	def test_the_supplier_filter_narrows(self):
		from a3_tex.api.purchase import list_purchases
		from a3_tex.api.suppliers import save

		self._some_orders(2)
		other = save({"supplier_name": "Test Other Mill", "category": "Mill"})["name"]

		found = list_purchases(supplier=other)
		self.assertEqual(found["rows"], [], "another supplier's orders came back")


class TestTheListContract(PurchaseBase):
	"""Every list endpoint answers the same way, because one pager reads them all.

	`K.pager` in the browser takes `rows`, `total`, `page` and `pages` and draws
	itself from those four. An endpoint that answers differently does not fail
	loudly — it silently renders no pager at all.
	"""

	def _calls(self):
		from a3_tex.api.bills import list_bills
		from a3_tex.api.purchase import list_purchases
		from a3_tex.api.purchase_return import list_returns
		from a3_tex.api.stock import live_stock

		return {
			"bills.list_bills": lambda: list_bills(),
			"purchase.list_purchases": lambda: list_purchases(),
			"purchase_return.list_returns": lambda: list_returns(),
			"stock.live_stock": lambda: live_stock(),
		}

	def test_every_list_endpoint_answers_with_the_same_four_keys(self):
		for name, call in self._calls().items():
			with self.subTest(endpoint=name):
				out = call()
				for key in ("rows", "total", "page", "pages"):
					self.assertIn(key, out, f"{name} is missing {key!r}")
				self.assertIsInstance(out["rows"], list)
				self.assertGreaterEqual(out["pages"], 1,
				                        "a page count below one draws a broken pager")

	def test_an_empty_result_still_carries_a_page_count(self):
		"""The empty case is the one that gets returned early and forgotten."""
		from a3_tex.api.stock import live_stock

		out = live_stock(warehouse="Somebody Elses Shelf - X")
		self.assertEqual(out["rows"], [])
		self.assertEqual(out["pages"], 1)


class TestPastingTheMillsList(PurchaseBase):
	"""The upload popup: a pasted block becomes grid rows, or a numbered complaint.

	`parse_upload` only reshapes and resolves — the rows it returns post through
	exactly the same path a typed row does, so what matters is that it names the
	right item, honours the style's own colours and sizes, and refuses to guess.
	"""

	def setUp(self):
		super().setUp()
		fixtures.ensure_style()
		fixtures.ensure_fabric()
		frappe.db.commit()

	def parse(self, text: str):
		from a3_tex.api.purchase import parse_upload
		return parse_upload(text)

	def test_a_flat_item_by_code_becomes_a_plain_row(self):
		out = self.parse("%s\t\t\t40\t95\t\t160" % fixtures.FABRIC)
		self.assertEqual(out["errors"], [])
		self.assertEqual(len(out["rows"]), 1)
		row = out["rows"][0]
		self.assertFalse(row["is_style"])
		self.assertEqual(row["item_code"], fixtures.FABRIC)
		self.assertEqual(row["qty"], 40)
		self.assertEqual(row["rate"], 95)
		self.assertEqual(row["selling_rate"], 160)

	def test_a_style_row_carries_its_colour_and_axes(self):
		out = self.parse("%s\tMaroon\tM\t6\t420\t999\t749" % fixtures.STYLE)
		self.assertEqual(out["errors"], [])
		row = out["rows"][0]
		self.assertTrue(row["is_style"])
		self.assertEqual(row["template"], fixtures.STYLE)
		self.assertEqual(row["colour"], "Maroon")
		self.assertEqual(row["size"], "M")
		self.assertIn("Maroon", row["colours"])
		self.assertIn("M", row["sizes"])

	def test_a_colour_the_style_does_not_have_is_refused_by_line(self):
		out = self.parse("%s\tChartreuse\tM\t6\t420" % fixtures.STYLE)
		self.assertEqual(out["rows"], [])
		self.assertEqual(len(out["errors"]), 1)
		self.assertIn("Chartreuse", out["errors"][0])
		self.assertIn("1", out["errors"][0])       # the line number is named

	def test_a_header_line_is_skipped_not_failed(self):
		out = self.parse("item\tcolour\tsize\tqty\n%s\t\t\t5" % fixtures.FABRIC)
		self.assertEqual(out["errors"], [])
		self.assertEqual(len(out["rows"]), 1)

	def test_an_unknown_item_is_named_not_dropped(self):
		out = self.parse("Absolutely No Such Cloth\t\t\t5")
		self.assertEqual(out["rows"], [])
		self.assertEqual(len(out["errors"]), 1)
		self.assertIn("Absolutely No Such Cloth", out["errors"][0])

	def test_the_good_lines_survive_a_bad_one(self):
		"""A buyer fixes the line named, not the whole paste."""
		text = "%s\t\t\t40\t95\nNope Nope\t\t\t3\n%s\tNavy Blue\tL\t4\t420" % (
			fixtures.FABRIC, fixtures.STYLE)
		out = self.parse(text)
		self.assertEqual(len(out["rows"]), 2)
		self.assertEqual(len(out["errors"]), 1)
		self.assertIn("2", out["errors"][0])       # only the middle line

	def test_a_pasted_row_posts_through_the_normal_path(self):
		"""The whole point: what it returns saves like anything typed."""
		from a3_tex.api.purchase import save_purchase

		out = self.parse("%s\t\t\t12\t95\t\t160" % fixtures.FABRIC)
		saved = save_purchase({
			"doctype": "Purchase Receipt", "supplier": self.supplier,
			"rows": [{
				"item_code": out["rows"][0]["item_code"],
				"item_name": out["rows"][0]["item_name"],
				"qty": out["rows"][0]["qty"], "rate": out["rows"][0]["rate"],
				"uom": out["rows"][0]["uom"], "conversion_factor": 1,
				"mrp": 0, "selling_rate": out["rows"][0]["selling_rate"],
			}],
		})
		self.assertEqual(saved["lines"], 1)
		self.addCleanup(frappe.delete_doc, "Purchase Receipt", saved["name"],
		                force=True, ignore_permissions=True)
