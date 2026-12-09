# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The floor's basket, as a document: what it keeps true on its own."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from a3_tex.a3_tex_retail.doctype.tex_sales_session.tex_sales_session import (
	AT_COUNTER,
	BILLED,
	SENT,
	on_invoice_cancel,
	on_invoice_submit,
)
from a3_tex.tests import fixtures


def new_session(name="Test Customer", mobile="9000000001", **extra):
	doc = frappe.new_doc("Tex Sales Session")
	doc.branch = fixtures.BRANCH
	doc.customer_name = name
	doc.mobile_no = mobile
	doc.update(extra)
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return doc


SHIRT = {"item_code": "SS-TEST-SHIRT", "item_name": "Shirt", "tex_sold_by": "Piece", "rate": 500,
         "stock_uom": "Nos"}
CLOTH = {"item_code": "SS-TEST-CLOTH", "item_name": "Cloth", "tex_sold_by": "Metre", "rate": 200,
         "stock_uom": "Meter"}


class TestTexSalesSession(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		fixtures.setup()
		for spec in (SHIRT, CLOTH):
			if frappe.db.exists("Item", spec["item_code"]):
				continue
			item = frappe.new_doc("Item")
			item.item_code = spec["item_code"]
			item.item_name = spec["item_name"]
			item.item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
			item.stock_uom = spec["stock_uom"]
			item.tex_sold_by = spec["tex_sold_by"]
			if item.meta.has_field("gst_hsn_code"):
				item.gst_hsn_code = fixtures.HSN_FABRIC
			item.flags.ignore_permissions = True
			item.flags.ignore_mandatory = True
			item.insert(ignore_permissions=True)

	def test_a_token_is_the_next_number_today_at_this_shop(self):
		first = new_session(mobile="9000000011")
		second = new_session(mobile="9000000012")
		self.assertEqual(second.token, first.token + 1)

	def test_a_mobile_number_is_kept_as_ten_digits(self):
		doc = new_session(mobile="+91 90000-00013")
		self.assertEqual(doc.mobile_no, "9000000013")

	def test_a_short_number_is_refused_in_words(self):
		with self.assertRaisesRegex(frappe.ValidationError, "only 5 digits"):
			new_session(mobile="90000")

	def test_a_customer_needs_a_name(self):
		with self.assertRaisesRegex(frappe.ValidationError, "name"):
			new_session(name="   ", mobile="9000000014")

	def test_a_name_typed_with_extra_spaces_is_tidied(self):
		self.assertEqual(new_session(name="  Asha   Rani ", mobile="9000000015").customer_name, "Asha Rani")

	def test_a_garment_scanned_twice_is_two_of_it(self):
		doc = new_session(mobile="9000000016")
		doc.add_line(SHIRT)
		doc.add_line(SHIRT)
		doc.save(ignore_permissions=True)
		self.assertEqual(len(doc.items), 1)
		self.assertEqual(flt(doc.items[0].qty), 2)
		self.assertEqual(flt(doc.estimated_total), 1000)

	def test_two_cuts_of_cloth_stay_two_lines(self):
		doc = new_session(mobile="9000000017")
		doc.add_line(CLOTH, qty=2.5)
		doc.add_line(CLOTH, qty=1.25)
		doc.save(ignore_permissions=True)
		self.assertEqual([flt(row.qty) for row in doc.items], [2.5, 1.25])
		self.assertEqual(flt(doc.total_qty), 3.75)
		self.assertEqual(flt(doc.estimated_total), 750)

	def test_a_known_number_is_matched_to_its_customer(self):
		from a3_tex.api.customer import mobile_field

		field = mobile_field()
		customer = fixtures.ensure_customer("Floor Regular")
		frappe.db.set_value("Customer", customer, field, "9000000018")

		doc = new_session(name="Somebody", mobile="9000000018")
		self.assertEqual(doc.customer, customer)
		self.assertEqual(doc.returning, 1)

	def test_a_customer_is_made_only_when_asked_for(self):
		doc = new_session(name="New Face", mobile="9000000019")
		self.assertFalse(doc.customer, "a browser who walks out leaves no customer master behind")

		made = doc.ensure_customer()
		self.assertEqual(frappe.db.get_value("Customer", made, "customer_name"), "New Face")
		self.assertEqual(doc.ensure_customer(), made, "asking twice does not make two")

	def test_the_bill_closes_the_session_and_a_cancelled_bill_reopens_it(self):
		doc = new_session(mobile="9000000020", status=AT_COUNTER)
		invoice = frappe._dict(name="SINV-FAKE-1", tex_sales_session=doc.name, is_return=0,
		                       rounded_total=1234, grand_total=1233.6, tex_counter=None,
		                       tex_pos_opening_entry=None)

		on_invoice_submit(invoice)
		self.assertEqual(frappe.db.get_value("Tex Sales Session", doc.name,
		                                     ["status", "sales_invoice", "billed_amount"]),
		                 (BILLED, "SINV-FAKE-1", 1234))

		on_invoice_cancel(invoice)
		self.assertEqual(frappe.db.get_value("Tex Sales Session", doc.name, ["status", "sales_invoice"]),
		                 (SENT, None))

	def test_a_return_never_touches_the_session(self):
		doc = new_session(mobile="9000000021", status=AT_COUNTER)
		on_invoice_submit(frappe._dict(name="SINV-FAKE-2", tex_sales_session=doc.name, is_return=1,
		                               grand_total=-100))
		self.assertEqual(frappe.db.get_value("Tex Sales Session", doc.name, "status"), AT_COUNTER)
