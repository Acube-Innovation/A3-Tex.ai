# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Idempotent post-install / post-migrate defaults.

Everything here is safe to re-run: each block guards with `frappe.db.exists`.
Nothing here creates a tenant's own data — no Company, no Branch, no Customer,
no Item. A customer's site comes up empty and is configured by the people who
run it. What this creates is vocabulary: the groups a cloth shop sorts stock
into, the units it measures in, and the reasons things come back.
"""

import frappe

from a3_tex.utils import parties

# The groups a textile shop actually sorts its stock into. (name, parent, is_group)
# A parent of None means "hang this off whatever the Item Group root is", which
# is how the tree attaches on a site whose setup wizard has not run.
ITEM_GROUP_ROOT = "All Item Groups"
ITEM_GROUPS = [
	("Textile", None, 1),

	("Menswear", "Textile", 1),
	("Shirts", "Menswear", 0),
	("T-Shirts", "Menswear", 0),
	("Trousers", "Menswear", 0),
	("Jeans", "Menswear", 0),
	("Ethnic Wear", "Menswear", 0),
	("Innerwear", "Menswear", 0),

	("Womenswear", "Textile", 1),
	("Sarees", "Womenswear", 0),
	("Kurtis & Kurtas", "Womenswear", 0),
	("Salwar Suits", "Womenswear", 0),
	("Blouses", "Womenswear", 0),
	("Western Wear", "Womenswear", 0),
	("Leggings", "Womenswear", 0),

	("Kidswear", "Textile", 1),
	("Boys", "Kidswear", 0),
	("Girls", "Kidswear", 0),
	("Infants", "Kidswear", 0),

	("Fabric", "Textile", 1),
	("Cotton Fabric", "Fabric", 0),
	("Silk Fabric", "Fabric", 0),
	("Suiting", "Fabric", 0),
	("Shirting", "Fabric", 0),
	("Dress Material", "Fabric", 0),
	("Lining", "Fabric", 0),

	("Home Textiles", "Textile", 1),
	("Bedsheets", "Home Textiles", 0),
	("Towels", "Home Textiles", 0),
	("Curtains", "Home Textiles", 0),
	("Blankets", "Home Textiles", 0),

	("Textile Accessories", "Textile", 1),
	("Belts", "Textile Accessories", 0),
	("Scarves & Stoles", "Textile Accessories", 0),
	("Socks", "Textile Accessories", 0),
	("Trims & Buttons", "Textile Accessories", 0),

	("Textile Services", "Textile", 1),
	("Alteration", "Textile Services", 0),
	("Stitching", "Textile Services", 0),
	("Embroidery", "Textile Services", 0),
]

# Cloth is measured; garments are counted. `must_be_whole_number` is the only
# thing standing between the counter and a 2.5 metre cut.
UOMS = [
	# ERPNext's own default stock unit. Absent on a site that never ran the setup
	# wizard, and every Item that does not name one links to it.
	("Nos", 1),
	("Unit", 1),
	("Box", 1),
	("Meter", 0),
	("Yard", 0),
	("Than", 0),
	("Roll", 0),
	("Bale", 0),
	("Piece", 1),
	("Dozen", 1),
	("Set", 1),
	("Pair", 1),
]

# One global conversion so ERPNext can move between the two lengths a cloth shop
# quotes in. (category, from, to, factor)
UOM_CATEGORY = "Length"
UOM_CONVERSIONS = [
	("Meter", "Yard", 1.0936133),
	("Yard", "Meter", 0.9144),
]

# How a cloth shop is paid. These are vocabulary, not a tenant's accounts — the
# ledger each one banks into is wired per company by `ensure_mode_accounts`,
# because that needs a chart of accounts to point at.
# (mode, type, is default at the counter)
MODES_OF_PAYMENT = [
	("Cash", "Cash", 1),
	("UPI", "Bank", 0),
	("Credit Card", "Bank", 0),
	("Debit Card", "Bank", 0),
	("Bank Transfer", "Bank", 0),
	("Cheque", "Bank", 0),
]

FABRIC_TYPES = [
	("Cotton", "Natural", 100, 220),
	("Silk", "Natural", 40, 120),
	("Linen", "Natural", 150, 260),
	("Wool", "Natural", 200, 450),
	("Polyester", "Synthetic", 80, 200),
	("Viscose / Rayon", "Synthetic", 90, 180),
	("Nylon", "Synthetic", 60, 150),
	("Poly-Cotton", "Blend", 120, 220),
	("Cotton-Lycra", "Blend", 180, 280),
	("Denim", "Natural", 280, 450),
	("Georgette", "Synthetic", 50, 110),
	("Chiffon", "Synthetic", 30, 80),
]

# Why something comes back, and what that means for the piece and the money.
RETURN_REASONS = [
	# (reason, requires_remarks, routes_to_damaged, blocks_cash_refund)
	("Size Issue", 0, 0, 0),
	("Colour Not Suitable", 0, 0, 0),
	("Fit Not Right", 0, 0, 0),
	("Change of Mind", 0, 0, 0),
	("Wrong Item Given", 1, 0, 0),
	("Price Match", 1, 0, 0),
	("Damaged in Transit", 1, 1, 0),
	("Manufacturing Defect", 1, 1, 0),
]


def run():
	"""Entry point called from after_install and after_migrate."""
	from a3_tex.setup import (
		custom_fields, dashboards, item_masters, permissions, print_formats,
		staff_portal, tax,
	)

	custom_fields.run()
	_setup_framework_records()
	_backfill_party_defaults()
	_setup_branch_dimension()
	_setup_system_settings()
	_setup_uoms()
	_setup_uom_conversions()
	_setup_modes_of_payment()
	_setup_item_groups()
	item_masters.run()
	_setup_fabric_types()
	_setup_return_reasons()
	_setup_settings_defaults()
	tax.run()
	print_formats.run()
	dashboards.run()

	# The portal role carries the home page, and the counter roles must not keep
	# desk access — otherwise Frappe promotes their holders back to System User
	# and /app opens for a till that should only ever see /tex.
	staff_portal.ensure_role()
	staff_portal.close_desk_for_counter_roles()
	permissions.run()
	frappe.db.commit()


def _setup_item_groups() -> int:
	"""The tree a cloth shop sorts its stock into.

	This is vocabulary, not a tenant's own data — every textile shop has
	menswear and fabric, and the counter's filters are built from these. The
	root is created when nothing has made one yet: ERPNext's setup wizard raises
	it as a fixture, and a site that never ran the wizard has no Item Group at
	all. `get_root_of` is used rather than the name, so a site whose root is
	called something else keeps its own.
	"""
	root = _item_group_root()
	if not root:
		return 0

	created = 0
	for name, parent, is_group in ITEM_GROUPS:
		if frappe.db.exists("Item Group", name):
			continue

		parent = parent or root
		if not frappe.db.exists("Item Group", parent):
			continue

		doc = frappe.new_doc("Item Group")
		doc.item_group_name = name
		doc.parent_item_group = parent
		doc.is_group = is_group
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		created += 1
	return created


def _item_group_root() -> str | None:
	from frappe.utils.nestedset import get_root_of

	try:
		root = get_root_of("Item Group")
	except Exception:
		root = None
	if root:
		return root

	doc = frappe.new_doc("Item Group")
	doc.item_group_name = ITEM_GROUP_ROOT
	doc.is_group = 1
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name


def _setup_uoms() -> int:
	created = 0
	for name, whole in UOMS:
		if frappe.db.exists("UOM", name):
			# A cloth shop cannot sell 2.5 metres of a unit ERPNext insists is
			# whole, and ERPNext ships Meter as whole on some installs.
			if not whole and frappe.db.get_value("UOM", name, "must_be_whole_number"):
				frappe.db.set_value("UOM", name, "must_be_whole_number", 0, update_modified=False)
			continue

		doc = frappe.new_doc("UOM")
		doc.uom_name = name
		doc.must_be_whole_number = whole
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		created += 1
	return created


def _setup_uom_conversions() -> int:
	"""Metres to yards, so ERPNext can convert what the shop quotes in.

	A conversion needs a UOM Category, and a site that never ran ERPNext's setup
	wizard has none — so the category is made here rather than assumed.
	"""
	if not frappe.db.exists("DocType", "UOM Conversion Factor"):
		return 0

	category = _ensure_uom_category(UOM_CATEGORY)
	if not category:
		return 0

	created = 0
	for from_uom, to_uom, value in UOM_CONVERSIONS:
		if not (frappe.db.exists("UOM", from_uom) and frappe.db.exists("UOM", to_uom)):
			continue
		if frappe.db.exists("UOM Conversion Factor", {"from_uom": from_uom, "to_uom": to_uom}):
			continue

		doc = frappe.new_doc("UOM Conversion Factor")
		doc.category = category
		doc.from_uom = from_uom
		doc.to_uom = to_uom
		doc.value = value
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		created += 1
	return created


def _ensure_uom_category(name: str) -> str | None:
	if not frappe.db.exists("DocType", "UOM Category"):
		return None
	if frappe.db.exists("UOM Category", name):
		return name

	doc = frappe.new_doc("UOM Category")
	doc.category_name = name
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return doc.name


def _setup_fabric_types() -> int:
	created = 0
	for name, family, gsm_min, gsm_max in FABRIC_TYPES:
		if frappe.db.exists("Tex Fabric Type", name):
			continue

		doc = frappe.new_doc("Tex Fabric Type")
		doc.fabric_type = name
		doc.natural_or_blend = family
		doc.default_gsm_min = gsm_min
		doc.default_gsm_max = gsm_max
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		created += 1
	return created


def _setup_return_reasons() -> int:
	created = 0
	for reason, remarks, damaged, no_cash in RETURN_REASONS:
		if frappe.db.exists("Tex Return Reason", reason):
			continue

		doc = frappe.new_doc("Tex Return Reason")
		doc.reason = reason
		doc.is_active = 1
		doc.requires_remarks = remarks
		doc.routes_to_damaged = damaged
		doc.blocks_cash_refund = no_cash
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		created += 1
	return created


def _setup_modes_of_payment() -> int:
	"""The ways a shop is paid.

	Seeded here because the day-close is computed *per mode*: a till that cannot
	name UPI cannot reconcile it. ERPNext ships these as setup-wizard fixtures, so
	a site that never ran the wizard has none.
	"""
	created = 0
	for mode, kind, _default in MODES_OF_PAYMENT:
		if frappe.db.exists("Mode of Payment", mode):
			continue
		doc = frappe.new_doc("Mode of Payment")
		doc.mode_of_payment = mode
		doc.type = kind
		doc.enabled = 1
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		created += 1
	return created


def ensure_mode_accounts(company: str, verbose: bool = False) -> int:
	"""Point each way of being paid at an account in this company's books.

	`POS Opening Entry` refuses a float in a mode that has no account for the
	company, and rightly: money taken in a mode nobody can bank is money that
	goes missing at close. Run this once per company, after its chart of accounts
	exists.

	    bench --site <site> execute a3_tex.setup.install_defaults.ensure_mode_accounts \
	        --kwargs '{"company": "My Shop"}'
	"""
	cash = _account_of(company, "Cash", ("Cash", "Cash In Hand"))
	bank = _account_of(company, "Bank", ("Bank", "Bank Account")) or _make_bank_account(company)
	if not cash:
		return 0
	if not bank:
		# Card and UPI money is not in the drawer, so it must not be banked into
		# cash. Better to leave those modes unwired — `open_session` then says so
		# in words a cashier can act on — than to post to the wrong ledger.
		bank = None

	wired = 0
	for mode, kind, _default in MODES_OF_PAYMENT:
		if not frappe.db.exists("Mode of Payment", mode):
			continue

		account = cash if kind == "Cash" else bank
		if not account:
			continue

		existing = frappe.db.get_value(
			"Mode of Payment Account",
			{"parent": mode, "company": company}, ["name", "default_account"], as_dict=True)
		if existing:
			# A group account here fails at invoice submit with a message about
			# group accounts rather than about the payment method, so repoint it.
			if existing.default_account and frappe.db.get_value(
				"Account", existing.default_account, "is_group"):
				frappe.db.set_value("Mode of Payment Account", existing.name,
				                    "default_account", account, update_modified=False)
				wired += 1
			continue

		doc = frappe.get_doc("Mode of Payment", mode)
		doc.append("accounts", {"company": company, "default_account": account})
		doc.flags.ignore_permissions = True
		doc.save(ignore_permissions=True)
		wired += 1
		if verbose:
			print(f"  {mode} -> {account}")
	return wired


def _make_bank_account(company: str) -> str | None:
	"""A leaf bank account, when the chart has only the group.

	ERPNext's standard chart ships "Bank Accounts" as a group with nothing under
	it — the setup wizard asks for a bank name and creates the child. On a site
	that never ran the wizard there is nowhere for card and UPI money to land,
	and the failure surfaces at invoice submit as "Account ... is a Group Account".
	"""
	parent = frappe.db.get_value(
		"Account", {"company": company, "account_type": "Bank", "is_group": 1}, "name")
	if not parent:
		return None

	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"Bank Account - {abbr}"
	if frappe.db.exists("Account", name):
		return name

	doc = frappe.new_doc("Account")
	doc.account_name = "Bank Account"
	doc.parent_account = parent
	doc.company = company
	doc.account_type = "Bank"
	doc.is_group = 0
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)
	return doc.name


def _account_of(company: str, account_type: str, names: tuple) -> str | None:
	"""A **leaf** account of this type, preferring one ERPNext named as expected.

	Every lookup insists on `is_group = 0`. A group account posts nowhere, and
	ERPNext only says so at invoice submit — in a message about group accounts,
	which tells the cashier nothing about the payment method that caused it.
	"""
	found = frappe.db.get_value(
		"Account",
		{"company": company, "account_type": account_type, "is_group": 0},
		"name",
	)
	if found:
		return found

	abbr = frappe.db.get_value("Company", company, "abbr")
	for name in names:
		candidate = f"{name} - {abbr}"
		if frappe.db.get_value("Account", candidate, "is_group") == 0:
			return candidate
	return None


def _setup_settings_defaults():
	"""Materialise A3 Tex Settings with sane defaults the first time."""
	settings = frappe.get_single("A3 Tex Settings")
	if settings.get("return_window_days"):
		return

	settings.require_open_session = 1
	settings.one_session_per_counter = 1
	settings.require_denominations = 0
	settings.auto_close_after_hours = 18
	settings.max_unapproved_variance = 100
	settings.post_variance_journal = 1
	settings.max_discount_percent = 10
	settings.cart_line_limit = 60
	settings.apparel_slab_threshold = 1000
	settings.warn_on_slab_boundary = 1
	settings.return_window_days = 7
	settings.exchange_window_days = 15
	settings.require_return_reason = 1
	settings.allow_cash_refund = 1
	settings.cash_refund_limit = 5000
	settings.purchase_flow = "Order, Receipt then Invoice"
	settings.capture_mrp_at_purchase = 1
	settings.default_markup_percent = 45
	settings.low_stock_floor = 3
	settings.default_company = frappe.db.get_single_value("Global Defaults", "default_company")
	settings.flags.ignore_permissions = True
	settings.save(ignore_permissions=True)


def _ensure_tree(doctype: str, name_field: str, root: str, leaves: tuple):
	"""A root and its leaves, as ERPNext's own nested-set masters are shaped."""
	if not frappe.db.exists(doctype, root):
		doc = frappe.new_doc(doctype)
		doc.set(name_field, root)
		doc.is_group = 1
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)

	for leaf in leaves:
		if frappe.db.exists(doctype, leaf):
			continue
		doc = frappe.new_doc(doctype)
		doc.set(name_field, leaf)
		doc.is_group = 0
		doc.set("parent_" + frappe.scrub(doctype), root)
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)


