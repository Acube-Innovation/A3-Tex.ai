# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Sending goods back to a supplier: the four shapes, and the record of why."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from a3_tex.tests import fixtures


class PurchaseReturnBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		cls.buyer = cls.shop["manager"]["user"]
		cls.shelf = cls.shop["warehouses"]["selling"]
		cls.supplier = fixtures.ensure_supplier()

		from a3_tex.setup import tax

		tax.run(company=cls.shop["company"])
		frappe.db.commit()

	def setUp(self):
		super().setUp()
		frappe.set_user(self.buyer)
		self.addCleanup(frappe.set_user, "Administrator")

	def flow(self, value: str):
		frappe.db.set_single_value("A3 Tex Settings", "purchase_flow", value)
		self.addCleanup(frappe.db.set_single_value, "A3 Tex Settings", "purchase_flow",
		                "Order, Receipt then Invoice")

	def a_run(self, colour: str = "Maroon", rate: float = 420) -> dict:
		return {"template": fixtures.STYLE, "colour": colour, "rate": rate,
		        "mrp": 999, "selling_rate": 999, "run": {"S": 2, "M": 4}}

	def bought(self, shape: str) -> str:
		"""Buy something, in the shape a return will have to deal with."""
		from a3_tex.api.purchase import (
			make_invoice_from_receipt, save_purchase, submit_purchase,
		)

		if shape == "invoice_with_stock":
			self.flow("Invoice with Stock")
			bill = save_purchase({"supplier": self.supplier, "bill_no": "M/1",
			                      "rows": [self.a_run()]})
			submit_purchase("Purchase Invoice", bill["name"], print_labels=0)
			return bill["name"]

		self.flow("Receipt then Invoice")
		receipt = save_purchase({"supplier": self.supplier, "rows": [self.a_run()]})
		submit_purchase("Purchase Receipt", receipt["name"], print_labels=0)

		if shape == "receipt_only":
			return receipt["name"]

		bill = make_invoice_from_receipt(receipt["name"], bill_no="M/2")
		submit_purchase("Purchase Invoice", bill["name"], print_labels=0)
		return receipt["name"]

	def rows_of(self, doctype: str, name: str) -> list[dict]:
		from a3_tex.api.purchase_return import returnable_lines

		return returnable_lines(doctype, name)["lines"]


class TestFindingWhatToSendBack(PurchaseReturnBase):
	def test_a_received_delivery_can_be_found(self):
		"""`searchable_purchases` selected `bill_no` off a Purchase Receipt, which
		has no such column — so the screen died with a SQL error the moment the
		shop had received anything at all."""
		from a3_tex.api.purchase_return import searchable_purchases

		receipt = self.bought("receipt_only")
		found = [row["name"] for row in searchable_purchases()]
		self.assertIn(receipt, found)

	def test_a_receipt_carries_the_number_off_the_docket(self):
		from a3_tex.api.purchase import save_purchase, submit_purchase
		from a3_tex.api.purchase_return import returnable_lines

		self.flow("Receipt then Invoice")
		receipt = save_purchase({"supplier": self.supplier, "bill_no": "M/DOCKET/9",
		                         "rows": [self.a_run()]})
		submit_purchase("Purchase Receipt", receipt["name"], print_labels=0)

		self.assertEqual(
			returnable_lines("Purchase Receipt", receipt["name"])["bill_no"],
			"M/DOCKET/9")


