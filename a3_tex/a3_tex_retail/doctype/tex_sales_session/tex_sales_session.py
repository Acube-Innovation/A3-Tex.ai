# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""A customer being served on the shop floor, before they reach the counter.

The salesperson on the tablet asks for a name and a mobile number, opens one of
these, and scans or picks what the customer wants. At the till the cashier
calls it up, the lines land in the POS cart, and the bill is an ordinary
`Sales Invoice` built by `api/pos.py`. This document posts nothing and holds no
price the counter is bound by: it is a basket with a name on it, not a second
invoice system.

    Open             the salesperson is still building it
    Sent to Counter  the customer is walking to the till
    At Counter       a cashier has it on screen
    Billed           a submitted Sales Invoice carries it — set by the invoice hook,
                     never by hand, so "billed" always means there is a bill
    Cancelled        the customer left without buying. The reason is kept: "size
                     not available" forty times a month is a buying decision.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, getdate, now_datetime

OPEN = "Open"
SENT = "Sent to Counter"
AT_COUNTER = "At Counter"
BILLED = "Billed"
CANCELLED = "Cancelled"

# Still on the floor or at the till — what "open sessions" means to everybody.
ACTIVE = (OPEN, SENT, AT_COUNTER)
# The salesperson may change the basket. Once a cashier has it on screen, two
# people editing one basket is how a bill ends up different from the bag.
EDITABLE = (OPEN, SENT)

CANCEL_REASONS = (
	"Just browsing",
	"Price",
	"Size not available",
	"Colour or design not available",
	"Will come back later",
	"Bought elsewhere",
	"Other",
)


class TexSalesSession(Document):
	def before_insert(self):
		self.opened_at = self.opened_at or now_datetime()
		self.status = self.status or OPEN
		self.token = next_token(self.branch, getdate(self.opened_at))
		self.match_customer()

	def validate(self):
		if not self.branch:
			frappe.throw(_("This customer is not at any shop. Choose your shop and start again."))

		self.customer_name = " ".join((self.customer_name or "").split())
		if not self.customer_name:
			frappe.throw(_("Ask the customer's name first."), title=_("Name needed"))

		self.mobile_no = check_mobile(self.mobile_no)
		self.summarise()

	# ------------------------------------------------------------------ basket
	def summarise(self):
		"""Keep the list readable without anybody adding up the lines to draw it."""
		for row in self.items:
			row.qty = flt(row.qty, 2)
			row.amount = flt(row.qty) * flt(row.rate)

		self.item_count = len(self.items)
		self.total_qty = sum(flt(row.qty) for row in self.items)
		self.estimated_total = sum(flt(row.amount) for row in self.items)

	def add_line(self, item: dict, qty: float = 1, batch_no: str | None = None,
	             source: str = "Stock", note: str | None = None):
		"""Put a piece in the basket, or one more of a piece already in it.

		A garment scanned twice is two of that garment. Cloth is not merged: two
		cuts of the same fabric are two pieces of work for whoever measures them,
		the same way the counter keeps them apart.
		"""
		qty = flt(qty, 2) or 1
		if qty <= 0:
			frappe.throw(_("How many? It has to be more than nothing."))

		by_metre = item.get("tex_sold_by") == "Metre"
		if not by_metre:
			for row in self.items:
				if row.item_code == item["item_code"] and (row.batch_no or None) == (batch_no or None):
					row.qty = flt(row.qty) + qty
					return row

		return self.append("items", {
			"item_code": item["item_code"],
			"item_name": item.get("item_name"),
			"template": item.get("variant_of"),
			"size": item.get("tex_size"),
			"colour": item.get("tex_colour"),
			"uom": item.get("stock_uom"),
			"sold_by": item.get("tex_sold_by") or "Piece",
			"qty": qty,
			"rate": flt(item.get("rate")),
			"batch_no": batch_no,
			"note": (note or "")[:140] or None,
			"source": source if source in ("Scan", "Stock", "Search") else "Stock",
			"added_at": now_datetime(),
		})

	def line(self, row_name: str):
		for row in self.items:
			if row.name == row_name:
				return row
		frappe.throw(_("That line is no longer in the basket. Pull down to refresh."))

	# --------------------------------------------------------------- customer
	def match_customer(self):
		"""The customer this mobile number already belongs to, if any."""
		from a3_tex.api.customer import mobile_field, normalise

		field = mobile_field()
		number = normalise(self.mobile_no)
		if self.customer or not (field and number):
			return

		found = frappe.db.get_value("Customer", {field: number, "disabled": 0}, "name")
		if found:
			self.customer = found
			self.returning = 1

	def ensure_customer(self) -> str:
		"""A Customer to put the bill in the name of — found, or made now.

		Made at the counter rather than on the floor, so a customer master is
		not left behind for every browser who walked out.
		"""
		from a3_tex.api.customer import mobile_field, normalise
		from a3_tex.utils import parties

		if self.customer and frappe.db.exists("Customer", self.customer):
			return self.customer

		field = mobile_field()
		number = normalise(self.mobile_no)
		found = frappe.db.get_value("Customer", {field: number}, "name") if (field and number) else None
		if not found:
			doc = frappe.new_doc("Customer")
			doc.customer_name = self.customer_name
			doc.customer_type = "Individual"
			doc.customer_group = parties.customer_group()
			doc.territory = parties.territory()
			if field and number:
				doc.set(field, number)
			doc.flags.ignore_permissions = True
			doc.flags.ignore_mandatory = True
			doc.insert(ignore_permissions=True)
			found = doc.name

		self.customer = found
		return found

	# ---------------------------------------------------------------- counter
	def cart(self) -> dict:
		"""What the POS needs to put this basket on its screen."""
		from a3_tex.api.catalogue import _held_by_item, _warehouses

		codes = [row.item_code for row in self.items]
		held = _held_by_item(codes, _warehouses(self.branch)) if codes else {}

		return {
			"sales_session": self.name,
			"token": self.token,
			"salesperson_name": self.salesperson_name,
			"customer": self.customer,
			"customer_name": self.customer_name,
			"mobile_no": self.mobile_no,
			"notes": self.notes,
			"items": [{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"qty": flt(row.qty),
				"rate": flt(row.rate),
				"uom": row.uom,
				"size": row.size,
				"colour": row.colour,
				"by_metre": row.sold_by == "Metre",
				"batch_no": row.batch_no,
				"note": row.note,
				"available": flt(held.get(row.item_code)),
			} for row in self.items],
		}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def next_token(branch: str | None, day) -> int:
	"""The next number for today at this shop: 1, 2, 3 … from opening time.

	A token is what a salesperson says to the customer ("tell the counter 17")
	and what a cashier types to find them, so it is short and restarts daily.
	"""
	if not branch:
		return 1
	row = frappe.db.sql("""
		select ifnull(max(token), 0) from `tabTex Sales Session`
		where branch = %(branch)s and opened_at >= %(day)s and opened_at < %(next)s
		for update
	""", {"branch": branch, "day": day, "next": add_days(day, 1)})
	return cint(row[0][0] if row else 0) + 1


