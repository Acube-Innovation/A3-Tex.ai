# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Barcodes and hang tags.

The one thing that must not silently go wrong here is drawing a QR where a
Code128 belongs — a counter scanner will not read it, and nobody finds out
until a customer is standing there.
"""

import base64

import frappe
from frappe.tests.utils import FrappeTestCase

from a3_tex.tests import fixtures


class TestBarcodeDrawing(FrappeTestCase):
	def test_a_barcode_is_a_real_code128_png(self):
		"""A3 Retail's helper reaches for `frappe.utils.get_barcode`, which does
		not exist in this Frappe — so every barcode it draws is quietly a QR.
		This one calls python-barcode directly."""
		from a3_tex.utils.barcode import code128

		uri = code128("TEST-KURTA-L-MRN")
		self.assertTrue(uri.startswith("data:image/png;base64,"), uri[:40])

		payload = base64.b64decode(uri.split(",", 1)[1])
		self.assertEqual(payload[:4], b"\x89PNG", "not a PNG")
		self.assertGreater(len(payload), 300, "suspiciously small for a barcode")

	def test_the_frappe_helper_this_deliberately_avoids_is_still_absent(self):
		"""If a later Frappe adds it, revisit `utils/barcode.py` — but until
		then the fallback path is the only path and must stay ours."""
		import frappe.utils

		self.assertFalse(hasattr(frappe.utils, "get_barcode"))

	def test_nothing_in_gives_nothing_out(self):
		from a3_tex.utils.barcode import code128

		self.assertEqual(code128(""), "")

	def test_a_readable_code_is_recognised_as_scannable(self):
		from a3_tex.utils.barcode import is_scannable

		self.assertTrue(is_scannable("TEST-KURTA-L-MRN"))
		self.assertFalse(is_scannable(""))
		self.assertFalse(is_scannable("A" * 40), "too long to print at a readable density")
		self.assertFalse(is_scannable("कुर्ता"), "Code128 is ASCII only")


class TestBarcodeAssignment(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()

	def a_kurta(self) -> str:
		from erpnext.controllers.item_variant import get_variant

		return get_variant(fixtures.STYLE, args={"Tex Size": "L", "Tex Colour": "Maroon"})

	def test_the_barcode_is_the_item_code(self):
		"""Inventing a second number means maintaining a mapping nobody can read
		off the label."""
		from a3_tex.api.labels import ensure_barcode

		code = self.a_kurta()
		result = ensure_barcode(code)
		self.assertEqual(result["barcode"], code)

	def test_assigning_twice_does_not_make_a_second_one(self):
		from a3_tex.api.labels import ensure_barcode

		code = self.a_kurta()
		ensure_barcode(code)
		ensure_barcode(code)
		rows = frappe.get_all("Item Barcode",
		                      filters={"parent": code, "parenttype": "Item"}, pluck="name")
		self.assertEqual(len(rows), 1)

	def test_the_barcode_type_is_left_blank_on_purpose(self):
		"""`Item Barcode.barcode_type` has no CODE-128 option. Left blank,
		ERPNext still enforces global uniqueness but skips the EAN check digit."""
		from a3_tex.api.labels import ensure_barcode

		code = self.a_kurta()
		ensure_barcode(code)
		self.assertFalse(frappe.db.get_value(
			"Item Barcode", {"parent": code, "parenttype": "Item"}, "barcode_type"))

	def test_a_whole_delivery_can_be_labelled_at_once(self):
		from a3_tex.api.labels import assign_barcodes
		from erpnext.controllers.item_variant import get_variant

		codes = [get_variant(fixtures.STYLE, args={"Tex Size": size, "Tex Colour": "Navy Blue"})
		         for size in ("S", "M", "L")]
		assigned = assign_barcodes(codes)
		self.assertEqual(set(assigned), set(codes))
		for code in codes:
			self.assertEqual(assigned[code], code)


class TestLabelRuns(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()

	def test_twelve_shirts_make_twelve_stickers(self):
		"""Each tag is stapled to a garment, so the run is the quantity."""
		from a3_tex.print_helpers import tex_label_rows
		from erpnext.controllers.item_variant import get_variant

		doc = frappe._dict(items=[
			frappe._dict(item_code=get_variant(fixtures.STYLE,
			                                   args={"Tex Size": "M", "Tex Colour": "Maroon"}),
			             item_name="Kurta", qty=12, tex_mrp=1200),
		])
		self.assertEqual(len(tex_label_rows(doc)), 12)

	def test_cloth_gets_one_label_on_the_roll_not_one_per_metre(self):
		from a3_tex.print_helpers import tex_label_rows

		doc = frappe._dict(items=[
			frappe._dict(item_code=fixtures.FABRIC, item_name="Cotton", qty=40, tex_mrp=260),
		])
		self.assertEqual(len(tex_label_rows(doc)), 1)

	def test_a_mistyped_quantity_cannot_spool_a_ream(self):
		from a3_tex.print_helpers import tex_label_rows
		from erpnext.controllers.item_variant import get_variant

		doc = frappe._dict(items=[
			frappe._dict(item_code=get_variant(fixtures.STYLE,
			                                   args={"Tex Size": "S", "Tex Colour": "Maroon"}),
			             item_name="Kurta", qty=99999, tex_mrp=1200),
		])
		self.assertEqual(len(tex_label_rows(doc, cap=50)), 50)


class TestPrintFormats(FrappeTestCase):
	def test_every_format_is_registered_and_prefixed(self):
		from a3_tex.setup.print_formats import FORMATS

		for name, doctype, _template, _size in FORMATS:
			if not frappe.db.exists("DocType", doctype):
				continue
			with self.subTest(format=name):
				self.assertTrue(frappe.db.exists("Print Format", name))
				self.assertTrue(name.startswith("Tex "),
				                "Print Format names are unique site-wide, so ours are prefixed")

	def test_a_format_is_a_thin_wrapper_around_a_file(self):
		"""The markup lives where it can be diffed, not in a database field."""
		html = frappe.db.get_value("Print Format", "Tex Item Label", "html")
		self.assertIn("{% include", html)
		self.assertIn("a3_tex/templates/print_formats", html)

	def test_the_label_page_is_the_sticker(self):
		css = frappe.db.get_value("Print Style", "A3 Tex Label 50mm", "css")
		self.assertIn("50mm 25mm", css)
