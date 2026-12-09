# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The counter: what a bill is, and what it must not quietly become."""

import ast
import os

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from a3_tex.tests import fixtures


class PosBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		cls.cashier = cls.shop["cashier"]["user"]
		cls.manager = cls.shop["manager"]["user"]
		cls.shelf = cls.shop["warehouses"]["selling"]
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
		self.session = fixtures.open_till(self.cashier)
		frappe.set_user(self.cashier)
		self.addCleanup(frappe.set_user, "Administrator")

	def kurta(self, size: str = "M", colour: str = "Maroon", qty: float = 20,
	          price: float = 900) -> str:
		from erpnext.controllers.item_variant import get_variant

		code = get_variant(fixtures.STYLE, args={"Tex Size": size, "Tex Colour": colour})
		user = frappe.session.user
		frappe.set_user("Administrator")
		fixtures.receive_stock(code, qty, self.shelf, rate=400)
		fixtures.set_price(code, price)
		frappe.set_user(user)
		return code

	def payable(self, items: list[dict], **extra) -> float:
		"""What this basket actually comes to, GST and all.

		Hardcoding a tender means every test has to know the textile slab, and
		quietly stops testing the counter the moment a rate changes. A draft costs
		one round trip and always tells the truth.
		"""
		from a3_tex.api.pos import save_draft

		draft = save_draft({"items": items, **extra})
		doc = frappe.get_doc("Sales Invoice", draft["invoice"])
		total = flt(doc.rounded_total) or flt(doc.grand_total)
		doc.flags.ignore_permissions = True
		frappe.delete_doc("Sales Invoice", doc.name, force=True, ignore_permissions=True)
		return total

	def ring_up(self, items: list[dict], mode: str = "Cash", **extra) -> dict:
		"""Bill a basket, paying it exactly."""
		from a3_tex.api.pos import checkout

		total = self.payable(items, **extra)
		return checkout({"items": items, "tenders": [{"mode": mode, "amount": total}], **extra})

	def cloth(self, metres: float = 100, price: float = 260) -> str:
		user = frappe.session.user
		frappe.set_user("Administrator")
		fixtures.receive_stock(fixtures.FABRIC, metres, self.shelf, rate=140)
		fixtures.set_price(fixtures.FABRIC, price)
		frappe.set_user(user)
		return fixtures.FABRIC


class TestWhatABillIs(PosBase):
	def test_a_bill_is_a_sales_invoice_that_posts_when_the_customer_pays(self):
		"""A POS Invoice posts neither GL nor stock until day-close, which would
		leave a four o'clock return looking up a bill with no ledger behind it."""
		from a3_tex.api.pos import checkout

		item = self.kurta()
		result = self.ring_up([{"item_code": item, "qty": 1, "rate": 900}])

		doc = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertEqual(doc.doctype, "Sales Invoice")
		self.assertEqual(doc.is_pos, 1)
		self.assertEqual(doc.update_stock, 1)
		self.assertEqual(doc.docstatus, 1)

		self.assertTrue(frappe.db.exists("GL Entry", {"voucher_no": doc.name, "is_cancelled": 0}),
		                "no GL entry — the money was never booked")
		self.assertTrue(frappe.db.exists("Stock Ledger Entry",
		                                 {"voucher_no": doc.name, "is_cancelled": 0}),
		                "no stock ledger entry — the shelf still thinks it has the shirt")

	def test_every_bill_carries_the_till_it_was_rung_on(self):
		from a3_tex.api.pos import checkout

		item = self.kurta()
		result = self.ring_up([{"item_code": item, "qty": 1, "rate": 900}])
		doc = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertEqual(doc.tex_pos_opening_entry, self.session)
		self.assertEqual(doc.tex_counter, fixtures.COUNTER)
		self.assertTrue(doc.tex_cashier)

	def test_the_shelf_goes_down_by_what_was_sold(self):
		from a3_tex.api.pos import checkout

		item = self.kurta(qty=10)
		before = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": self.shelf},
		                                 "actual_qty"))
		self.ring_up([{"item_code": item, "qty": 3, "rate": 900}])
		after = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": self.shelf},
		                                "actual_qty"))
		self.assertEqual(before - after, 3)


