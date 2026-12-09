# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The textile GST slab: 5% at or below Rs 1,000 a piece, 12% above.

This is the one piece of tax behaviour a cloth shop cannot be billed without,
and it is entirely ERPNext's machinery driven by seed data. These tests check
the seed, not the machinery.
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt, nowdate

from a3_tex.tests import fixtures


class TestSlabBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		from a3_tex.setup import tax

		tax.run(company=cls.shop["company"])
		frappe.db.commit()
		cls.abbr = frappe.get_cached_value("Company", cls.shop["company"], "abbr")

	def template(self, rate: str) -> str:
		return f"GST {rate} - {self.abbr}"


class TestTemplates(TestSlabBase):
	def test_a_template_exists_for_each_rate_a_shop_charges(self):
		for rate in ("0%", "5%", "12%", "18%"):
			self.assertTrue(frappe.db.exists("Item Tax Template", self.template(rate)),
			                f"missing {self.template(rate)}")

	def test_intra_state_accounts_carry_half_the_rate(self):
		"""india_compliance refuses the template otherwise: CGST and SGST split
		the rate between them, IGST carries all of it."""
		doc = frappe.get_doc("Item Tax Template", self.template("12%"))
		self.assertTrue(doc.taxes, "the 12% template has no accounts on it")

		rates = sorted({flt(row.tax_rate) for row in doc.taxes})
		self.assertIn(6.0, rates, f"no 6% (half of 12) account row: {rates}")


class TestTheSlab(TestSlabBase):
	"""`base_net_rate` is the per-unit net rate — exactly what the slab is
	written against."""

	def _template_for(self, price: float) -> str | None:
		from erpnext.stock.get_item_details import get_item_tax_template

		out = {}
		return get_item_tax_template(
			frappe._dict({
				"company": self.shop["company"],
				"item_code": self.a_kurta(),
				"base_net_rate": price,
				"posting_date": nowdate(),
				"tax_category": "",
			}),
			frappe.get_cached_doc("Item", self.a_kurta()),
			out,
		)

	def a_kurta(self) -> str:
		from erpnext.controllers.item_variant import get_variant

		return get_variant(fixtures.STYLE, args={"Tex Size": "M", "Tex Colour": "Maroon"})

	def test_a_kurta_under_a_thousand_is_five_percent(self):
		self.assertEqual(self._template_for(900), self.template("5%"))

	def test_exactly_a_thousand_is_still_five_percent(self):
		"""The rule is 'at or below Rs 1,000', so the boundary belongs to 5%."""
		self.assertEqual(self._template_for(1000), self.template("5%"))

	def test_a_rupee_over_is_twelve_percent(self):
		self.assertEqual(self._template_for(1000.01), self.template("12%"))

	def test_a_kurta_over_a_thousand_is_twelve_percent(self):
		self.assertEqual(self._template_for(1200), self.template("12%"))

	def _bands_of(self, group_name: str) -> list[tuple]:
		"""This company's bands on a group.

		A bench can carry more than one company, and each gets its own templates
		on the same Item Group — `_get_item_tax_template` filters by company, so
		the rows coexist. The assertion has to filter the same way.
		"""
		group = frappe.get_doc("Item Group", group_name)
		mine = set(frappe.get_all(
			"Item Tax Template", filters={"company": self.shop["company"]}, pluck="name"))
		return [(flt(row.minimum_net_rate), flt(row.maximum_net_rate))
		        for row in group.taxes if row.item_tax_template in mine]

	def test_the_bands_do_not_overlap(self):
		"""Exactly one band may match a price. Overlapping bands would leave the
		answer to an upstream sort whose key is a leaked loop variable."""
		bands = [band for band in self._bands_of("Womenswear") if band[1]]
		self.assertEqual(len(bands), 2, f"expected two bands, got {bands}")

		low, high = sorted(bands)
		self.assertLess(low[1], high[0], f"bands overlap: {low} and {high}")

	def test_every_band_row_is_dated(self):
		"""Without `valid_from` the upstream sort key is constant and row order
		decides ties. With it, the sort is the date and is deterministic."""
		for group_name in ("Menswear", "Womenswear", "Fabric"):
			group = frappe.get_doc("Item Group", group_name)
			for row in group.taxes:
				with self.subTest(group=group_name, template=row.item_tax_template):
					self.assertTrue(row.valid_from, "band row carries no valid_from")


class TestFlatRates(TestTheSlab):
	def test_cloth_by_the_metre_is_five_percent_whatever_it_costs(self):
		"""A metre of silk at Rs 3,000 is still 5% — the slab is apparel only."""
		from erpnext.stock.get_item_details import get_item_tax_template

		out = {}
		for price in (120, 3000):
			with self.subTest(price=price):
				chosen = get_item_tax_template(
					frappe._dict({
						"company": self.shop["company"],
						"item_code": fixtures.FABRIC,
						"base_net_rate": price,
						"posting_date": nowdate(),
						"tax_category": "",
					}),
					frappe.get_cached_doc("Item", fixtures.FABRIC),
					out,
				)
				self.assertEqual(chosen, self.template("5%"))

	def test_a_flat_band_has_no_ceiling(self):
		"""`is_within_valid_range` treats a zero maximum as 'always matches',
		which is exactly what a flat rate wants."""
		bands = self._bands_of("Fabric")
		self.assertEqual(len(bands), 1, f"fabric should have one flat band, got {bands}")
		self.assertEqual(bands[0][1], 0.0)


class TestInheritance(TestSlabBase):
	def test_a_child_group_inherits_its_parent_s_band(self):
		"""Nobody maintains a rate on 'Shirts'. It comes from 'Menswear' through
		ERPNext's own ancestor walk, which is why the bands live on the tree."""
		from erpnext.stock.get_item_details import _get_item_tax_template_from_item_group

		out = {}
		chosen = _get_item_tax_template_from_item_group(
			frappe._dict({
				"company": self.shop["company"],
				"base_net_rate": 750,
				"posting_date": nowdate(),
				"tax_category": "",
			}),
			"Shirts",
			out,
		)
		self.assertEqual(chosen, self.template("5%"))

	def test_shirts_over_a_thousand_inherit_the_upper_band_too(self):
		from erpnext.stock.get_item_details import _get_item_tax_template_from_item_group

		out = {}
		chosen = _get_item_tax_template_from_item_group(
			frappe._dict({
				"company": self.shop["company"],
				"base_net_rate": 1500,
				"posting_date": nowdate(),
				"tax_category": "",
			}),
			"Shirts",
			out,
		)
		self.assertEqual(chosen, self.template("12%"))


class TestSlabWarning(TestSlabBase):
	def test_a_price_near_the_boundary_gets_a_plain_english_warning(self):
		from a3_tex.setup.tax import slab_warning

		message = slab_warning(fixtures.STYLE, 1020)
		self.assertIsNotNone(message, "no warning just over the boundary")
		self.assertIn("12%", message)
		self.assertIn("5%", message)

	def test_a_price_nowhere_near_the_boundary_says_nothing(self):
		from a3_tex.setup.tax import slab_warning

		self.assertIsNone(slab_warning(fixtures.STYLE, 250))

	def test_fabric_never_warns_because_it_is_not_slabbed(self):
		from a3_tex.setup.tax import slab_warning

		self.assertIsNone(slab_warning(fixtures.FABRIC, 1020))
