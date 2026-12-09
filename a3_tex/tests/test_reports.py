# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The report register: it runs, and it does not leak."""

import frappe
from frappe.tests.utils import FrappeTestCase

from a3_tex.setup.reports import CATEGORIES, DESCRIPTIONS, registered
from a3_tex.tests import fixtures


class ReportBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		frappe.db.commit()


class TestTheRegister(ReportBase):
	def test_every_report_runs(self):
		"""A report that only fails when somebody opens it fails in front of
		the person who needed it."""
		from a3_tex.setup.reports import smoke_test

		results = smoke_test(verbose=False)
		self.assertTrue(results, "no reports are registered")

		broken = [row for row in results if row["status"].startswith("FAILED")]
		self.assertEqual(broken, [], "reports that raised: "
		                 + ", ".join(f"{r['report']} ({r['status']})" for r in broken))

	def test_every_report_runs_for_the_people_who_open_them(self):
		"""Administrator passes everything, which is exactly why running the
		register as Administrator proves nothing.

		`query_report` also demands the `report` permission on the report's
		`ref_doctype` — and a child table has no permissions of its own, so a
		report pointed at one is refused for every real user and nobody else.
		"""
		from a3_tex.api.reports import run

		frappe.set_user(self.shop["manager"]["user"])
		self.addCleanup(frappe.set_user, "Administrator")

		broken = []
		for name in registered():
			try:
				run(name, {})
			except frappe.PermissionError:
				continue          # genuinely not this role's report
			except Exception as error:
				broken.append(f"{name}: {error}")
		self.assertEqual(broken, [], "reports that raised for a shop manager: "
		                 + "; ".join(broken))

	def test_no_report_points_at_a_child_table(self):
		for name in registered():
			ref = frappe.db.get_value("Report", name, "ref_doctype")
			with self.subTest(report=name):
				self.assertFalse(
					frappe.db.get_value("DocType", ref, "istable"),
					f"{name} reports on {ref}, a child table nobody holds permission on")

	def test_every_report_says_what_it_answers(self):
		"""A name is not a reason to click."""
		for name in registered():
			with self.subTest(report=name):
				self.assertIn(name, DESCRIPTIONS, f"{name} has no description")
				self.assertGreater(len(DESCRIPTIONS[name]), 20)

	def test_every_report_is_filed_somewhere_a_shop_looks(self):
		for name in registered():
			with self.subTest(report=name):
				self.assertIn(CATEGORIES.get(name), ("counter", "selling", "buying", "stock"))

	def test_they_are_script_reports_on_purpose(self):
		"""A Query Report cannot narrow itself to the reader's shops."""
		for name in registered():
			with self.subTest(report=name):
				self.assertEqual(
					frappe.db.get_value("Report", name, "report_type"), "Script Report")

	def test_nothing_is_registered_outside_this_app(self):
		for name in registered():
			module = frappe.db.get_value("Report", name, "module")
			self.assertTrue(module.startswith("A3 Tex"), f"{name} is filed under {module}")


class TestScoping(ReportBase):
	def test_a_reader_only_sees_their_own_shop(self):
		"""`branch_conditions` always narrows, whatever filter was passed."""
		from a3_tex.reporting import branch_conditions

		frappe.set_user(self.shop["cashier"]["user"])
		self.addCleanup(frappe.set_user, "Administrator")

		sql, _values = branch_conditions(frappe._dict(), alias="si")
		self.assertIn("in (", sql, "a counter role got an unnarrowed query")

	def test_a_blank_shop_stays_visible(self):
		"""A document not yet stamped is a bug to fix, not a row to hide from
		the person who just made it."""
		from a3_tex.reporting import branch_conditions

		frappe.set_user(self.shop["cashier"]["user"])
		self.addCleanup(frappe.set_user, "Administrator")

		sql, _values = branch_conditions(frappe._dict(), alias="si")
		self.assertIn("= ''", sql)

	def test_head_office_is_not_narrowed(self):
		from a3_tex.reporting import branch_conditions

		sql, _values = branch_conditions(frappe._dict(), alias="si")
		self.assertEqual(sql, "", "Administrator's reports were narrowed")


class TestTheCatalogue(ReportBase):
	def setUp(self):
		super().setUp()
		frappe.set_user(self.shop["manager"]["user"])
		self.addCleanup(frappe.set_user, "Administrator")

	def test_the_catalogue_groups_reports_the_way_a_shop_thinks(self):
		from a3_tex.api.reports import catalogue

		groups = {group["key"] for group in catalogue()["groups"]}
		self.assertTrue({"counter", "selling", "stock"} <= groups)

	def test_a_report_knows_what_it_asks_for(self):
		from a3_tex.api.reports import definition

		spec = definition("Tex Sales Register")
		names = {row["fieldname"] for row in spec["filters"]}
		self.assertTrue({"from_date", "to_date", "branch"} <= names,
		                f"filters read off the .js were {names}")

	def test_a_report_can_be_run_through_the_shop_app(self):
		from a3_tex.api.reports import run

		result = run("Stock Summary", {})
		self.assertIn("columns", result)
		self.assertIsInstance(result["rows"], list)

	def test_a_report_this_app_does_not_own_is_refused(self):
		from a3_tex.api.reports import run

		with self.assertRaises(frappe.PermissionError):
			run("General Ledger", {})

	def test_a_cashier_gets_their_own_shop_put_on_the_filter(self):
		from a3_tex.api.reports import run

		frappe.set_user(self.shop["cashier"]["user"])
		result = run("Tex Sales Register", {"branch": "Somewhere Else"})
		self.assertEqual(result["filters"]["branch"], self.shop["branch"],
		                 "a cashier asked for another shop and got it")

	def test_a_branch_manager_is_told_which_shop_they_are_seeing(self):
		"""A branch manager manages one branch. `branch_conditions` narrows them
		either way, so leaving the filter blank would print "all shops" above one
		shop's numbers."""
		from a3_tex.api.reports import run

		frappe.set_user(self.shop["manager"]["user"])
		result = run("Tex Sales Register", {})
		self.assertEqual(result["filters"].get("branch"), self.shop["branch"])

	def test_head_office_is_not_pinned_to_a_shop(self):
		from a3_tex.api.reports import run

		# The class signs in as the manager; head office is a different question.
		frappe.set_user("Administrator")
		result = run("Tex Sales Register", {})
		self.assertIsNone(result["filters"].get("branch"),
		                  "Administrator was pinned to one shop")
