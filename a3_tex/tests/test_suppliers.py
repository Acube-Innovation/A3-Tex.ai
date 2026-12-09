# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The suppliers screen: a list you open, an account you read, a sheet you save."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from a3_tex.tests import fixtures


class SuppliersBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		cls.buyer = cls.shop["manager"]["user"]
		cls.supplier = fixtures.ensure_supplier()
		fixtures.ensure_style()

		from a3_tex.setup import tax

		tax.run(company=cls.shop["company"])
		frappe.db.commit()

	def setUp(self):
		super().setUp()
		frappe.set_user(self.buyer)
		self.addCleanup(frappe.set_user, "Administrator")

	def a_submitted_bill(self, rate: float = 420) -> str:
		"""A real Purchase Invoice for this supplier, stamped with the branch."""
		frappe.db.set_single_value("A3 Tex Settings", "purchase_flow", "Invoice with Stock")
		self.addCleanup(frappe.db.set_single_value, "A3 Tex Settings", "purchase_flow",
		                "Order, Receipt then Invoice")
		from a3_tex.api.purchase import save_purchase, submit_purchase

		bill = save_purchase({"supplier": self.supplier, "bill_no": "TEST/1",
		                      "rows": [{"template": fixtures.STYLE, "colour": "Maroon",
		                                "rate": rate, "mrp": 999, "selling_rate": 999,
		                                "run": {"S": 2, "M": 3}}]})
		submit_purchase("Purchase Invoice", bill["name"], print_labels=0)
		self.addCleanup(self._cancel, bill["name"])
		return bill["name"]

	def _cancel(self, name):
		if frappe.db.exists("Purchase Invoice", name):
			doc = frappe.get_doc("Purchase Invoice", name)
			if doc.docstatus == 1:
				doc.flags.ignore_permissions = True
				doc.cancel()


class TestTheList(SuppliersBase):
	def test_it_opens_with_suppliers_on_it(self):
		from a3_tex.api.suppliers import list_suppliers

		data = list_suppliers()
		self.assertGreater(data["total"], 0)
		self.assertTrue(any(r["name"] == self.supplier for r in data["rows"]))

	def test_search_narrows_it(self):
		from a3_tex.api.suppliers import list_suppliers

		name = frappe.db.get_value("Supplier", self.supplier, "supplier_name")
		found = list_suppliers(query=name)
		self.assertTrue(any(r["name"] == self.supplier for r in found["rows"]))

	def test_a_row_carries_its_pending_balance(self):
		from a3_tex.api.suppliers import list_suppliers

		self.a_submitted_bill()
		row = next(r for r in list_suppliers(query=self.supplier)["rows"]
		           if r["name"] == self.supplier)
		self.assertGreater(row["pending"], 0)

	def test_it_pages(self):
		from a3_tex.api.suppliers import list_suppliers

		page = list_suppliers(page=1, page_size=1)
		self.assertLessEqual(len(page["rows"]), 1)
		self.assertEqual(page["pages"], max(1, -(-page["total"] // 1)))


class TestTheAccount(SuppliersBase):
	def test_the_cards_add_up(self):
		"""Total = paid + pending + returned, per this shop."""
		from a3_tex.api.suppliers import summary

		self.a_submitted_bill()
		s = summary(self.supplier)
		self.assertGreater(s["total"], 0)
		self.assertAlmostEqual(s["total"], s["paid"] + s["pending"] + s["returned"],
		                       places=2)

	def test_a_fresh_supplier_owes_nothing(self):
		from a3_tex.api.suppliers import summary

		s = summary(self.supplier)
		self.assertEqual(s["total"], 0)
		self.assertEqual(s["pending"], 0)
		self.assertEqual(s["paid"], 0)

	def test_the_bills_list_shows_the_document(self):
		from a3_tex.api.suppliers import supplier_bills

		bill = self.a_submitted_bill()
		rows = supplier_bills(self.supplier)["rows"]
		self.assertIn(bill, [r["name"] for r in rows])
		self.assertEqual(rows[0]["kind"], "Bill")


class TestTheDownload(SuppliersBase):
	def test_export_streams_a_spreadsheet(self):
		from a3_tex.api.suppliers import export_bills

		self.a_submitted_bill()
		frappe.response.clear()
		export_bills(self.supplier)
		self.assertTrue(frappe.response.get("filename", "").endswith(".xlsx"))
		content = frappe.response.get("filecontent")
		self.assertTrue(content and content[:2] == b"PK", "not a real xlsx")
		self.addCleanup(frappe.response.clear)


class TestScopedToTheShop(SuppliersBase):
	def test_the_account_is_this_branch_only(self):
		"""Rule 5: a supplier is shared, but a balance belongs to a branch."""
		from a3_tex.api.suppliers import summary

		if not frappe.get_meta("Purchase Invoice").has_field("branch"):
			self.skipTest("no branch dimension")

		self.a_submitted_bill()
		mine = summary(self.supplier)["total"]
		everywhere = flt(frappe.db.sql(
			"select sum(grand_total) from `tabPurchase Invoice` "
			"where supplier=%s and docstatus=1 and ifnull(is_return,0)=0",
			self.supplier)[0][0])
		self.assertLessEqual(mine, everywhere)