class TestThePriceOnTheScreen(PosBase):
	def test_the_rate_the_counter_typed_is_the_rate_billed(self):
		"""`set_missing_values` re-prices from the price list, which would bill a
		different figure from the one the customer just agreed to."""
		from a3_tex.api.pos import checkout

		item = self.kurta(price=900)
		result = self.ring_up([{"item_code": item, "qty": 1, "rate": 750}])   # haggled down
		doc = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertEqual(flt(doc.items[0].rate), 750.0,
		                 "the typed rate was overwritten by the price list")

	def test_a_discount_beyond_the_cap_needs_a_manager(self):
		from a3_tex.api.pos import checkout

		item = self.kurta()
		with self.assertRaises(frappe.ValidationError) as caught:
			checkout({
				"items": [{"item_code": item, "qty": 1, "rate": 900}],
				"discount_percent": 40,
				"tenders": [{"mode": "Cash", "amount": 600}],
			})
		self.assertIn("manager", str(caught.exception).lower())

	def test_a_manager_may_give_it(self):
		from a3_tex.api.pos import checkout

		item = self.kurta()
		# A manager bills on their own till — `_require_session` looks for the
		# session belonging to whoever is signed in, never somebody else's.
		fixtures.open_till(self.manager, counter=fixtures.COUNTER_2)
		frappe.set_user(self.manager)
		result = self.ring_up([{"item_code": item, "qty": 1, "rate": 900}],
		                      discount_percent=40)
		doc = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertEqual(flt(doc.additional_discount_percentage), 40.0)


class TestMoneyOffTheBill(PosBase):
	"""A discount is inclusive of GST and never a line on the bill.

	"Two hundred off" has to mean the bill falls by two hundred. Taken off the
	net total instead, ERPNext would put 5% back on top and the customer would
	save 210 — right in the ledger, unexplainable across a counter.
	"""

	def full(self, items: list[dict]) -> float:
		return self.payable(items)

	def cap(self) -> float:
		from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
			max_discount_percent,
		)

		return max_discount_percent()

	def test_rupees_off_come_off_the_bill_the_customer_is_told(self):
		from a3_tex.api.pos import totals

		item = self.kurta(price=900)
		lines = [{"item_code": item, "qty": 2, "rate": 500}]

		before = self.full(lines)
		off = round(before * self.cap() / 200)      # half of what a cashier may give
		after = totals({"items": lines, "discount_amount": off})

		self.assertAlmostEqual(flt(after["discount"]), float(off), places=2)
		self.assertAlmostEqual(before - flt(after["after_gst"]), float(off), delta=1.0,
		                       msg="the customer did not save what they were told")

	def test_a_percentage_comes_off_the_bill_with_its_gst_in_it(self):
		"""And the cap itself is a figure a cashier may give, not one over."""
		from a3_tex.api.pos import totals

		item = self.kurta(price=900)
		lines = [{"item_code": item, "qty": 2, "rate": 500}]

		before = self.full(lines)
		after = totals({"items": lines, "discount_percent": self.cap()})

		self.assertAlmostEqual(flt(after["discount"]), before * self.cap() / 100, delta=1.0)
		self.assertAlmostEqual(flt(after["after_gst"]),
		                       before * (100 - self.cap()) / 100, delta=1.0)

	def test_an_amount_beyond_the_cap_needs_a_manager_too(self):
		"""The percentage was capped and the amount was not, so the cap was one
		rename away from being no cap at all."""
		from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
			max_discount_percent,
		)
		from a3_tex.api.pos import checkout

		item = self.kurta()
		lines = [{"item_code": item, "qty": 1, "rate": 900}]
		over = self.full(lines) * (max_discount_percent() + 25) / 100

		with self.assertRaises(frappe.ValidationError) as caught:
			checkout({"items": lines, "discount_amount": over,
			          "tenders": [{"mode": "Cash", "amount": 100}]})
		self.assertIn("manager", str(caught.exception).lower())

	def test_the_discount_is_never_a_line_on_the_bill(self):
		"""It belongs in the totals. A negative line would be stock going back
		on the shelf, and a shop cannot restock a discount."""
		item = self.kurta(price=900)
		result = self.ring_up([{"item_code": item, "qty": 2, "rate": 500}],
		                      discount_amount=100)
		doc = frappe.get_doc("Sales Invoice", result["invoice"])

		self.assertEqual(len(doc.items), 1)
		self.assertTrue(all(flt(row.qty) > 0 for row in doc.items))
		self.assertAlmostEqual(flt(doc.discount_amount), 100.0, places=2)
		self.assertEqual(doc.apply_discount_on, "Grand Total")


