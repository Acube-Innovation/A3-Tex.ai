# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The textile catalogue: styles, size runs, and the cache that makes them fast."""

import frappe
from frappe.tests.utils import FrappeTestCase

from a3_tex.tests import fixtures


class TestCatalogueBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()

	def as_cashier(self):
		frappe.set_user(self.shop["cashier"]["user"])
		self.addCleanup(frappe.set_user, "Administrator")


class TestSizeOrder(TestCatalogueBase):
	def test_sizes_come_back_in_the_order_a_shop_reads_them(self):
		"""S before M before L. Alphabetical gives L, M, S — which is unreadable
		to somebody holding the stack."""
		from a3_tex.a3_tex_catalogue.doctype.tex_size_chart.tex_size_chart import ordered_sizes

		sizes = ordered_sizes()
		for smaller, larger in (("XS", "S"), ("S", "M"), ("M", "L"), ("L", "XL"), ("XL", "XXL")):
			self.assertLess(sizes.index(smaller), sizes.index(larger),
			                f"{smaller} should come before {larger}, got {sizes}")

	def test_a_chart_pushes_its_sizes_onto_the_attribute(self):
		values = frappe.get_all(
			"Item Attribute Value",
			filters={"parent": "Tex Size", "parenttype": "Item Attribute"},
			pluck="attribute_value",
		)
		for size in ("S", "M", "L", "XL", "Free Size"):
			self.assertIn(size, values)

	def test_two_sizes_cannot_share_a_short_form(self):
		"""The short form goes into the item code, so a clash makes two SKUs one."""
		chart = frappe.new_doc("Tex Size Chart")
		chart.chart_name = "Clashing Chart"
		chart.append("rows", {"size": "Large", "abbr": "L"})
		chart.append("rows", {"size": "Long", "abbr": "L"})
		with self.assertRaises(frappe.ValidationError):
			chart.insert(ignore_permissions=True)


class TestVariants(TestCatalogueBase):
	def test_a_variant_gets_a_readable_item_code(self):
		"""ERPNext builds it from the attribute abbreviations, in the order the
		style declares its attributes — size first here, then colour. Free, unique,
		readable on a hang tag, and already a good barcode payload."""
		from erpnext.controllers.item_variant import get_variant

		code = get_variant(fixtures.STYLE, args={"Tex Size": "L", "Tex Colour": "Maroon"})
		self.assertEqual(code, f"{fixtures.STYLE}-L-MRN")

	def test_the_size_and_colour_are_cached_on_flat_columns(self):
		"""A report grouping sixty thousand items by size must not join a child
		table to do it. The columns are a cache, rebuilt on every save."""
		from erpnext.controllers.item_variant import get_variant

		code = get_variant(fixtures.STYLE, args={"Tex Size": "M", "Tex Colour": "Navy Blue"})
		row = frappe.db.get_value("Item", code, ["tex_size", "tex_colour"], as_dict=True)
		self.assertEqual(row.tex_size, "M")
		self.assertEqual(row.tex_colour, "Navy Blue")

	def test_a_variant_inherits_the_style_s_textile_fields(self):
		from erpnext.controllers.item_variant import get_variant

		code = get_variant(fixtures.STYLE, args={"Tex Size": "S", "Tex Colour": "Maroon"})
		row = frappe.db.get_value(
			"Item", code, ["tex_item_kind", "tex_sold_by", "tex_style_code", "item_group"],
			as_dict=True)
		self.assertEqual(row.tex_item_kind, "Garment")
		self.assertEqual(row.tex_sold_by, "Piece")
		self.assertEqual(row.tex_style_code, "KRT-TEST")

	def test_a_style_holding_stock_cannot_become_a_template(self):
		"""ERPNext refuses this at sale time, with a customer already waiting."""
		item = frappe.new_doc("Item")
		item.item_code = "TEST-PLAIN-SHIRT"
		item.item_name = "Test Plain Shirt"
		item.item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
		item.stock_uom = "Nos"
		item.is_stock_item = 1
		item.tex_item_kind = "Garment"
		if item.meta.has_field("gst_hsn_code"):
			item.gst_hsn_code = fixtures.HSN_GARMENT
		item.flags.ignore_permissions = True
		item.flags.ignore_mandatory = True
		item.insert(ignore_permissions=True)

		fixtures.receive_stock(item.name, 5, self.shop["warehouses"]["selling"], rate=200)

		item.reload()
		item.has_variants = 1
		item.variant_based_on = "Item Attribute"
		item.append("attributes", {"attribute": "Tex Size"})
		with self.assertRaises(frappe.ValidationError):
			item.save(ignore_permissions=True)


