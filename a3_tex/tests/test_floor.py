# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The floor app: a salesperson's tablet, and the counter it hands customers to."""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import flt

from a3_tex.tests import fixtures
from a3_tex.tests.test_pos import PosBase


def as_user(user: str):
	"""Switch user, and forget the employee `_me()` cached for the last one."""
	frappe.set_user(user)
	forget_employee()


def forget_employee():
	"""`current_employee` caches on `frappe.local` for the request; a test is one long request."""
	if hasattr(frappe.local, "a3_tex_employee"):
		del frappe.local.a3_tex_employee


def on_the_floor(user: str, branch: str = fixtures.BRANCH):
	from a3_tex.api.floor import choose_branch

	as_user(user)
	choose_branch(branch)


def start_session(name: str = "Floor Customer", mobile: str = "9811100001", **extra) -> dict:
	from a3_tex.api.floor import start

	result = start({"customer_name": name, "mobile_no": mobile, **extra})
	if "session" not in result:
		raise AssertionError(f"expected a new session, got {result}")
	return result["session"]


class FloorBase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.shop = fixtures.setup()
		cls.seller = cls.shop["seller"]["user"]
		cls.seller_2 = cls.shop["seller_2"]["user"]
		cls.manager = cls.shop["manager"]["user"]
		cls.cashier = cls.shop["cashier"]["user"]
		cls.shelf = cls.shop["warehouses"]["selling"]

	def setUp(self):
		super().setUp()
		self.addCleanup(as_user, "Administrator")
		on_the_floor(self.seller)

	def start(self, name="Floor Customer", mobile="9811100001", **extra):
		return start_session(name, mobile, **extra)

	def stocked(self, size="M", colour="Maroon", qty=10, price=900) -> str:
		from erpnext.controllers.item_variant import get_variant

		code = get_variant(fixtures.STYLE, args={"Tex Size": size, "Tex Colour": colour})
		user = frappe.session.user
		as_user("Administrator")
		fixtures.receive_stock(code, qty, self.shelf, rate=400)
		fixtures.set_price(code, price)
		as_user(user)
		return code


# ---------------------------------------------------------------------------
class TestChoosingTheShop(FloorBase):
	def test_nothing_works_until_a_shop_is_chosen(self):
		from a3_tex.api.floor import ShopNotChosen, forget_shop, list_sessions

		forget_shop()
		with self.assertRaises(ShopNotChosen):
			list_sessions()

	def test_a_shop_the_account_does_not_work_at_is_refused(self):
		from a3_tex.api.floor import choose_branch

		if not frappe.db.exists("Branch", "Floor Elsewhere"):
			frappe.get_doc({"doctype": "Branch", "branch": "Floor Elsewhere"}).insert(ignore_permissions=True)
		with self.assertRaises(frappe.PermissionError):
			choose_branch("Floor Elsewhere")

	def test_the_choice_belongs_to_this_login_and_is_forgotten_at_sign_out(self):
		from a3_tex.api.floor import chosen_branch, forget_shop

		self.assertEqual(chosen_branch(), fixtures.BRANCH)
		forget_shop()
		self.assertIsNone(chosen_branch())

	def test_the_picker_offers_the_home_shop_first(self):
		from a3_tex.api.floor import shops

		offered = shops()
		self.assertEqual(offered["shops"][0]["branch"], fixtures.BRANCH)
		self.assertTrue(offered["shops"][0]["is_home"])

	def test_the_counter_alone_cannot_open_the_floor(self):
		"""A purchase officer has an A3-Tex role but no business on the floor."""
		from a3_tex.api.floor import choose_branch

		user = "tex-buyer-floor@example.com"
		as_user("Administrator")
		fixtures.ensure_staff(user, "Test Buyer", fixtures.BRANCH, "Tex Purchase Officer")
		as_user(user)
		with self.assertRaises(frappe.PermissionError):
			choose_branch(fixtures.BRANCH)