class TestWhatTheCartComesTo(PosBase):
	"""`totals` is the only way the counter screen can show GST before paying."""

	def test_the_figures_agree_with_the_bill_that_would_be_posted(self):
		from a3_tex.api.pos import totals

		item = self.kurta(price=900)
		lines = [{"item_code": item, "qty": 2, "rate": 500}]

		said = totals({"items": lines})
		result = self.ring_up(lines)
		doc = frappe.get_doc("Sales Invoice", result["invoice"])

		self.assertAlmostEqual(flt(said["before_gst"]), flt(doc.total), places=2)
		self.assertAlmostEqual(flt(said["gst"]), flt(doc.total_taxes_and_charges), places=2)
		self.assertAlmostEqual(flt(said["after_gst"]),
		                       flt(doc.rounded_total) or flt(doc.grand_total), places=2)
		self.assertAlmostEqual(flt(said["pieces"]), 2.0, places=2)

	def test_asking_what_it_comes_to_writes_nothing_down(self):
		"""It runs on every keystroke. A bill number burnt per keystroke would
		leave the day-close staring at a hundred abandoned drafts."""
		from a3_tex.api.pos import totals

		item = self.kurta(price=900)
		before = frappe.db.count("Sales Invoice")

		for qty in (1, 2, 3):
			totals({"items": [{"item_code": item, "qty": qty, "rate": 500}]})

		self.assertEqual(frappe.db.count("Sales Invoice"), before)

	def test_an_empty_cart_comes_to_nothing(self):
		from a3_tex.api.pos import totals

		said = totals({"items": []})
		self.assertEqual(flt(said["after_gst"]), 0.0)
		self.assertEqual(flt(said["gst"]), 0.0)

	def test_a_parked_draft_is_left_alone(self):
		"""The payment drawer parks a draft; editing the cart behind it must not
		reprice, rename or empty that bill."""
		from a3_tex.api.pos import save_draft, totals

		item = self.kurta(price=900)
		lines = [{"item_code": item, "qty": 2, "rate": 500}]
		draft = save_draft({"items": lines})["invoice"]
		was = frappe.get_doc("Sales Invoice", draft).as_dict()

		totals({"items": lines + lines, "invoice": draft, "discount_amount": 50})

		now = frappe.get_doc("Sales Invoice", draft)
		self.assertEqual(len(now.items), len(was["items"]))
		self.assertAlmostEqual(flt(now.grand_total), flt(was["grand_total"]), places=2)


class TestSellingCloth(PosBase):
	def test_three_and_a_half_metres_bills_as_three_and_a_half(self):
		"""The whole reason Meter is not a whole-number UOM."""
		from a3_tex.api.pos import checkout

		item = self.cloth(price=260)
		result = self.ring_up([{"item_code": item, "qty": 3.5, "rate": 260}])
		doc = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertEqual(flt(doc.items[0].qty), 3.5)
		self.assertEqual(flt(doc.items[0].amount), 910.0)

	def test_cloth_leaves_the_shelf_in_metres(self):
		from a3_tex.api.pos import checkout

		item = self.cloth(metres=50)
		before = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": self.shelf},
		                                 "actual_qty"))
		self.ring_up([{"item_code": item, "qty": 2.5, "rate": 260}])
		after = flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": self.shelf},
		                                "actual_qty"))
		self.assertEqual(before - after, 2.5)