class TestUndoingAReturn(PurchaseReturnBase):
	def test_a_return_that_raised_its_paperwork_can_still_be_cancelled(self):
		"""`cancel_return` cancelled the debit note before clearing the link to
		it. ERPNext refuses to cancel a document something still points at, so
		the cancel threw — and `on_cancel` then refused the return too, because
		the note it names was still there. Nothing could undo it."""
		from a3_tex.api.purchase_return import (
			cancel_return, returnable_lines, save_return, submit_return,
		)

		bill = self.bought("invoice_with_stock")
		line = self.rows_of("Purchase Invoice", bill)[0]
		doc = save_return({
			"against_doctype": "Purchase Invoice", "against": bill,
			"reason": "Quality Rejection", "remarks": "Seams open.",
			"lines": [{"row": line["row"], "qty": 1}],
		})
		submit_return(doc["name"])

		raised = frappe.db.get_value("Tex Purchase Return", doc["name"], "debit_note")
		self.assertTrue(raised, "the return raised no debit note to begin with")

		cancel_return(doc["name"], reason="Mill asked us to keep them")

		self.assertEqual(frappe.db.get_value("Tex Purchase Return", doc["name"],
		                                     "docstatus"), 2)
		self.assertEqual(frappe.db.get_value("Purchase Invoice", raised, "docstatus"), 2)


class TestWhatWillHappen(PurchaseReturnBase):
	def test_a_bill_that_brought_its_own_stock_makes_one_debit_note(self):
		from a3_tex.api.purchase_return import returnable_lines

		bill = self.bought("invoice_with_stock")
		shape = returnable_lines("Purchase Invoice", bill)["shapes"]
		self.assertEqual(shape["shape"], "invoice")
		self.assertIn("one debit note", shape["explains"])

	def test_goods_with_no_bill_yet_only_go_back(self):
		from a3_tex.api.purchase_return import returnable_lines

		receipt = self.bought("receipt_only")
		shape = returnable_lines("Purchase Receipt", receipt)["shapes"]
		self.assertEqual(shape["shape"], "receipt")
		self.assertIn("no bill yet", shape["explains"])

	def test_goods_already_billed_need_both_documents(self):
		from a3_tex.api.purchase_return import returnable_lines

		receipt = self.bought("receipt_then_invoice")
		shape = returnable_lines("Purchase Receipt", receipt)["shapes"]
		self.assertEqual(shape["shape"], "receipt_and_invoice")

	def test_the_ceiling_is_shown_per_line(self):
		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)
		self.assertEqual(len(lines), 2)
		for line in lines:
			self.assertEqual(line["already_returned"], 0)
			self.assertEqual(line["returnable"], line["original_qty"])


class TestSendingItBack(PurchaseReturnBase):
	def _send(self, doctype: str, name: str, reason: str = "Quality Rejection",
	          qty: float = 1, remarks: str = "seams coming apart") -> dict:
		from a3_tex.api.purchase_return import save_return, submit_return

		lines = self.rows_of(doctype, name)
		draft = save_return({
			"against_doctype": doctype, "against": name,
			"reason": reason, "remarks": remarks,
			"lines": [{"row": lines[0]["row"], "qty": qty}],
		})
		return submit_return(draft["name"])

	def test_a_billed_delivery_goes_back_as_one_debit_note(self):
		bill = self.bought("invoice_with_stock")
		result = self._send("Purchase Invoice", bill)

		self.assertEqual(result["shape"], "invoice")
		self.assertTrue(result["debit_note"])
		self.assertIsNone(result["return_receipt"])

		note = frappe.get_doc("Purchase Invoice", result["debit_note"])
		self.assertEqual(note.is_return, 1)
		self.assertEqual(note.return_against, bill)
		self.assertEqual(note.update_stock, 1)

	def test_the_goods_leave_the_shelf(self):
		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)
		item = lines[0]["item_code"]
		before = flt(frappe.db.get_value(
			"Bin", {"item_code": item, "warehouse": self.shelf}, "actual_qty"))

		self._send("Purchase Invoice", bill, qty=1)
		after = flt(frappe.db.get_value(
			"Bin", {"item_code": item, "warehouse": self.shelf}, "actual_qty"))
		self.assertEqual(before - after, 1)

	def test_unbilled_goods_go_back_with_no_debit_note(self):
		receipt = self.bought("receipt_only")
		result = self._send("Purchase Receipt", receipt)

		self.assertEqual(result["shape"], "receipt")
		self.assertTrue(result["return_receipt"])
		self.assertIsNone(result["debit_note"], "there was no bill to debit")

	def test_billed_goods_produce_both_documents(self):
		receipt = self.bought("receipt_then_invoice")
		result = self._send("Purchase Receipt", receipt)

		self.assertEqual(result["shape"], "receipt_and_invoice")
		self.assertTrue(result["return_receipt"], "the goods never left")
		self.assertTrue(result["debit_note"], "the money was never claimed back")

	def test_the_record_names_what_it_raised(self):
		bill = self.bought("invoice_with_stock")
		result = self._send("Purchase Invoice", bill)

		record = frappe.get_doc("Tex Purchase Return", result["name"])
		self.assertEqual(record.debit_note, result["debit_note"])
		self.assertEqual(record.status, "Debit Note Raised")
		self.assertEqual(record.reason, "Quality Rejection")
		self.assertIn("seams", record.remarks)