class TestACustomerArrives(FloorBase):
	def test_a_session_records_who_served_and_the_sales_person_to_credit(self):
		session = self.start(mobile="9811100002")
		doc = frappe.get_doc("Tex Sales Session", session["name"])
		self.assertEqual(doc.salesperson, self.shop["seller"]["employee"])
		self.assertEqual(doc.sales_person,
		                 frappe.db.get_value("Sales Person", {"employee": doc.salesperson}, "name"))
		self.assertEqual(doc.branch, fixtures.BRANCH)
		self.assertEqual(doc.status, "Open")

	def test_the_same_number_on_the_floor_is_offered_back_not_doubled(self):
		from a3_tex.api.floor import start

		first = self.start(mobile="9811100003")
		again = start({"customer_name": "Same Person", "mobile_no": "98111 00003"})
		self.assertEqual(again["existing"]["name"], first["name"])

		anyway = start({"customer_name": "Same Person", "mobile_no": "9811100003", "anyway": 1})
		self.assertNotEqual(anyway["session"]["name"], first["name"])

	def test_a_returning_customer_is_recognised_from_this_shops_bills(self):
		from a3_tex.api.customer import mobile_field
		from a3_tex.api.floor import recognise

		customer = fixtures.ensure_customer("Floor Known Face")
		frappe.db.set_value("Customer", customer, mobile_field(), "9811100004")
		known = recognise("9811100004")
		self.assertEqual(known["customer"], customer)
		self.assertIn("visits", known)
		self.assertIsNone(recognise("9811199999"))


class TestTheBasket(FloorBase):
	def test_a_scanned_garment_goes_straight_in(self):
		from a3_tex.api.floor import scan

		code = self.stocked(size="S", colour="Navy Blue")
		session = self.start(mobile="9811100010")
		result = scan(session["name"], code)
		self.assertEqual(result["kind"], "added")
		self.assertEqual(result["session"]["items"][0]["item_code"], code)
		self.assertEqual(flt(result["session"]["items"][0]["rate"]), 900)

		again = scan(session["name"], code)
		self.assertEqual(flt(again["session"]["items"][0]["qty"]), 2)

	def test_a_style_asks_for_the_size(self):
		from a3_tex.api.floor import scan

		session = self.start(mobile="9811100011")
		result = scan(session["name"], fixtures.STYLE)
		self.assertEqual(result["kind"], "style")
		self.assertTrue(result["grid"]["cells"])

	def test_cloth_asks_for_metres(self):
		from a3_tex.api.floor import scan

		session = self.start(mobile="9811100012")
		self.assertEqual(scan(session["name"], fixtures.FABRIC)["kind"], "measure")

	def test_an_unknown_tag_says_so(self):
		from a3_tex.api.floor import scan

		session = self.start(mobile="9811100013")
		self.assertEqual(scan(session["name"], "NO-SUCH-TAG-42")["kind"], "none")

	def test_a_size_run_goes_in_at_once(self):
		from a3_tex.api.floor import add

		m = self.stocked(size="M", colour="Navy Blue")
		l_ = self.stocked(size="L", colour="Navy Blue")
		session = self.start(mobile="9811100014")
		result = add(session["name"], [{"item_code": m, "qty": 2}, {"item_code": l_, "qty": 1}])
		self.assertEqual(sorted((row["item_code"], row["qty"]) for row in result["items"]),
		                 sorted([(m, 2.0), (l_, 1.0)]))

	def test_a_style_itself_cannot_go_in(self):
		from a3_tex.api.floor import add

		session = self.start(mobile="9811100015")
		with self.assertRaisesRegex(frappe.ValidationError, "size and colour"):
			add(session["name"], [{"item_code": fixtures.STYLE, "qty": 1}])

	def test_a_dye_lot_must_belong_to_the_cloth(self):
		"""A lot names one fabric. Another fabric's lot on this line would send
		the counter to the wrong roll."""
		from a3_tex.api.floor import add

		lot = frappe.db.get_value("Batch", {"item": ["!=", fixtures.FABRIC]}, "name")
		if not lot:
			self.skipTest("no lot of another item on this site")
		session = self.start(mobile="9811100016")
		with self.assertRaisesRegex(frappe.ValidationError, "Dye lot"):
			add(session["name"], [{"item_code": fixtures.FABRIC, "qty": 2, "batch_no": lot}])

	def test_pieces_are_whole_and_nought_takes_a_line_out(self):
		from a3_tex.api.floor import add, set_line

		code = self.stocked(size="S", colour="Maroon")
		session = add(self.start(mobile="9811100017")["name"], [{"item_code": code, "qty": 1}])
		row = session["items"][0]["name"]

		with self.assertRaisesRegex(frappe.ValidationError, "whole number"):
			set_line(session["name"], row, qty=1.5)
		self.assertEqual(set_line(session["name"], row, qty=3)["items"][0]["qty"], 3)
		self.assertEqual(set_line(session["name"], row, qty=0)["items"], [])

	def test_the_list_answers_with_the_four_keys_even_when_empty(self):
		from a3_tex.api.floor import list_sessions

		for view in ("active", "billed", "lost", "all"):
			with self.subTest(view=view):
				answer = list_sessions(view=view, query="nobody-is-called-this")
				self.assertEqual(set(answer), {"rows", "total", "page", "pages"})
				self.assertEqual(answer["total"], 0)
				self.assertEqual(answer["pages"], 1)