class TestTakingTheMoney(PosBase):
	def test_a_split_payment_adds_up(self):
		from a3_tex.api.pos import checkout

		item = self.kurta()
		lines = [{"item_code": item, "qty": 2, "rate": 900}]
		total = self.payable(lines)
		result = checkout({
			"items": lines,
			"tenders": [{"mode": "UPI", "amount": 800},
			            {"mode": "Cash", "amount": total - 800}],
		})
		doc = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertEqual(len(doc.payments), 2)
		self.assertAlmostEqual(sum(flt(p.amount) for p in doc.payments), total, places=2)

	def test_cash_over_the_bill_becomes_change(self):
		from a3_tex.api.pos import checkout

		item = self.kurta()
		lines = [{"item_code": item, "qty": 1, "rate": 900}]
		total = self.payable(lines)
		result = checkout({"items": lines,
		                   "tenders": [{"mode": "Cash", "amount": total + 100}]})
		self.assertEqual(flt(result["change"]), 100.0)

	def test_a_card_cannot_be_over_tendered(self):
		"""There is no change from a card; the excess would be a refund nobody
		agreed to."""
		from a3_tex.api.pos import checkout

		item = self.kurta()
		lines = [{"item_code": item, "qty": 1, "rate": 900}]
		total = self.payable(lines)
		with self.assertRaises(frappe.ValidationError) as caught:
			checkout({"items": lines,
			          "tenders": [{"mode": "Credit Card", "amount": total + 300}]})
		self.assertIn("card", str(caught.exception).lower())

	def test_a_short_payment_says_by_how_much(self):
		from a3_tex.api.pos import checkout

		item = self.kurta()
		lines = [{"item_code": item, "qty": 1, "rate": 900}]
		total = self.payable(lines)
		with self.assertRaises(frappe.ValidationError) as caught:
			checkout({"items": lines, "tenders": [{"mode": "Cash", "amount": total - 500}]})
		self.assertIn("500", str(caught.exception),
		              "the refusal should say how short the bill is")

	def test_a_bill_with_no_tender_is_refused(self):
		from a3_tex.api.pos import checkout

		item = self.kurta()
		with self.assertRaises(frappe.ValidationError):
			checkout({"items": [{"item_code": item, "qty": 1, "rate": 900}], "tenders": []})


class TestGstOnTheBill(PosBase):
	def test_a_mixed_basket_charges_each_line_its_own_rate(self):
		"""A Rs 900 kurta is 5% and a Rs 1,500 one is 12%, on the same bill."""
		from a3_tex.api.pos import checkout

		cheap = self.kurta(size="S", colour="Maroon", price=900)
		dear = self.kurta(size="L", colour="Navy Blue", price=1500)

		result = self.ring_up([{"item_code": cheap, "qty": 1, "rate": 900},
		                       {"item_code": dear, "qty": 1, "rate": 1500}])
		doc = frappe.get_doc("Sales Invoice", result["invoice"])

		templates = {row.item_code: row.item_tax_template for row in doc.items}
		self.assertIn("5%", templates[cheap] or "", f"{cheap} was not slabbed at 5%")
		self.assertIn("12%", templates[dear] or "", f"{dear} was not slabbed at 12%")

		# 900 * 1.05 + 1500 * 1.12 = 945 + 1680
		self.assertAlmostEqual(flt(doc.grand_total), 2625.0, places=1)

	def test_the_bill_carries_a_gst_template(self):
		from a3_tex.api.pos import checkout

		item = self.kurta()
		result = self.ring_up([{"item_code": item, "qty": 1, "rate": 900}])
		doc = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertTrue(doc.taxes_and_charges, "no GST template on the bill")
		self.assertTrue(doc.taxes, "no tax rows on the bill")


