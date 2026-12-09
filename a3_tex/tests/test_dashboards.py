# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The desk page: cards that resolve, charts that draw, one workspace.

Counter staff never see any of this — their accounts are Website Users. It is
for the two roles that keep the desk, and the tests are mostly about it being
*correct on a real site* rather than merely existing.
"""

import json

import frappe
from frappe.tests.utils import FrappeTestCase

from a3_tex.setup.dashboards import CARDS, CHARTS, MODULE, WORKSPACE
from a3_tex.tests import fixtures


class DashboardBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		from a3_tex.setup import dashboards

		dashboards.run()
		frappe.db.commit()


class TestTheNumbers(DashboardBase):
	def test_every_card_exists(self):
		for label, doctype, *_rest in CARDS:
			if not frappe.db.exists("DocType", doctype):
				continue
			with self.subTest(card=label):
				self.assertTrue(frappe.db.exists("Number Card", label))

	def test_every_card_actually_resolves(self):
		"""A card that exists and throws is worse than no card — it sits on the
		page saying nothing while looking like it should say something."""
		from frappe.desk.doctype.number_card.number_card import get_result

		broken = []
		for label, *_rest in CARDS:
			if not frappe.db.exists("Number Card", label):
				continue
			doc = frappe.get_doc("Number Card", label)
			try:
				get_result(doc, json.loads(doc.filters_json or "[]"))
			except Exception as error:
				broken.append(f"{label}: {error}")
		self.assertEqual(broken, [], "cards that raised: " + "; ".join(broken))

	def test_a_today_card_means_today(self):
		"""The filter is a stored date, so without re-dating it would freeze on
		the day the app was installed."""
		from frappe.utils import nowdate

		from a3_tex.setup.dashboards import refresh_today

		frappe.db.set_value("Number Card", "Sold today", "filters_json",
		                    json.dumps([["posting_date", "=", "2020-01-01"]]),
		                    update_modified=False)
		refresh_today()

		filters = json.loads(
			frappe.db.get_value("Number Card", "Sold today", "filters_json"))
		dates = [row[2] for row in filters if row[0] == "posting_date"]
		self.assertEqual(dates, [nowdate()])


class TestTheCharts(DashboardBase):
	def test_every_chart_draws(self):
		from frappe.desk.doctype.dashboard_chart.dashboard_chart import get as chart_get

		broken = []
		for name, *_rest in CHARTS:
			if not frappe.db.exists("Dashboard Chart", name):
				continue
			try:
				chart_get(chart_name=name)
			except Exception as error:
				broken.append(f"{name}: {error}")
		self.assertEqual(broken, [], "charts that raised: " + "; ".join(broken))

	def test_a_group_by_chart_groups_on_a_field_that_exists(self):
		for name, doctype, chart_type, based_on, *_rest in CHARTS:
			if chart_type != "Group By":
				continue
			with self.subTest(chart=name):
				self.assertTrue(frappe.get_meta(doctype).has_field(based_on))


class TestTheWorkspace(DashboardBase):
	def test_there_is_one_page_and_it_is_ours(self):
		self.assertTrue(frappe.db.exists("Workspace", WORKSPACE))
		self.assertEqual(frappe.db.get_value("Workspace", WORKSPACE, "module"), MODULE)

	def test_every_shortcut_points_somewhere_real(self):
		doc = frappe.get_doc("Workspace", WORKSPACE)
		self.assertTrue(doc.shortcuts, "the page has no way into anything")

		for row in doc.shortcuts:
			with self.subTest(shortcut=row.label):
				if row.type == "URL":
					self.assertTrue(row.url)
					continue
				self.assertTrue(frappe.db.exists(row.type, row.link_to),
				                f"{row.label} points at a missing {row.type}")

	def test_a_report_shortcut_carries_no_doc_view(self):
		"""`doc_view` is for DocType shortcuts, and "Report" is not one of its
		options — setting it fails the whole workspace save."""
		doc = frappe.get_doc("Workspace", WORKSPACE)
		for row in doc.shortcuts:
			if row.type == "Report":
				with self.subTest(shortcut=row.label):
					self.assertFalse(row.doc_view)

	def test_the_page_has_content_blocks(self):
		content = json.loads(frappe.db.get_value("Workspace", WORKSPACE, "content"))
		kinds = {block["type"] for block in content}
		self.assertIn("number_card", kinds)
		self.assertIn("chart", kinds)
		self.assertIn("shortcut", kinds)

	def test_rebuilding_it_does_not_duplicate_anything(self):
		from a3_tex.setup import dashboards

		before = frappe.get_doc("Workspace", WORKSPACE)
		counts = (len(before.shortcuts), len(before.number_cards), len(before.charts))

		dashboards.run()

		after = frappe.get_doc("Workspace", WORKSPACE)
		self.assertEqual(
			(len(after.shortcuts), len(after.number_cards), len(after.charts)), counts)
		self.assertEqual(frappe.db.count("Workspace", {"module": MODULE}), 1)
