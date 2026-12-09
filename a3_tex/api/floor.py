# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The floor: salespeople on tablets, serving a customer before the counter.

/texmobile is a second front door onto the same shop. A salesperson signs in,
says which shop they are standing in, and opens a `Tex Sales Session` for every
customer they serve — a name, a mobile number, and whatever gets scanned off a
hang tag or picked from the stock on the tablet. At the till the cashier calls
the session up and the basket lands in the POS cart. The bill is still the
counter's ordinary Sales Invoice; nothing here prices, taxes or posts.

**The shop is chosen once, and never named again.** Rule 5 says nothing accepts
a branch from the caller. The floor needs one choice — a salesperson may cover
two shops — so it is made exactly once, after sign-in, from the shops this
account may work at: the employee's own, any `Branch` user permission, or every
shop for head office. `choose_branch` checks it, and the server keeps it against
the login session. Every other endpoint reads it from there, which is the same
bargain `open_session` strikes for a till.
"""

import io

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from a3_tex.a3_tex_retail.doctype.tex_sales_session.tex_sales_session import (
	ACTIVE,
	AT_COUNTER,
	BILLED,
	CANCEL_REASONS,
	CANCELLED,
	EDITABLE,
	OPEN,
	SENT,
)
from a3_tex.api import has_role, parse_payload, require_permission, require_role
from a3_tex.api.staff import MANAGER_ROLES, _me

# Who works the floor. A cashier often walks a customer round the racks too.
FLOOR_ROLES = ("Tex Salesperson", "Tex Branch Manager", "Tex Cashier")

# A shop choice lasts the working day, and dies with the login it was made in.
SHOP_TTL_SECONDS = 16 * 3600

# The prefix every session's name — and so its QR and barcode — starts with.
SESSION_PREFIX = "TEX-SS-"

LIST_VIEWS = {
	"active": ACTIVE,
	"billed": (BILLED,),
	"lost": (CANCELLED,),
	"all": None,
}

LIST_FIELDS = [
	"name", "token", "status", "customer_name", "mobile_no", "customer", "returning",
	"salesperson", "salesperson_name", "item_count", "total_qty", "estimated_total",
	"opened_at", "sent_at", "picked_at", "closed_at", "picked_by_name", "counter",
	"sales_invoice", "billed_amount", "cancel_reason", "notes", "modified",
]


class ShopNotChosen(frappe.ValidationError):
	"""Signed in, but not yet standing in a shop. The tablet goes to the picker."""

	http_status_code = 412


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------
def _floor() -> frappe._dict:
	"""`_me()`, a floor role, and the shop chosen at sign-in. Every endpoint below."""
	employee = _me()
	require_role(*FLOOR_ROLES)

	branch = chosen_branch(employee)
	if not branch:
		frappe.throw(_("Choose the shop you are working in today."), ShopNotChosen,
		             title=_("Which shop?"))
	return frappe._dict(employee=employee, branch=branch)


def _floor_session(name: str, edit: bool = False):
	"""The floor's per-document gate: this shop's session, by name, or a refusal."""
	floor = _floor()

	if not name or not frappe.db.exists("Tex Sales Session", name):
		frappe.throw(_("That customer's session is gone — someone may have deleted it."),
		             frappe.DoesNotExistError)

	doc = frappe.get_doc("Tex Sales Session", name)
	if doc.branch != floor.branch:
		frappe.throw(_("That customer is being served at {0}, not {1}.").format(
			doc.branch, floor.branch), frappe.PermissionError)

	if edit:
		reason = _locked(doc, floor)
		if reason:
			frappe.throw(reason, title=_("Cannot change this one"))
	return floor, doc


def _locked(doc, floor) -> str | None:
	"""Why this salesperson may not change this basket right now, in their words."""
	if doc.status == AT_COUNTER:
		return _("{0} has this on the till at {1}. Anything else, add it there.").format(
			doc.picked_by_name or _("The cashier"), _counter_code(doc.counter) or _("the counter"))
	if doc.status == BILLED:
		return _("This was billed on {0}. It cannot change now.").format(doc.sales_invoice)
	if doc.status == CANCELLED:
		return _("This customer left without buying. Reopen it to carry on.")
	if not _is_mine(doc, floor) and not _is_manager():
		return _("This is {0}'s customer. Only they or a manager can change it.").format(
			doc.salesperson_name or _("another salesperson"))
	return None


def _is_mine(doc, floor) -> bool:
	return bool(doc.salesperson) and doc.salesperson == floor.employee.name


def _is_manager() -> bool:
	return has_role(*MANAGER_ROLES)


# ---------------------------------------------------------------------------
# Which shop
# ---------------------------------------------------------------------------
def floor_staff():
	"""The employee behind a genuine floor login, or None. The page guard."""
	from a3_tex.api.staff import portal_employee

	employee = portal_employee()
	if not employee:
		return None
	if not set(FLOOR_ROLES) & set(frappe.get_roles()):
		return None
	return employee


def floor_branches(employee) -> list[str]:
	"""Every A3-Tex shop this account may stand in, home first."""
	from a3_tex.utils.permissions import get_permitted_branches

	active = frappe.get_all("Tex Branch Profile", filters={"is_active": 1},
	                        pluck="branch", order_by="branch asc")
	permitted = get_permitted_branches()
	if permitted:
		allowed = [b for b in active if b in set(permitted) | {employee.branch}]
	else:
		allowed = list(active)

	home = employee.branch
	return sorted(allowed, key=lambda b: (b != home, b))


def _shop_key() -> str:
	return f"a3_tex:floor_shop:{frappe.session.user}:{frappe.session.sid}"


def chosen_branch(employee=None) -> str | None:
	"""The shop picked after sign-in — re-checked, in case access went since."""
	branch = frappe.cache().get_value(_shop_key())
	if not branch:
		return None
	employee = employee or _me()
	if branch not in floor_branches(employee):
		forget_shop()
		return None
	return branch


def forget_shop():
	"""Called on sign-out, so the next person on the tablet chooses afresh."""
	frappe.cache().delete_value(_shop_key())


@frappe.whitelist()
def shops() -> dict:
	"""The shops on offer at sign-in, with what is waiting in each."""
	employee = _me()
	require_role(*FLOOR_ROLES)

	names = floor_branches(employee)
	waiting = {}
	if names:
		for row in frappe.get_all(
			"Tex Sales Session",
			filters={"branch": ["in", names], "status": ["in", list(ACTIVE)]},
			fields=["branch", "count(name) as n"], group_by="branch",
		):
			waiting[row.branch] = cint(row.n)

	profiles = {row.branch: row for row in frappe.get_all(
		"Tex Branch Profile", filters={"branch": ["in", names or [""]]},
		fields=["branch", "branch_code", "is_head_office"])}

	return {
		"chosen": chosen_branch(employee),
		"home": employee.branch,
		"shops": [{
			"branch": name,
			"code": (profiles.get(name) or {}).get("branch_code"),
			"is_home": name == employee.branch,
			"waiting": waiting.get(name, 0),
		} for name in names],
	}


@frappe.whitelist()
def choose_branch(branch: str) -> dict:
	"""The one call that names a shop — checked against this account first."""
	employee = _me()
	require_role(*FLOOR_ROLES)

	if branch not in floor_branches(employee):
		frappe.throw(_("You are not set up to work at {0}. Ask your manager to add you.").format(
			branch), frappe.PermissionError)

	frappe.cache().set_value(_shop_key(), branch, expires_in_sec=SHOP_TTL_SECONDS)
	return {"branch": branch, "next": "/texmobile/home"}


@frappe.whitelist()
def whoami() -> dict:
	"""Who is holding the tablet, and where. The shop may not be chosen yet."""
	employee = _me()
	require_role(*FLOOR_ROLES)

	from a3_tex.utils.branch import get_branch_code

	branch = chosen_branch(employee)
	held = set(frappe.get_roles())
	return {
		"user": frappe.session.user,
		"employee": employee.name,
		"employee_name": employee.employee_name,
		"designation": employee.designation,
		"home": employee.branch,
		"branch": branch,
		"branch_code": get_branch_code(branch) if branch else None,
		"shop_count": len(floor_branches(employee)),
		"is_manager": bool(set(MANAGER_ROLES) & held),
		"can_bill": bool({"Tex Cashier", *MANAGER_ROLES} & held),
	}


# ---------------------------------------------------------------------------
# The floor at a glance
# ---------------------------------------------------------------------------
@frappe.whitelist()
def bootstrap() -> dict:
	"""Everything the tablet needs before it draws anything."""
	floor = _floor()
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import shows_item_images
	from a3_tex.api.catalogue import masters

	m = masters()
	return {
		"me": whoami(),
		"masters": {"item_groups": m["item_groups"], "colours": m["colours"],
		            "kinds": ["Garment", "Fabric", "Made-up", "Accessory"]},
		"cancel_reasons": list(CANCEL_REASONS),
		"show_images": shows_item_images(),
		"company": _company_name(),
		"branch": floor.branch,
	}


@frappe.whitelist()
def today() -> dict:
	"""Today's numbers for this salesperson and the whole floor, and who is leading."""
	floor = _floor()
	day = nowdate()

	rows = frappe.get_all(
		"Tex Sales Session",
		filters={"branch": floor.branch, "opened_at": [">=", day]},
		fields=["salesperson", "salesperson_name", "status", "billed_amount", "estimated_total"],
		limit=0,
	)

	def figures(subset):
		billed = [row for row in subset if row.status == BILLED]
		served = len(subset)
		return {
			"served": served,
			"billed": len(billed),
			"lost": len([row for row in subset if row.status == CANCELLED]),
			"open": len([row for row in subset if row.status in ACTIVE]),
			"value": sum(flt(row.billed_amount) for row in billed),
			"conversion": round(len(billed) * 100.0 / served) if served else 0,
		}

	board = {}
	for row in rows:
		key = row.salesperson or row.salesperson_name or "—"
		board.setdefault(key, {"name": row.salesperson_name or key, "rows": []})["rows"].append(row)

	leaders = sorted(
		({"name": entry["name"], "is_me": key == floor.employee.name, **figures(entry["rows"])}
		 for key, entry in board.items()),
		key=lambda r: (-r["value"], -r["billed"], -r["served"]),
	)

	waiting = frappe.db.count("Tex Sales Session",
	                          {"branch": floor.branch, "status": ["in", list(ACTIVE)]})

	return {
		"day": day,
		"mine": figures([row for row in rows if row.salesperson == floor.employee.name]),
		"shop": figures(rows),
		"board": leaders,
		"waiting": waiting,
	}