def check_mobile(mobile: str | None) -> str:
	"""Ten digits, or a message the salesperson can read to the customer."""
	from a3_tex.api.customer import normalise

	number = normalise(mobile)
	if not number:
		frappe.throw(_("Ask for the customer's mobile number. It is how the counter "
		               "finds them, and how the shop reaches them later."),
		             title=_("Mobile number needed"))
	if len(number) < 10:
		frappe.throw(_("{0} is only {1} digits. A mobile number has ten.").format(
			number, len(number)), title=_("Check the number"))
	return number


# ---------------------------------------------------------------------------
# Hooks on Sales Invoice
# ---------------------------------------------------------------------------
def on_invoice_submit(doc, method=None):
	"""A bill that came from the floor closes the floor session it came from."""
	name = doc.get("tex_sales_session")
	if not name or doc.get("is_return") or not frappe.db.exists("Tex Sales Session", name):
		return

	frappe.db.set_value("Tex Sales Session", name, {
		"status": BILLED,
		"sales_invoice": doc.name,
		"billed_amount": flt(doc.get("rounded_total")) or flt(doc.grand_total),
		"closed_at": now_datetime(),
		"counter": doc.get("tex_counter"),
		"pos_opening_entry": doc.get("tex_pos_opening_entry"),
	})


def on_invoice_cancel(doc, method=None):
	"""A cancelled bill puts the customer back in the counter's list, not in the bin."""
	name = doc.get("tex_sales_session")
	if not name or doc.get("is_return"):
		return
	if frappe.db.get_value("Tex Sales Session", name, "sales_invoice") != doc.name:
		return

	frappe.db.set_value("Tex Sales Session", name, {
		"status": SENT,
		"sales_invoice": None,
		"billed_amount": 0,
		"closed_at": None,
	})