class TestCatalogueApi(TestCatalogueBase):
	def test_search_returns_styles_not_variants(self):
		"""One tile per shirt, never thirty rows for its sizes."""
		self.as_cashier()
		from a3_tex.api.catalogue import search

		rows = search(query="Kurta")
		codes = [row["item_code"] for row in rows]
		self.assertIn(fixtures.STYLE, codes)
		for code in codes:
			self.assertFalse(frappe.db.get_value("Item", code, "variant_of"),
			                 f"{code} is a variant and should not be a search result")

	def test_the_grid_has_both_axes_in_chart_order(self):
		self.as_cashier()
		from a3_tex.api.catalogue import variant_grid

		grid = variant_grid(fixtures.STYLE)
		self.assertEqual(grid["sizes"][:3], ["XS", "S", "M"])
		self.assertIn("Maroon", grid["colours"])

		cell = grid["cells"].get("L|Maroon")
		self.assertIsNotNone(cell, f"no L/Maroon cell in {sorted(grid['cells'])}")
		self.assertTrue(cell["exists"])

	def test_the_grid_reports_what_is_on_the_shelf(self):
		self.as_cashier()
		from a3_tex.api.catalogue import variant_grid
		from erpnext.controllers.item_variant import get_variant

		code = get_variant(fixtures.STYLE, args={"Tex Size": "S", "Tex Colour": "Navy Blue"})
		frappe.set_user("Administrator")
		fixtures.receive_stock(code, 7, self.shop["warehouses"]["selling"], rate=400)
		frappe.set_user(self.shop["cashier"]["user"])

		grid = variant_grid(fixtures.STYLE)
		self.assertEqual(grid["cells"]["S|Navy Blue"]["available"], 7)

	def test_a_missing_cell_can_be_made_on_the_spot(self):
		"""A shop that never bought a 3XL should still be able to buy one today."""
		frappe.set_user("Administrator")
		from a3_tex.api.catalogue import resolve_variant

		args = {"Tex Size": "3XL", "Tex Colour": "Maroon"}
		self.assertIsNone(resolve_variant(fixtures.STYLE, args, create=0)["item_code"])

		made = resolve_variant(fixtures.STYLE, args, create=1)
		self.assertTrue(made["created"])
		self.assertTrue(made["item_code"])
		self.assertEqual(frappe.db.get_value("Item", made["item_code"], "tex_size"), "3XL")

	def test_fabric_cannot_be_given_sizes(self):
		"""A metre has no size. Its axis is the dye lot, which is a Batch."""
		frappe.set_user("Administrator")
		from a3_tex.api.catalogue import quick_item

		with self.assertRaises(frappe.ValidationError):
			quick_item({"item_code": "TEST-BAD-FABRIC", "tex_item_kind": "Fabric",
			            "sizes": ["S", "M"]})

	def test_new_fabric_is_batched_and_measured(self):
		frappe.set_user("Administrator")
		from a3_tex.api.catalogue import quick_item

		made = quick_item({"item_code": "TEST-SILK-44", "item_name": "Test Silk 44 inch",
		                   "tex_item_kind": "Fabric", "item_group": "Cotton Fabric",
		                   "gst_hsn_code": fixtures.HSN_FABRIC})
		row = frappe.db.get_value(
			"Item", made["item_code"],
			["stock_uom", "has_batch_no", "tex_sold_by", "has_variants"], as_dict=True)
		self.assertEqual(row.stock_uom, "Meter")
		self.assertEqual(row.has_batch_no, 1)
		self.assertEqual(row.tex_sold_by, "Metre")
		self.assertEqual(row.has_variants, 0)

	def test_a_new_item_inherits_the_hsn_its_neighbours_use(self):
		"""A buyer should not look up an eight-digit code for the fourth kurta
		this week. GST still needs one, so if the group has none, we ask."""
		frappe.set_user("Administrator")
		from a3_tex.api.catalogue import quick_item

		made = quick_item({"item_code": "TEST-COTTON-44", "item_name": "Test Cotton 44 inch",
		                   "tex_item_kind": "Fabric", "item_group": "Cotton Fabric"})
		self.assertEqual(
			frappe.db.get_value("Item", made["item_code"], "gst_hsn_code"),
			fixtures.HSN_FABRIC,
		)

	def test_an_item_with_nowhere_to_borrow_an_hsn_from_is_refused(self):
		frappe.set_user("Administrator")
		from a3_tex.api.catalogue import quick_item

		with self.assertRaises(frappe.ValidationError) as caught:
			quick_item({"item_code": "TEST-NO-HSN", "tex_item_kind": "Accessory",
			            "item_group": "Trims & Buttons"})
		self.assertIn("HSN", str(caught.exception))

	def test_the_search_never_reaches_into_another_shop(self):
		"""`_warehouses` refuses a warehouse the caller's shop does not hold."""
		self.as_cashier()
		from a3_tex.api.catalogue import _warehouses

		own = _warehouses(self.shop["branch"])
		self.assertIn(self.shop["warehouses"]["selling"], own)
		self.assertEqual(_warehouses(self.shop["branch"], "Somebody Elses Shelf - X"), [])