@frappe.whitelist()
def list_sessions(view: str = "active", mine: int = 0, query: str = "", day: str = "",
                  page: int = 1, page_size: int = 24) -> dict:
	"""This shop's floor customers, a page at a time — the same four keys as every list."""
	floor = _floor()

	page = max(1, cint(page) or 1)
	page_size = max(1, min(cint(page_size) or 24, 60))

	filters = {"branch": floor.branch}
	statuses = LIST_VIEWS.get(view, ACTIVE)
	if statuses:
		filters["status"] = ["in", list(statuses)]
	if cint(mine):
		filters["salesperson"] = floor.employee.name
	if day:
		start = getdate(day)
		filters["opened_at"] = ["between", [f"{start} 00:00:00", f"{add_days(start, 1)} 00:00:00"]]

	or_filters = None
	query = (query or "").strip()
	if query:
		like = ["like", f"%{query}%"]
		or_filters = {"customer_name": like, "mobile_no": like}
		if query.lstrip("#").isdigit() and len(query.lstrip("#")) <= 4:
			or_filters["token"] = cint(query.lstrip("#"))

	total = len(frappe.get_all("Tex Sales Session", filters=filters, or_filters=or_filters,
	                           pluck="name", limit=0))
	rows = frappe.get_all(
		"Tex Sales Session", filters=filters, or_filters=or_filters, fields=LIST_FIELDS,
		order_by="modified desc",
		limit_start=(page - 1) * page_size, limit_page_length=page_size,
	)

	manager = _is_manager()
	for row in rows:
		row["is_mine"] = row.salesperson == floor.employee.name
		row["can_edit"] = row.status in EDITABLE and (row["is_mine"] or manager)
		row["counter_code"] = _counter_code(row.counter)

	return {
		"rows": rows,
		"total": total,
		"page": page,
		"pages": max(1, -(-total // page_size)),
	}


# ---------------------------------------------------------------------------
# A customer arrives
# ---------------------------------------------------------------------------
@frappe.whitelist()
def recognise(mobile_no: str) -> dict | None:
	"""'Have we seen you before?' — answered from this shop's own bills (rule 5)."""
	floor = _floor()
	require_permission("Customer", "read")
	return _recognise(mobile_no, floor.branch)


def _recognise(mobile_no: str | None, branch: str) -> dict | None:
	from a3_tex.api.customer import mobile_field, normalise

	field = mobile_field()
	number = normalise(mobile_no)
	if not (field and number) or len(number) < 10:
		return None

	customer = frappe.db.get_value("Customer", {field: number, "disabled": 0},
	                               ["name", "customer_name"], as_dict=True)

	floor_visits = frappe.db.count("Tex Sales Session", {"branch": branch, "mobile_no": number})
	if not customer:
		return {"customer": None, "mobile_no": number, "floor_visits": floor_visits} \
			if floor_visits else None

	scope = {"customer": customer.name, "docstatus": 1}
	if frappe.get_meta("Sales Invoice").has_field("branch"):
		scope["branch"] = branch

	last = frappe.get_all("Sales Invoice", filters=dict(scope, is_return=0),
	                      fields=["name", "posting_date", "grand_total"],
	                      order_by="posting_date desc, creation desc", limit=1)
	last_items = []
	if last:
		last_items = list(dict.fromkeys(frappe.get_all(
			"Sales Invoice Item", filters={"parent": last[0].name, "parenttype": "Sales Invoice"},
			pluck="item_name", order_by="idx asc", limit=6)))[:3]

	return {
		"customer": customer.name,
		"customer_name": customer.customer_name,
		"mobile_no": number,
		"visits": frappe.db.count("Sales Invoice", dict(scope, is_return=0)),
		"spent": sum(flt(v) for v in frappe.get_all("Sales Invoice", filters=scope,
		                                             pluck="grand_total")),
		"last_visit": str(last[0].posting_date) if last else None,
		"last_items": last_items,
		"floor_visits": floor_visits,
	}


@frappe.whitelist()
def start(payload) -> dict:
	"""Open a session for the customer in front of the salesperson.

	If the same number already has a basket open at this shop, that one is
	offered back instead of a second — the commonest duplicate on a shop floor
	is a customer who wandered off and came back to a different salesperson.
	"""
	floor = _floor()
	require_permission("Tex Sales Session", "create")
	data = parse_payload(payload)

	from a3_tex.a3_tex_retail.doctype.tex_sales_session.tex_sales_session import check_mobile

	number = check_mobile(data.get("mobile_no"))
	if not cint(data.get("anyway")):
		existing = frappe.get_all(
			"Tex Sales Session",
			filters={"branch": floor.branch, "mobile_no": number, "status": ["in", list(ACTIVE)]},
			fields=["name", "token", "salesperson_name", "status", "item_count", "opened_at"],
			order_by="modified desc", limit=1)
		if existing:
			return {"existing": existing[0]}

	doc = frappe.new_doc("Tex Sales Session")
	doc.branch = floor.branch
	doc.customer_name = data.get("customer_name")
	doc.mobile_no = number
	doc.notes = (data.get("notes") or "").strip()[:500] or None
	_stamp_salesperson(doc, floor.employee)
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return {"session": _detail(doc, floor)}


def _stamp_salesperson(doc, employee):
	"""Who served — and the Sales Person the bill will credit for it."""
	if frappe.db.exists("Employee", employee.name):
		doc.salesperson = employee.name
		doc.sales_person = frappe.db.get_value(
			"Sales Person", {"employee": employee.name, "enabled": 1}, "name")
	doc.salesperson_name = employee.employee_name


# ---------------------------------------------------------------------------
# One session
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get(name: str) -> dict:
	floor, doc = _floor_session(name)
	return _detail(doc, floor)


@frappe.whitelist()
def update(name: str, payload) -> dict:
	"""Correct the customer's name or number, or the note for the counter."""
	floor, doc = _floor_session(name, edit=True)
	data = parse_payload(payload)

	if "customer_name" in data:
		doc.customer_name = data.get("customer_name")
	if "mobile_no" in data and data.get("mobile_no") != doc.mobile_no:
		doc.mobile_no = data.get("mobile_no")
		# A different number may be a different person — look them up afresh.
		doc.customer = None
		doc.returning = 0
		doc.match_customer()
	if "notes" in data:
		doc.notes = (data.get("notes") or "").strip()[:500] or None

	doc.save(ignore_permissions=True)
	return _detail(doc, floor)


@frappe.whitelist()
def scan(name: str, code: str) -> dict:
	"""What the camera or a scanner just read, straight into the basket.

	A garment goes in at once — that is the whole point of scanning a tag. A
	style asks which size; cloth asks how many metres. Anything else is said
	plainly, because a silent miss reads as a broken camera.
	"""
	floor, doc = _floor_session(name, edit=True)
	found = _resolve(code, floor.branch)

	if not found:
		return {"kind": "none", "code": (code or "").strip()}
	if found.get("kind") == "style":
		return found
	if found.get("tex_sold_by") == "Metre":
		found["elsewhere"] = _elsewhere(found["item_code"], floor.branch)
		return {"kind": "measure", "item": found}

	row = doc.add_line(found, qty=1, batch_no=found.get("scanned_batch"), source="Scan")
	doc.save(ignore_permissions=True)
	return {"kind": "added", "line": row.name, "item_name": found.get("item_name"),
	        "available": flt(found.get("available")), "session": _detail(doc, floor)}


@frappe.whitelist()
def add(name: str, lines) -> dict:
	"""Put one or more pieces in the basket — a grid's run, or a length of cloth."""
	floor, doc = _floor_session(name, edit=True)
	from a3_tex.api.pos import _item_for_counter

	lines = parse_payload(lines) if isinstance(lines, str) else (lines or [])
	if isinstance(lines, dict):
		lines = [lines]
	if not lines:
		frappe.throw(_("Pick something to add first."))

	for line in lines:
		item = _item_for_counter(line.get("item_code"), floor.branch)
		if not item:
			frappe.throw(_("There is no item called {0}.").format(line.get("item_code")))
		if item.get("kind") == "style":
			frappe.throw(_("Pick a size and colour for {0} first.").format(
				item["grid"]["template"]["item_name"]))

		batch_no = line.get("batch_no") or None
		if batch_no and frappe.db.get_value("Batch", batch_no, "item") != item["item_code"]:
			frappe.throw(_("Dye lot {0} is not {1}.").format(batch_no, item["item_name"]))

		doc.add_line(item, qty=flt(line.get("qty")) or 1, batch_no=batch_no,
		             source=line.get("source") or "Stock", note=line.get("note"))

	doc.save(ignore_permissions=True)
	return _detail(doc, floor)


@frappe.whitelist()
def set_line(name: str, row: str, qty=None, note=None) -> dict:
	"""Change how many, or the note on a piece. Nought takes it out."""
	floor, doc = _floor_session(name, edit=True)
	line = doc.line(row)

	if qty is not None:
		qty = flt(qty, 2)
		if qty <= 0:
			doc.remove(line)
		else:
			if line.sold_by != "Metre" and qty != int(qty):
				frappe.throw(_("{0} is sold by the piece — a whole number, please.").format(
					line.item_name))
			line.qty = qty
	if note is not None:
		line.note = (note or "").strip()[:140] or None

	doc.save(ignore_permissions=True)
	return _detail(doc, floor)


@frappe.whitelist()
def remove_line(name: str, row: str) -> dict:
	floor, doc = _floor_session(name, edit=True)
	doc.remove(doc.line(row))
	doc.save(ignore_permissions=True)
	return _detail(doc, floor)


@frappe.whitelist()
def send_to_counter(name: str) -> dict:
	"""The customer is walking to the till. The counter's list shows them first."""
	floor, doc = _floor_session(name, edit=True)
	if not doc.items:
		frappe.throw(_("The basket is empty — the counter would have nothing to bill."),
		             title=_("Nothing to send"))

	doc.status = SENT
	doc.sent_at = now_datetime()
	doc.save(ignore_permissions=True)
	return {"session": _detail(doc, floor), "handoff": _handoff(doc)}


@frappe.whitelist()
def handoff(name: str) -> dict:
	"""The token, a QR and a barcode — any of the three finds this basket at the till."""
	floor, doc = _floor_session(name)
	return _handoff(doc)


@frappe.whitelist()
def cancel(name: str, reason: str, note: str = "") -> dict:
	"""The customer left. Why is the useful part."""
	floor, doc = _floor_session(name, edit=True)
	if reason not in CANCEL_REASONS:
		frappe.throw(_("Pick why the customer left — it is how the shop learns what to stock."),
		             title=_("Reason needed"))

	doc.status = CANCELLED
	doc.cancel_reason = reason
	doc.cancel_note = (note or "").strip()[:500] or None
	doc.closed_at = now_datetime()
	doc.save(ignore_permissions=True)
	return _detail(doc, floor)


@frappe.whitelist()
def reopen(name: str) -> dict:
	"""Back on the floor: the customer came back, or wants to add something."""
	floor, doc = _floor_session(name)
	if doc.status not in (CANCELLED, SENT):
		reason = _locked(doc, floor)
		frappe.throw(reason or _("This one is already open."))
	if not _is_mine(doc, floor) and not _is_manager():
		frappe.throw(_locked(doc, floor) or _("Only the salesperson or a manager can reopen this."),
		             frappe.PermissionError)

	doc.status = OPEN
	doc.cancel_reason = None
	doc.cancel_note = None
	doc.closed_at = None
	doc.sent_at = None
	doc.save(ignore_permissions=True)
	return _detail(doc, floor)


@frappe.whitelist()
def delete(name: str) -> dict:
	"""Remove a session started by mistake. A billed one is part of the record and stays."""
	floor, doc = _floor_session(name)
	require_permission("Tex Sales Session", "delete")

	if doc.status in (BILLED, AT_COUNTER) or doc.sales_invoice:
		frappe.throw(_locked(doc, floor) or _("This one has been billed and has to stay."),
		             title=_("Cannot delete"))
	if not _is_mine(doc, floor) and not _is_manager():
		frappe.throw(_("This is {0}'s customer. Only they or a manager can delete it.").format(
			doc.salesperson_name or _("another salesperson")), frappe.PermissionError)

	frappe.delete_doc("Tex Sales Session", doc.name, ignore_permissions=True)
	return {"deleted": doc.name}


# ---------------------------------------------------------------------------
# Stock on the tablet
# ---------------------------------------------------------------------------
@frappe.whitelist()
def stock(query: str = "", kind: str = "", item_group: str = "", in_stock_only: int = 1,
          limit: int = 48) -> list[dict]:
	"""The shelf at the chosen shop — styles, never their sizes."""
	floor = _floor()
	require_permission("Item", "read")
	from a3_tex.api.catalogue import find_styles

	return find_styles(floor.branch, query=query, kind=kind, item_group=item_group,
	                   in_stock_only=in_stock_only, limit=min(cint(limit) or 48, 96))


@frappe.whitelist()
def item(item_code: str) -> dict | None:
	"""One item or style, priced and counted here, and who else has it."""
	floor = _floor()
	require_permission("Item", "read")
	return _card(item_code, floor.branch)


@frappe.whitelist()
def lookup(code: str) -> dict | None:
	"""Price check: whatever was scanned or typed, without a customer attached."""
	floor = _floor()
	require_permission("Item", "read")

	code = (code or "").strip()
	if code.upper().startswith(SESSION_PREFIX):
		if frappe.db.get_value("Tex Sales Session", code, "branch") == floor.branch:
			return {"kind": "session", "name": code}
		return None

	found = _resolve(code, floor.branch)
	if not found:
		return None

	# A size's own tag opens its whole style, with that size marked: "this is
	# the M — and here are the others".
	card = _card(found.get("template") or found.get("variant_of") or found["item_code"], floor.branch)
	if card is not None and found.get("variant_of"):
		card["focus"] = found["item_code"]
	return card


def _card(item_code: str, branch: str) -> dict | None:
	from a3_tex.api.pos import _item_for_counter

	found = _item_for_counter(item_code, branch)
	if not found:
		return None
	code = found.get("template") or found.get("item_code")
	meta = frappe.db.get_value("Item", code, ["image", "variant_of", "item_name", "tex_mrp",
	                                          "tex_fabric_type", "tex_composition",
	                                          "tex_width_inch", "description"], as_dict=True) or {}
	image = meta.get("image")
	if not image and meta.get("variant_of"):
		image = frappe.db.get_value("Item", meta["variant_of"], "image")

	found["image"] = image
	found["facts"] = {k: meta.get(k) for k in ("tex_fabric_type", "tex_composition", "tex_width_inch")
	                  if meta.get(k)}
	found["elsewhere"] = _elsewhere(code, branch)
	return found


def _resolve(code: str, branch: str) -> dict | None:
	"""A hang tag, an item code, a style number or a dye lot — in that order."""
	from a3_tex.api.pos import _item_for_counter

	code = (code or "").strip()
	if not code:
		return None

	batch_no = None
	item_code = frappe.db.get_value("Item Barcode", {"barcode": code, "parenttype": "Item"}, "parent")
	if not item_code and frappe.db.exists("Item", code):
		item_code = code
	if not item_code:
		item_code = frappe.db.get_value("Item", {"tex_style_code": code, "disabled": 0}, "name")
	if not item_code and frappe.db.exists("Batch", code):
		# A roll of cloth labelled with its dye lot: the lot names the item.
		batch_no = code
		item_code = frappe.db.get_value("Batch", code, "item")
	if not item_code:
		return None

	found = _item_for_counter(item_code, branch)
	if found and batch_no:
		found["scanned_batch"] = batch_no
	return found


def _elsewhere(item_code: str, branch: str) -> list[dict]:
	"""'We are out of the L — does Kozhikode have one?' Every other shop, by stock.

	Readable across shops on purpose, as at the counter: a customer standing
	here is worth more than a shop's privacy about its shelf.
	"""
	return frappe.db.sql("""
		select w.custom_branch as branch, sum(b.actual_qty) as available
		from `tabBin` b
		join `tabWarehouse` w on w.name = b.warehouse
		join `tabItem` i on i.name = b.item_code
		where (b.item_code = %(item)s or i.variant_of = %(item)s)
		  and ifnull(w.custom_branch, '') not in ('', %(branch)s)
		group by w.custom_branch
		having available > 0
		order by available desc
	""", {"item": item_code, "branch": branch}, as_dict=True)


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------
def _detail(doc, floor) -> dict:
	from a3_tex.api.catalogue import _held_by_item, _warehouses

	codes = [row.item_code for row in doc.items]
	held = _held_by_item(codes, _warehouses(floor.branch)) if codes else {}
	images = {}
	if codes:
		for row in frappe.get_all("Item", filters={"name": ["in", codes]},
		                          fields=["name", "image", "variant_of"]):
			images[row.name] = row.image or (row.variant_of and frappe.db.get_value(
				"Item", row.variant_of, "image"))

	locked = _locked(doc, floor)
	mine = _is_mine(doc, floor)
	may = mine or _is_manager()

	return {
		"name": doc.name,
		"token": doc.token,
		"status": doc.status,
		"branch": doc.branch,
		"salesperson": doc.salesperson,
		"salesperson_name": doc.salesperson_name,
		"is_mine": mine,
		"customer": doc.customer,
		"customer_name": doc.customer_name,
		"mobile_no": doc.mobile_no,
		"returning": cint(doc.returning),
		"notes": doc.notes,
		"item_count": doc.item_count,
		"total_qty": flt(doc.total_qty),
		"estimated_total": flt(doc.estimated_total),
		"opened_at": str(doc.opened_at) if doc.opened_at else None,
		"sent_at": str(doc.sent_at) if doc.sent_at else None,
		"picked_at": str(doc.picked_at) if doc.picked_at else None,
		"closed_at": str(doc.closed_at) if doc.closed_at else None,
		"picked_by_name": doc.picked_by_name,
		"counter_code": _counter_code(doc.counter),
		"sales_invoice": doc.sales_invoice,
		"billed_amount": flt(doc.billed_amount),
		"cancel_reason": doc.cancel_reason,
		"cancel_note": doc.cancel_note,
		"items": [{
			"name": row.name,
			"item_code": row.item_code,
			"item_name": row.item_name,
			"template": row.template,
			"size": row.size,
			"colour": row.colour,
			"qty": flt(row.qty),
			"uom": row.uom,
			"by_metre": row.sold_by == "Metre",
			"rate": flt(row.rate),
			"amount": flt(row.amount),
			"batch_no": row.batch_no,
			"note": row.note,
			"source": row.source,
			"available": flt(held.get(row.item_code)),
			"image": images.get(row.item_code),
		} for row in doc.items],
		"can_edit": not locked,
		"locked_reason": locked,
		"can_send": not locked and doc.status == OPEN and bool(doc.items),
		"can_cancel": not locked,
		"can_reopen": may and doc.status in (CANCELLED, SENT),
		"can_delete": may and doc.status in (OPEN, SENT, CANCELLED) and not doc.sales_invoice,
		"customer_card": _recognise(doc.mobile_no, floor.branch) if doc.returning else None,
	}


def _handoff(doc) -> dict:
	"""Three ways for the counter to find this basket — say it, scan it, or type it."""
	from a3_tex.utils.barcode import code128

	return {
		"name": doc.name,
		"token": doc.token,
		"customer_name": doc.customer_name,
		"qr_svg": _qr_svg(doc.name),
		"barcode": code128(doc.name, height_mm=14),
	}


def _qr_svg(value: str) -> str:
	"""A QR code as inline SVG. pyqrcode ships with Frappe for two-factor sign-in."""
	try:
		import pyqrcode
	except ImportError:
		return ""
	buffer = io.BytesIO()
	pyqrcode.create(value, error="M").svg(buffer, scale=8, module_color="#0f172a",
	                                      background="#ffffff", quiet_zone=2,
	                                      xmldecl=False, omithw=True)
	return buffer.getvalue().decode()


def _counter_code(pos_profile: str | None) -> str | None:
	if not pos_profile:
		return None
	return frappe.db.get_value("POS Profile", pos_profile, "tex_counter_code") or pos_profile


def _company_name() -> str:
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import company

	return company() or "A3-Tex.AI"