class TestHolding(PosBase):
	def test_a_held_cart_comes_back_the_way_it_went_in(self):
		from a3_tex.api.pos import hold, recall

		item = self.kurta()
		cart = {"items": [{"item_code": item, "qty": 2, "rate": 900}],
		        "note": "gone to look at sarees"}

		held = hold(cart)
		self.assertEqual(held["lines"], 1)

		back = recall(held["held_bill"])
		self.assertEqual(back["items"][0]["item_code"], item)
		self.assertEqual(back["items"][0]["qty"], 2)
		self.assertEqual(back["held_bill"], held["held_bill"])

	def test_holding_does_not_burn_an_invoice_number(self):
		from a3_tex.api.pos import hold

		item = self.kurta()
		before = frappe.db.count("Sales Invoice")
		hold({"items": [{"item_code": item, "qty": 1, "rate": 900}]})
		self.assertEqual(frappe.db.count("Sales Invoice"), before)

	def test_a_recalled_cart_is_closed_off_when_it_is_billed(self):
		from a3_tex.api.pos import checkout, hold

		item = self.kurta()
		held = hold({"items": [{"item_code": item, "qty": 1, "rate": 900}]})
		self.ring_up([{"item_code": item, "qty": 1, "rate": 900}],
		             held_bill=held["held_bill"])
		self.assertEqual(
			frappe.db.get_value("Tex Held Bill", held["held_bill"], "status"), "Recalled")

	def test_an_empty_cart_cannot_be_held(self):
		from a3_tex.api.pos import hold

		with self.assertRaises(frappe.ValidationError):
			hold({"items": []})


class TestScanning(PosBase):
	def test_a_hang_tag_finds_its_garment(self):
		"""The barcode is looked up first — it is the common case at a cloth
		counter, and not what A3 Retail's scan reaches for."""
		from a3_tex.api.labels import ensure_barcode
		from a3_tex.api.pos import scan

		item = self.kurta()
		frappe.set_user("Administrator")
		barcode = ensure_barcode(item)["barcode"]
		frappe.set_user(self.cashier)

		found = scan(barcode)
		self.assertEqual(found["item_code"], item)
		self.assertEqual(found["kind"], "item")

	def test_scanning_a_style_opens_its_size_grid(self):
		"""A style is not sellable; its sizes are."""
		from a3_tex.api.pos import scan

		self.kurta()
		found = scan(fixtures.STYLE)
		self.assertEqual(found["kind"], "style")
		self.assertIn("S|Maroon", found["grid"]["cells"])

	def test_nothing_scanned_finds_nothing(self):
		from a3_tex.api.pos import scan

		self.assertIsNone(scan("NO-SUCH-TAG"))
		self.assertIsNone(scan(""))


class TestTheCounterNeverPostsDirectly(FrappeTestCase):
	"""Rule 3, read off the source.

	`api/*` orchestrates; the doctype posts. A hand-written GL row or stock
	ledger entry is a second accounting system, and it is exactly the kind of
	thing that gets added in a hurry to fix one report.
	"""

	FORBIDDEN_DOCTYPES = {"GL Entry", "Stock Ledger Entry", "Bin", "Serial and Batch Bundle"}
	FORBIDDEN_SQL = ("tabGL Entry", "tabStock Ledger Entry", "tabBin")

	def _sources(self) -> list[str]:
		root = frappe.get_app_path("a3_tex")
		paths = []
		for folder in ("api", "a3_tex_retail", "a3_tex_counter", "a3_tex_purchase",
		               "a3_tex_inventory", "a3_tex_catalogue", "a3_tex_operations"):
			base = os.path.join(root, folder)
			for where, _dirs, names in os.walk(base):
				if "__pycache__" in where:
					continue
				paths.extend(os.path.join(where, n) for n in names if n.endswith(".py"))
		return paths

	def test_nothing_creates_a_ledger_document_by_hand(self):
		offenders = []
		for path in self._sources():
			tree = ast.parse(open(path).read(), filename=path)
			for node in ast.walk(tree):
				if not isinstance(node, ast.Call):
					continue
				target = node.func
				name = target.attr if isinstance(target, ast.Attribute) else None
				if name != "new_doc" or not node.args:
					continue
				first = node.args[0]
				if isinstance(first, ast.Constant) and first.value in self.FORBIDDEN_DOCTYPES:
					offenders.append(f"{os.path.basename(path)}:{node.lineno} -> {first.value}")

		self.assertEqual(offenders, [], "a ledger document is being built by hand: "
		                               + ", ".join(offenders))

	def test_nothing_writes_a_ledger_table_in_sql(self):
		offenders = []
		for path in self._sources():
			source = open(path).read()
			lowered = source.lower()
			for table in self.FORBIDDEN_SQL:
				needle = f"into `{table.lower()}`"
				if needle in lowered:
					offenders.append(f"{os.path.basename(path)} -> {table}")
		self.assertEqual(offenders, [], "raw insert into a ledger table: " + ", ".join(offenders))