class TestWhoMayChangeIt(FloorBase):
	def test_another_salesperson_may_look_but_not_change(self):
		from a3_tex.api.floor import get, update

		session = self.start(mobile="9811100020")
		on_the_floor(self.seller_2)
		self.assertFalse(get(session["name"])["can_edit"])
		with self.assertRaisesRegex(frappe.ValidationError, "Only they or a manager"):
			update(session["name"], {"notes": "mine now"})

	def test_a_manager_may_change_anybodys(self):
		from a3_tex.api.floor import update

		session = self.start(mobile="9811100021")
		on_the_floor(self.manager)
		self.assertEqual(update(session["name"], {"notes": "Bring the green one"})["notes"],
		                 "Bring the green one")

	def test_another_shops_session_is_refused_by_name(self):
		from a3_tex.api.floor import get

		if not frappe.db.exists("Branch", "Floor Elsewhere"):
			frappe.get_doc({"doctype": "Branch", "branch": "Floor Elsewhere"}).insert(ignore_permissions=True)
		as_user("Administrator")
		elsewhere = frappe.get_doc({"doctype": "Tex Sales Session", "branch": "Floor Elsewhere",
		                            "customer_name": "Far Away", "mobile_no": "9811100022"})
		elsewhere.insert(ignore_permissions=True)

		on_the_floor(self.seller)
		with self.assertRaises(frappe.PermissionError):
			get(elsewhere.name)


class TestComingAndGoing(FloorBase):
	def test_an_empty_basket_cannot_be_sent(self):
		from a3_tex.api.floor import send_to_counter

		with self.assertRaisesRegex(frappe.ValidationError, "empty"):
			send_to_counter(self.start(mobile="9811100030")["name"])

	def test_sending_gives_the_counter_three_ways_to_find_it(self):
		from a3_tex.api.floor import add, send_to_counter

		code = self.stocked(size="L", colour="Maroon")
		name = add(self.start(mobile="9811100031")["name"], [{"item_code": code, "qty": 1}])["name"]
		sent = send_to_counter(name)
		self.assertEqual(sent["session"]["status"], "Sent to Counter")
		self.assertTrue(sent["handoff"]["token"])
		self.assertIn("<svg", sent["handoff"]["qr_svg"])
		self.assertTrue(sent["handoff"]["barcode"].startswith("data:image/"))

	def test_a_customer_who_left_needs_a_reason_and_can_come_back(self):
		from a3_tex.api.floor import cancel, reopen

		name = self.start(mobile="9811100032")["name"]
		with self.assertRaisesRegex(frappe.ValidationError, "why the customer left"):
			cancel(name, reason="")
		closed = cancel(name, reason="Size not available", note="Wanted 3XL")
		self.assertEqual((closed["status"], closed["cancel_reason"]), ("Cancelled", "Size not available"))
		self.assertEqual(reopen(name)["status"], "Open")

	def test_a_session_started_by_mistake_can_be_deleted(self):
		from a3_tex.api.floor import delete

		name = self.start(mobile="9811100033")["name"]
		delete(name)
		self.assertFalse(frappe.db.exists("Tex Sales Session", name))