def _backfill_party_defaults():
	"""Customers written before the masters existed carry a null group.

	They were inserted with `ignore_mandatory`, so nothing complained at the time
	and nothing will complain now — the rows simply group into a blank forever
	unless they are filled in.
	"""
	group = parties.customer_group()
	territory = parties.territory()
	if not (group and territory):
		return

	for name, field, value in (
		("customer_group", "customer_group", group),
		("territory", "territory", territory),
	):
		frappe.db.sql(
			"update `tabCustomer` set {0} = %s where {0} is null or {0} = ''".format(field),
			(value,))


def _setup_framework_records():
	"""The handful of records ERPNext's setup wizard would have made.

	A site raised with `bench new-site` and `install-app` has never run the setup
	wizard, so a whole layer of small fixtures is simply absent — and each one
	surfaces much later, as an error in whatever was being done at the time:

	  Warehouse Type "Transit"  the first Company fails; ERPNext's default
	                            warehouse tree links to it
	  Gender                    the first Employee fails, and an Employee is how
	                            this app knows who is at the counter
	  Stock Entry Type          a Stock Entry cannot work out its own purpose, so
	                            a transfer asks for a source warehouse on a receipt
	  Fiscal Year               nothing posts at all: every GL and stock entry
	                            stamps the year it falls in
	  Party Type                a Journal Entry against a customer is refused with
	                            "Account ... and Party Type ... have different
	                            account types" — the type lives on the Party Type
	                            record, and there is no record
	  UOM Category "Length"     see `_setup_uom_conversions`
	  Customer Group, Territory both are mandatory on Customer, so without them
	                            every customer is written with a null group — the
	                            counter never notices, because the app passes
	                            `ignore_mandatory`, but Pricing Rules scoped by
	                            group never match, selling reports group into a
	                            blank, and the same customer opened in the desk
	                            refuses to save

	None of this is a tenant's own data. It is the floor ERPNext assumes it is
	standing on, and each block leaves an existing record exactly as it found it.
	"""
	for name in ("Transit", "Stores", "Work In Progress", "Finished Goods"):
		if frappe.db.exists("DocType", "Warehouse Type") and not frappe.db.exists("Warehouse Type", name):
			doc = frappe.new_doc("Warehouse Type")
			doc.name = name
			doc.flags.ignore_permissions = True
			doc.insert(ignore_permissions=True)

	# A tree, not a flat list: Customer.customer_group must point at a leaf, and
	# ERPNext resolves a group's defaults by walking up to the root.
	if frappe.db.exists("DocType", "Customer Group"):
		_ensure_tree("Customer Group", "customer_group_name", "All Customer Groups",
		             ("Individual", "Commercial", "Wholesale"))
	if frappe.db.exists("DocType", "Territory"):
		_ensure_tree("Territory", "territory_name", "All Territories", ("India",))

	for name in ("Male", "Female", "Other", "Prefer not to say"):
		if frappe.db.exists("DocType", "Gender") and not frappe.db.exists("Gender", name):
			doc = frappe.new_doc("Gender")
			doc.gender = name
			doc.flags.ignore_permissions = True
			doc.insert(ignore_permissions=True)

	# Only the four a cloth shop moves stock with. Manufacturing's own types are
	# ERPNext's to make if that module is ever switched on.
	for name in ("Material Receipt", "Material Issue", "Material Transfer", "Repack"):
		if frappe.db.exists("DocType", "Stock Entry Type") and not frappe.db.exists("Stock Entry Type", name):
			doc = frappe.new_doc("Stock Entry Type")
			doc.name = name
			doc.purpose = name
			doc.is_standard = 1
			doc.flags.ignore_permissions = True
			doc.insert(ignore_permissions=True)

	for name, account_type in (("Customer", "Receivable"), ("Supplier", "Payable"),
	                           ("Employee", "Payable"), ("Shareholder", "Payable")):
		if frappe.db.exists("DocType", "Party Type") and not frappe.db.exists("Party Type", name):
			doc = frappe.new_doc("Party Type")
			doc.party_type = name
			doc.account_type = account_type
			doc.flags.ignore_permissions = True
			doc.insert(ignore_permissions=True)

	_setup_fiscal_year()