class TestDiscardDraft(PosBase):
	"""A parked bill that comes to nothing must not strand the day-close.

	Opening the payment drawer saves a draft so the bill keeps its number. If the
	cashier backs out and empties the cart, that draft is left behind — and a
	draft against an open till refuses the close. The counter screen discards it
	the moment the cart empties; these tests hold that path open.
	"""

	def test_draft_left_behind_blocks_the_close(self):
		from a3_tex.api import counter, pos

		code = self.kurta()
		draft = pos.save_draft({"items": [{"item_code": code, "qty": 1, "rate": 900}]})

		with self.assertRaises(frappe.ValidationError) as caught:
			counter.close_session({"counted_cash": 0})
		self.assertIn(draft["invoice"], str(caught.exception))

	def test_discarding_it_clears_the_way(self):
		from a3_tex.api import pos

		code = self.kurta()
		draft = pos.save_draft({"items": [{"item_code": code, "qty": 1, "rate": 900}]})

		self.assertTrue(pos.discard_draft(draft["invoice"])["discarded"])
		self.assertFalse(frappe.db.exists("Sales Invoice", draft["invoice"]))

	def test_a_finished_bill_is_never_thrown_away(self):
		from a3_tex.api import pos

		code = self.kurta()
		lines = [{"item_code": code, "qty": 1, "rate": 900}]

		# Price it the way the counter does, then pay exactly that.
		quote = pos.save_draft({"items": lines})
		total = flt(frappe.db.get_value("Sales Invoice", quote["invoice"], "grand_total"))
		pos.discard_draft(quote["invoice"])

		sale = pos.checkout({
			"items": lines,
			"tenders": [{"mode": "Cash", "amount": total, "tendered": total}],
		})
		with self.assertRaises(frappe.ValidationError):
			pos.discard_draft(sale["invoice"])
		self.assertEqual(frappe.db.get_value("Sales Invoice", sale["invoice"], "docstatus"), 1)

	def test_another_counters_draft_is_refused(self):
		"""Rule 7: a counter is never named by the browser — not even to delete."""
		from a3_tex.api import pos

		code = self.kurta()
		draft = pos.save_draft({"items": [{"item_code": code, "qty": 1, "rate": 900}]})

		frappe.set_user("Administrator")
		frappe.db.set_value("Sales Invoice", draft["invoice"],
		                    "tex_pos_opening_entry", "SOMEONE-ELSES-TILL")
		frappe.set_user(self.cashier)

		with self.assertRaises(frappe.PermissionError):
			pos.discard_draft(draft["invoice"])
		self.assertTrue(frappe.db.exists("Sales Invoice", draft["invoice"]))

	def test_an_already_gone_draft_is_not_an_error(self):
		"""The browser may fire this twice; the second must be quiet."""
		from a3_tex.api import pos

		self.assertFalse(pos.discard_draft("SINV-NO-SUCH-BILL")["discarded"])


class TestClearingARecalledHold(PosBase):
	"""A recalled cart that is then emptied must leave the Recall list too.

	Recall deliberately leaves the hold standing — if the browser dies mid-recall
	the customer's cart is still parked. But once the cashier empties the cart on
	purpose, that hold is a customer who has gone home, and it must not sit in
	Recall waiting for somebody to put it back on a screen.
	"""

	def held_names(self) -> list[str]:
		from a3_tex.api.pos import held_bills

		return [row["name"] for row in held_bills()]

	def test_recall_alone_leaves_the_hold_standing(self):
		from a3_tex.api.pos import hold, recall

		item = self.kurta()
		held = hold({"items": [{"item_code": item, "qty": 1, "rate": 900}]})
		recall(held["held_bill"])

		self.assertIn(held["held_bill"], self.held_names())

	def test_clearing_it_takes_it_out_of_recall(self):
		from a3_tex.api.pos import discard_hold, hold, recall

		item = self.kurta()
		held = hold({"items": [{"item_code": item, "qty": 1, "rate": 900}]})
		recall(held["held_bill"])

		discard_hold(held["held_bill"])

		self.assertNotIn(held["held_bill"], self.held_names())
		self.assertEqual(
			frappe.db.get_value("Tex Held Bill", held["held_bill"], "status"), "Discarded")

	def test_another_shops_hold_is_refused(self):
		"""Rule 5 — and it was only guarded by `_me()` before this."""
		from a3_tex.api.pos import discard_hold, hold

		item = self.kurta()
		held = hold({"items": [{"item_code": item, "qty": 1, "rate": 900}]})

		frappe.set_user("Administrator")
		frappe.db.set_value("Tex Held Bill", held["held_bill"], "branch", "Some Other Shop",
		                    update_modified=False)
		frappe.set_user(self.cashier)

		with self.assertRaises(frappe.PermissionError):
			discard_hold(held["held_bill"])
		self.assertEqual(
			frappe.db.get_value("Tex Held Bill", held["held_bill"], "status"), "Held")

	def test_a_hold_already_gone_is_not_an_error(self):
		"""The browser may fire this twice; the second must be quiet."""
		from a3_tex.api.pos import discard_hold

		self.assertEqual(discard_hold("TEX-HOLD-NO-SUCH")["status"], "Discarded")