class TestARateDifference(PurchaseReturnBase):
	def test_nothing_goes_back_only_the_price_is_corrected(self):
		"""The most misunderstood of the four: a debit note with no stock move."""
		from a3_tex.api.purchase_return import save_return, submit_return

		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)
		item = lines[0]["item_code"]
		before = flt(frappe.db.get_value(
			"Bin", {"item_code": item, "warehouse": self.shelf}, "actual_qty"))

		draft = save_return({
			"against_doctype": "Purchase Invoice", "against": bill,
			"reason": "Rate Difference",
			"remarks": "agreed 400, billed 420",
			"lines": [{"row": lines[0]["row"], "qty": lines[0]["original_qty"], "rate": 20}],
		})
		result = submit_return(draft["name"])

		self.assertEqual(result["shape"], "rate_difference")
		self.assertTrue(result["debit_note"])

		note = frappe.get_doc("Purchase Invoice", result["debit_note"])
		self.assertEqual(note.update_stock, 0, "a rate difference moved stock")

		after = flt(frappe.db.get_value(
			"Bin", {"item_code": item, "warehouse": self.shelf}, "actual_qty"))
		self.assertEqual(before, after, "the shelf changed on a rate correction")

	def test_it_is_debited_at_the_difference_not_the_full_rate(self):
		from a3_tex.api.purchase_return import save_return

		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)

		draft = save_return({
			"against_doctype": "Purchase Invoice", "against": bill,
			"reason": "Rate Difference", "remarks": "overcharged by 20",
			"lines": [{"row": lines[0]["row"], "qty": lines[0]["original_qty"], "rate": 20}],
		})
		record = frappe.get_doc("Tex Purchase Return", draft["name"])
		self.assertEqual(flt(record.items[0].rate), 20.0)