# ---------------------------------------------------------------------------
class TestAtTheCounter(PosBase):
	"""The handoff: the counter takes the floor's basket and bills it."""

	def floor_basket(self, mobile: str) -> tuple[str, str]:
		from a3_tex.api.floor import add, send_to_counter

		code = self.kurta(size="M", colour="Navy Blue", qty=10, price=900)
		on_the_floor(self.shop["seller"]["user"])
		name = add(start_session(mobile=mobile)["name"], [{"item_code": code, "qty": 2}])["name"]
		send_to_counter(name)
		as_user(self.cashier)
		return name, code

	def setUp(self):
		super().setUp()
		forget_employee()

	def test_the_counter_sees_who_is_walking_up(self):
		from a3_tex.api.pos import floor_sessions

		name, _code = self.floor_basket("9822200001")
		listed = {row.name: row for row in floor_sessions()}
		self.assertIn(name, listed)
		self.assertEqual(listed[name].status, "Sent to Counter")

	def test_taking_it_puts_the_basket_on_this_till_in_the_customers_name(self):
		from a3_tex.api.pos import take_floor_session

		name, code = self.floor_basket("9822200002")
		cart = take_floor_session(name)

		self.assertEqual([(row["item_code"], row["qty"]) for row in cart["items"]], [(code, 2.0)])
		self.assertTrue(cart["customer"], "the bill is in the customer's name, made from their number")
		doc = frappe.get_doc("Tex Sales Session", name)
		self.assertEqual(doc.status, "At Counter")
		self.assertEqual(doc.pos_opening_entry, self.session)

	def test_the_floor_cannot_change_a_basket_the_till_has(self):
		from a3_tex.api.floor import update
		from a3_tex.api.pos import take_floor_session

		name, _code = self.floor_basket("9822200003")
		take_floor_session(name)
		on_the_floor(self.shop["seller"]["user"])
		with self.assertRaisesRegex(frappe.ValidationError, "on the till"):
			update(name, {"notes": "one more"})

	def test_putting_it_back_returns_it_to_the_list(self):
		from a3_tex.api.pos import release_floor_session, take_floor_session

		name, _code = self.floor_basket("9822200004")
		take_floor_session(name)
		self.assertEqual(release_floor_session(name)["status"], "Sent to Counter")

	def test_the_bill_closes_the_session_and_credits_the_salesperson(self):
		from a3_tex.api.pos import take_floor_session

		name, _code = self.floor_basket("9822200005")
		cart = take_floor_session(name)
		items = [{"item_code": row["item_code"], "qty": row["qty"], "rate": row["rate"]}
		         for row in cart["items"]]

		result = self.ring_up(items, customer=cart["customer"], sales_session=name)

		session = frappe.get_doc("Tex Sales Session", name)
		self.assertEqual(session.status, "Billed")
		self.assertEqual(session.sales_invoice, result["invoice"])

		invoice = frappe.get_doc("Sales Invoice", result["invoice"])
		self.assertEqual(invoice.tex_sales_session, name)
		seller_sp = frappe.db.get_value("Sales Person", {"employee": self.shop["seller"]["employee"]}, "name")
		self.assertEqual([row.sales_person for row in invoice.sales_team], [seller_sp],
		                 "the floor salesperson, not the cashier, is credited with the sale")

	def test_a_billed_session_cannot_be_billed_twice(self):
		from a3_tex.api.pos import take_floor_session

		name, _code = self.floor_basket("9822200006")
		cart = take_floor_session(name)
		items = [{"item_code": row["item_code"], "qty": row["qty"], "rate": row["rate"]}
		         for row in cart["items"]]
		self.ring_up(items, customer=cart["customer"], sales_session=name)

		with self.assertRaisesRegex(frappe.ValidationError, "already billed"):
			self.ring_up(items, customer=cart["customer"], sales_session=name)

	def test_cancelling_the_bill_puts_the_customer_back_in_the_list(self):
		from a3_tex.api.pos import take_floor_session

		name, _code = self.floor_basket("9822200007")
		cart = take_floor_session(name)
		items = [{"item_code": row["item_code"], "qty": row["qty"], "rate": row["rate"]}
		         for row in cart["items"]]
		result = self.ring_up(items, customer=cart["customer"], sales_session=name)

		as_user("Administrator")
		frappe.get_doc("Sales Invoice", result["invoice"]).cancel()
		self.assertEqual(frappe.db.get_value("Tex Sales Session", name, "status"), "Sent to Counter")