def _setup_fiscal_year():
	"""A financial year covering today, if none does.

	India runs 1 April to 31 March, and `System Settings.country` decides — a
	tenant elsewhere gets the calendar year. An existing year that already covers
	today is left alone, including one a customer set up themselves.
	"""
	from frappe.utils import getdate, nowdate

	today = getdate(nowdate())
	covering = frappe.db.sql("""
		select name from `tabFiscal Year`
		where %(today)s between year_start_date and year_end_date
		  and ifnull(disabled, 0) = 0
		limit 1
	""", {"today": today})
	if covering:
		return

	country = frappe.db.get_single_value("System Settings", "country")
	if country == "India":
		start_year = today.year if today.month >= 4 else today.year - 1
		start, end = f"{start_year}-04-01", f"{start_year + 1}-03-31"
		label = f"{start_year}-{str(start_year + 1)[-2:]}"
	else:
		start, end = f"{today.year}-01-01", f"{today.year}-12-31"
		label = str(today.year)

	if frappe.db.exists("Fiscal Year", label):
		return

	doc = frappe.new_doc("Fiscal Year")
	doc.year = label
	doc.year_start_date = start
	doc.year_end_date = end
	doc.flags.ignore_permissions = True
	doc.flags.ignore_mandatory = True
	doc.insert(ignore_permissions=True)