class TestRefusals(PurchaseReturnBase):
	def test_more_than_was_bought_is_refused_with_the_numbers(self):
		from a3_tex.api.purchase_return import save_return

		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)

		with self.assertRaises(frappe.ValidationError) as caught:
			save_return({
				"against_doctype": "Purchase Invoice", "against": bill,
				"reason": "Short Supply", "remarks": "x",
				"lines": [{"row": lines[0]["row"], "qty": lines[0]["original_qty"] + 5}],
			})
		self.assertIn("Only", str(caught.exception))

	def test_a_quality_rejection_needs_a_note(self):
		from a3_tex.api.purchase_return import save_return

		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)

		with self.assertRaises(frappe.ValidationError) as caught:
			save_return({
				"against_doctype": "Purchase Invoice", "against": bill,
				"reason": "Quality Rejection",
				"lines": [{"row": lines[0]["row"], "qty": 1}],
			})
		self.assertIn("note", str(caught.exception).lower())

	def test_sending_the_same_thing_twice_is_stopped_by_erpnext(self):
		from a3_tex.api.purchase_return import save_return, submit_return

		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)
		qty = lines[0]["original_qty"]

		first = save_return({
			"against_doctype": "Purchase Invoice", "against": bill,
			"reason": "Short Supply", "lines": [{"row": lines[0]["row"], "qty": qty}]})
		submit_return(first["name"])

		# The ceiling has moved; the record refuses before ERPNext has to.
		with self.assertRaises(frappe.ValidationError):
			save_return({
				"against_doctype": "Purchase Invoice", "against": bill,
				"reason": "Short Supply", "lines": [{"row": lines[0]["row"], "qty": qty}]})

	def test_a_return_cannot_be_sent_twice(self):
		from a3_tex.api.purchase_return import save_return, submit_return

		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)
		draft = save_return({
			"against_doctype": "Purchase Invoice", "against": bill,
			"reason": "Short Supply", "lines": [{"row": lines[0]["row"], "qty": 1}]})
		submit_return(draft["name"])

		with self.assertRaises(frappe.ValidationError) as caught:
			submit_return(draft["name"])
		self.assertIn("already", str(caught.exception).lower())

	def test_a_return_from_another_shop_is_refused(self):
		from a3_tex.api.purchase_return import _open_return, save_return

		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)
		draft = save_return({
			"against_doctype": "Purchase Invoice", "against": bill,
			"reason": "Short Supply", "lines": [{"row": lines[0]["row"], "qty": 1}]})

		frappe.db.set_value("Tex Purchase Return", draft["name"], "branch", "Somewhere Else",
		                    update_modified=False)
		with self.assertRaises(frappe.PermissionError):
			_open_return(draft["name"])


class TestThePaperwork(PurchaseReturnBase):
	def test_the_return_note_and_debit_note_render(self):
		from frappe.www.printview import get_html_and_style

		from a3_tex.api.purchase_return import save_return, submit_return

		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)
		draft = save_return({
			"against_doctype": "Purchase Invoice", "against": bill,
			"reason": "Damaged in Transit", "remarks": "bale torn open",
			"lines": [{"row": lines[0]["row"], "qty": 1}]})
		result = submit_return(draft["name"])

		frappe.set_user("Administrator")
		note = get_html_and_style(doc="Tex Purchase Return", name=result["name"],
		                          print_format="Tex Purchase Return Note")["html"]
		self.assertIn("GOODS RETURN NOTE", note)
		self.assertIn("bale torn open", note)

		debit = get_html_and_style(doc="Purchase Invoice", name=result["debit_note"],
		                           print_format="Tex Debit Note")["html"]
		self.assertIn("DEBIT NOTE", debit)


class TestTheReturnsList(PurchaseReturnBase):
	def _sent_back(self, reason: str = "Short Supply") -> str:
		from a3_tex.api.purchase_return import save_return, submit_return

		bill = self.bought("invoice_with_stock")
		lines = self.rows_of("Purchase Invoice", bill)
		draft = save_return({
			"against_doctype": "Purchase Invoice", "against": bill,
			"reason": reason, "remarks": "recorded for the list",
			"lines": [{"row": lines[0]["row"], "qty": 1}]})
		submit_return(draft["name"])
		return draft["name"]

	def test_the_list_pages(self):
		from a3_tex.api.purchase_return import list_returns

		for _ in range(3):
			self._sent_back()

		page = list_returns(page_size=2)
		self.assertEqual(len(page["rows"]), 2)
		self.assertGreaterEqual(page["total"], 3)
		self.assertGreaterEqual(page["pages"], 2)
		self.assertEqual(page["page"], 1)

	def test_the_reason_filter_narrows(self):
		from a3_tex.api.purchase_return import list_returns

		self._sent_back(reason="Short Supply")
		self._sent_back(reason="Excess Supply")

		only = list_returns(reason="Excess Supply")
		self.assertTrue(only["rows"])
		for row in only["rows"]:
			self.assertEqual(row["reason"], "Excess Supply")