class TestPhotosOnTheShelf(TestCatalogueBase):
	"""A counter photographs what it sells, and the tiles show it."""

	# A 1x1 PNG, base64 — the smallest thing that is really an image.
	PIXEL = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
	         "AAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

	def an_item(self) -> str:
		from a3_tex.api.catalogue import quick_item

		code = "TEST-PHOTO-ITEM"
		if not frappe.db.exists("Item", code):
			quick_item({"item_code": code, "item_name": "Photo Test Shirt",
			            "tex_item_kind": "Garment"})
		self.addCleanup(frappe.db.set_value, "Item", code, "image", None)
		return code

	def test_a_photo_can_be_put_on_an_item(self):
		from a3_tex.api.catalogue import search, set_item_image

		code = self.an_item()
		result = set_item_image(code, "shirt.png", self.PIXEL)

		self.assertTrue(result["image"], "no photo came back")
		self.assertEqual(frappe.db.get_value("Item", code, "image"), result["image"])

		found = [row for row in search(query=code) if row["item_code"] == code]
		self.assertTrue(found, "the item vanished from the search")
		self.assertEqual(found[0]["image"], result["image"],
		                 "the tile would have nothing to draw")

	def test_a_photo_can_be_taken_off(self):
		from a3_tex.api.catalogue import set_item_image

		code = self.an_item()
		set_item_image(code, "shirt.png", self.PIXEL)
		self.assertIsNone(set_item_image(code)["image"])
		self.assertFalse(frappe.db.get_value("Item", code, "image"))

	def test_something_that_is_not_an_image_is_refused(self):
		from a3_tex.api.catalogue import set_item_image

		code = self.an_item()
		with self.assertRaises(frappe.ValidationError) as caught:
			set_item_image(code, "prices.pdf", self.PIXEL)
		self.assertIn("jpg", str(caught.exception).lower())

	def test_a_photo_too_big_for_a_shop_connection_is_refused(self):
		"""A screen full of 6 MB originals is a counter that stops being used."""
		import base64

		from a3_tex.api.catalogue import MAX_IMAGE_BYTES, set_item_image

		code = self.an_item()
		huge = base64.b64encode(b"\0" * (MAX_IMAGE_BYTES + 1)).decode()
		with self.assertRaises(frappe.ValidationError) as caught:
			set_item_image(code, "shirt.png", huge)
		self.assertIn("mb", str(caught.exception).lower())