def _setup_system_settings():
	"""Strict user permissions, so a shop cannot post into another shop's books.

	Frappe's non-strict mode ignores a User Permission on a doctype the document
	does not link to, which quietly lets a Kochi bill carry a Kozhikode cost
	center. Strict rejects a blank one just as firmly, which is why every write
	path in this app stamps the cost center before insert.
	"""
	if frappe.db.get_single_value("System Settings", "apply_strict_user_permissions"):
		return
	frappe.db.set_single_value("System Settings", "apply_strict_user_permissions", 1)


def _setup_branch_dimension() -> bool:
	"""Make `branch` exist on the transactions this app writes.

	ERPNext puts a `branch` field on every transaction the moment Branch is an
	Accounting Dimension, and that field is how one shop's bills are told from
	another's — including the Journal Entry a day-close posts.

	If another app on the bench got there first, this leaves that record exactly
	as it found it.
	"""
	if not (frappe.db.exists("DocType", "Accounting Dimension")
	        and frappe.db.exists("DocType", "Branch")):
		return False

	if not frappe.db.exists("Accounting Dimension", {"document_type": "Branch"}):
		dimension = frappe.new_doc("Accounting Dimension")
		dimension.document_type = "Branch"
		dimension.label = "Branch"
		dimension.flags.ignore_permissions = True
		try:
			dimension.insert(ignore_permissions=True)
		except frappe.DuplicateEntryError:
			pass
		except Exception:
			frappe.log_error(frappe.get_traceback(),
			                 "A3-Tex: could not create the Branch dimension")
			return False

	added = _branch_dimension_defaults()
	_ensure_dimension_fields()
	return added