class TestTheDrawerOpensOnThePayable(PosBase):
	"""The figure the payment drawer shows must be the figure the till accepts.

	A bill of 1341.99 is collected as 1342.00, and `_split_payments` balances
	against the rounded total. The drawer used to open on `grand_total`, so on
	any bill that rounds, a cashier could fill it to the paisa, be told it added
	up, and still be refused for a penny. `save_draft` now hands back both.
	"""

	def draft_of(self, rate: float) -> dict:
		from a3_tex.api.pos import save_draft

		item = self.kurta(price=rate)
		return save_draft({"items": [{"item_code": item, "qty": 1, "rate": rate}]})

	def test_save_draft_reports_what_is_collectable(self):
		draft = self.draft_of(1198.21)
		payable = flt(frappe.db.get_value("Sales Invoice", draft["invoice"], "rounded_total"))

		self.assertIn("rounded_total", draft)
		self.assertAlmostEqual(draft["rounded_total"], payable, places=2)

	def test_paying_exactly_what_the_drawer_showed_is_accepted(self):
		"""The regression itself: tender the drawer's own figure, nothing else."""
		from a3_tex.api.pos import checkout, discard_draft

		rate = 1198.21
		draft = self.draft_of(rate)
		shown = draft["rounded_total"]
		self.assertNotAlmostEqual(shown, draft["grand_total"], places=2,
		                          msg="pick a rate that actually rounds, or this proves nothing")
		discard_draft(draft["invoice"])

		item = frappe.get_all("Sales Invoice Item", filters={"parent": draft["invoice"]},
		                      pluck="item_code")
		item = item[0] if item else self.kurta(price=rate)

		sale = checkout({
			"items": [{"item_code": item, "qty": 1, "rate": rate}],
			"tenders": [{"mode": "Cash", "amount": shown}],
		})
		self.assertAlmostEqual(sale["outstanding"], 0.0, places=2)
		self.assertAlmostEqual(sale["change"], 0.0, places=2)

	def test_a_split_settles_the_rounded_bill(self):
		"""Rs 1,000 from the purse, the rest by UPI — one bill, two rows."""
		from a3_tex.api.pos import checkout, discard_draft

		rate = 1198.21
		draft = self.draft_of(rate)
		shown = draft["rounded_total"]
		item = frappe.get_all("Sales Invoice Item", filters={"parent": draft["invoice"]},
		                      pluck="item_code")[0]
		discard_draft(draft["invoice"])

		sale = checkout({
			"items": [{"item_code": item, "qty": 1, "rate": rate}],
			"tenders": [{"mode": "Cash", "amount": 1000},
			            {"mode": "UPI", "amount": flt(shown - 1000, 2)}],
		})

		rows = frappe.get_all("Sales Invoice Payment", filters={"parent": sale["invoice"]},
		                      fields=["mode_of_payment", "amount"], order_by="idx")
		self.assertEqual(len(rows), 2)
		self.assertAlmostEqual(sum(flt(r.amount) for r in rows), shown, places=2)
		self.assertAlmostEqual(sale["outstanding"], 0.0, places=2)