class TestTheColourSwatches(TestCatalogueBase):
	def test_every_real_shade_knows_what_colour_it_is(self):
		"""The chip on a cart line is painted from this, so a shade with no
		swatch is a grey chip that says "Maroon"."""
		from a3_tex.api.catalogue import _colours

		rows = {row["value"]: row.get("swatch") for row in _colours()}
		for shade in ("Black", "Maroon", "Navy Blue", "Olive", "Mustard"):
			self.assertTrue(rows.get(shade), f"{shade} has no swatch")

	def test_a_shade_that_is_not_one_colour_carries_none(self):
		from a3_tex.api.catalogue import _colours

		rows = {row["value"]: row.get("swatch") for row in _colours()}
		self.assertFalse(rows.get("Multicolour"))
		self.assertFalse(rows.get("Printed"))

	def test_the_counter_is_told_whether_to_show_photos(self):
		from a3_tex.api.pos import bootstrap

		frappe.set_user(self.shop["cashier"]["user"])
		self.addCleanup(frappe.set_user, "Administrator")
		self.assertIn("show_images", bootstrap())


class TestTheHsnPicker(TestCatalogueBase):
	"""The item form's HSN typeahead. A picked code must always save, because a
	typed one need not — wrong length or simply not a real code both get refused
	by india_compliance, and the point of the search is to make that impossible.
	"""

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")

	def test_it_only_offers_billable_lengths(self):
		from a3_tex.api.catalogue import search_hsn

		rows = search_hsn(query="6109")
		self.assertTrue(rows, "the master should have apparel HSNs")
		self.assertTrue(all(len(r["name"]) in (6, 8) for r in rows),
		                "a 4-digit heading would be refused on save")

	def test_every_offered_code_actually_saves_on_an_item(self):
		"""The guarantee the free-text box could not make."""
		from a3_tex.api.catalogue import quick_item, search_hsn

		code = search_hsn(query="6109")[0]["name"]
		made = quick_item({"item_name": "HSN Pick Kurta", "tex_item_kind": "Garment",
		                   "gst_hsn_code": code})
		self.assertEqual(frappe.db.get_value("Item", made["item_code"], "gst_hsn_code"),
		                 code)
		self.addCleanup(frappe.delete_doc, "Item", made["item_code"],
		                force=True, ignore_permissions=True)

	def test_a_search_matches_the_description_too(self):
		from a3_tex.api.catalogue import search_hsn

		rows = search_hsn(query="cotton")
		self.assertTrue(rows, "cotton should match some HSN descriptions")


class TestMakingAStyleFromThePortal(TestCatalogueBase):
	"""What the New item button does when a buyer names a garment run."""

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")

	def test_a_garment_with_sizes_and_colours_becomes_a_template(self):
		from a3_tex.api.catalogue import quick_item, variant_grid

		made = quick_item({"item_name": "Portal Kurta Test", "tex_item_kind": "Garment",
		                   "gst_hsn_code": fixtures.HSN_GARMENT, "tex_style_code": "KRT-PORTAL",
		                   "sizes": ["S", "M", "L"], "colours": ["Maroon"]})
		self.addCleanup(frappe.delete_doc, "Item", made["item_code"],
		                force=True, ignore_permissions=True)

		self.assertTrue(made["has_variants"])
		# The style carries the size and colour attributes; the grid axis lists
		# every value on the attribute (a shop may buy any size), so assert the
		# style varies on both axes rather than pinning the axis to what we ticked.
		attrs = frappe.get_all("Item Variant Attribute",
		                       filters={"parent": made["item_code"]}, pluck="attribute")
		self.assertIn("Tex Size", attrs)
		self.assertIn("Tex Colour", attrs)
		grid = variant_grid(made["item_code"])
		for size in ("S", "M", "L"):
			self.assertIn(size, grid["sizes"])
		self.assertIn("Maroon", grid["colours"])