def _ensure_dimension_fields():
	"""Actually put `branch` on the transaction doctypes.

	ERPNext's `AccountingDimension.on_update` only builds those fields inline
	under `frappe.flags.in_test`; otherwise it enqueues the work on the long
	queue with `enqueue_after_commit`. On a bench whose workers are not running —
	or a site set up by `install-app` alone — that job never runs, and the
	dimension exists with no fields behind it. Nothing complains until something
	queries `Sales Invoice.branch` and gets "Unknown column".

	So: if the field is missing, build it here and now. `create_custom_field`
	inside is idempotent, so a site whose worker did run is left alone.
	"""
	if frappe.db.exists("Custom Field", {"dt": "Sales Invoice", "fieldname": "branch"}):
		return

	name = frappe.db.get_value("Accounting Dimension", {"document_type": "Branch"}, "name")
	if not name:
		return

	try:
		from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import (
			make_dimension_in_accounting_doctypes,
		)

		make_dimension_in_accounting_doctypes(doc=frappe.get_doc("Accounting Dimension", name))
	except Exception:
		frappe.log_error(frappe.get_traceback(),
		                 "A3-Tex: could not add the Branch dimension fields")


def _branch_dimension_defaults() -> bool:
	"""One default row per company. ERPNext refuses a company listed twice."""
	name = frappe.db.get_value("Accounting Dimension", {"document_type": "Branch"}, "name")
	if not name:
		return False

	dimension = frappe.get_doc("Accounting Dimension", name)
	already = {row.company for row in dimension.get("dimension_defaults", [])}

	added = False
	for company in frappe.get_all("Company", pluck="name"):
		if company in already:
			continue
		dimension.append("dimension_defaults", {
			"company": company,
			"reference_document": "Branch",
			# Never mandatory: a counter bill always carries a shop, but a
			# journal the accountant posts by hand should not be blocked.
			"mandatory_for_bs": 0,
			"mandatory_for_pl": 0,
		})
		added = True

	if added:
		dimension.flags.ignore_permissions = True
		dimension.save(ignore_permissions=True)
	return added
