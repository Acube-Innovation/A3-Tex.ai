# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Custom fields on core ERPNext doctypes.

Rule 4: never make a field through the desk. Everything here is created by
`create_custom_fields`, tagged with an A3 Tex module, and safe to re-run — it is
called from `install_defaults.run()` on install and on every migrate.

Naming: our own fields are prefixed `tex_`, so they can never collide with a
future ERPNext field or with a sibling app on a shared bench. The one exception
is `custom_branch` on Warehouse / Cost Center / POS Profile, which is the join
key every shop-wise stock query uses by name — and which A3 Retail also owns on
a shared bench, so it is created only when absent and never re-tagged.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

OPS_MODULE = "A3 Tex Operations"
CATALOGUE_MODULE = "A3 Tex Catalogue"
COUNTER_MODULE = "A3 Tex Counter"
RETAIL_MODULE = "A3 Tex Retail"
PURCHASE_MODULE = "A3 Tex Purchase"

ITEM_KINDS = "\nGarment\nFabric\nMade-up\nAccessory\nService"
SOLD_BY = "\nPiece\nMetre"
REFUND_MODES = "\nCash\nCard Reversal\nUPI Reversal\nCredit Note\nExchange"
PURCHASE_RETURN_REASONS = (
	"\nDamaged in Transit\nShort Supply\nWrong Size or Colour\nQuality Rejection\n"
	"Excess Supply\nRate Difference"
)
SUPPLIER_CATEGORIES = (
	"\nMill\nWholesaler / Distributor\nCommission Agent\nJob Worker\n"
	"Embroidery & Printing\nAccessory Vendor\nTransporter\nUnregistered Local"
)


def _field(fieldname, label, fieldtype, module, **kwargs):
	field = {
		"fieldname": fieldname,
		"label": label,
		"fieldtype": fieldtype,
		"module": module,
	}
	field.update(kwargs)
	return field


def _branch_link(**kwargs):
	field = {
		"fieldname": "custom_branch",
		"label": "Branch",
		"fieldtype": "Link",
		"options": "Branch",
		"module": OPS_MODULE,
		"description": "The shop this belongs to. Every shop-wise stock query joins on it.",
	}
	field.update(kwargs)
	return field


# --------------------------------------------------------------------------
# The shop back-reference. Shared name, so it is created only when absent.
# --------------------------------------------------------------------------
BRANCH_BACKREF_FIELDS = {
	"Warehouse": [_branch_link(insert_after="company", in_standard_filter=1)],
	"Cost Center": [_branch_link(insert_after="company")],
	"POS Profile": [_branch_link(insert_after="company")],
}


# --------------------------------------------------------------------------
# The counter. A POS Profile *is* a till; these six fields finish the job.
# --------------------------------------------------------------------------
COUNTER_FIELDS = {
	"POS Profile": [
		_field("tex_counter_section", "A3-Tex Counter", "Section Break", COUNTER_MODULE,
			insert_after="disabled", collapsible=0),
		_field("tex_is_tex_counter", "Is an A3-Tex Counter", "Check", COUNTER_MODULE,
			insert_after="tex_counter_section", in_standard_filter=1,
			description="Every A3-Tex query filters on this. A profile without it is invisible to the shop app."),
		_field("tex_counter_code", "Counter Code", "Data", COUNTER_MODULE,
			insert_after="tex_is_tex_counter", depends_on="eval:doc.tex_is_tex_counter",
			description="Short code printed on the receipt, e.g. C1."),
		_field("tex_require_session", "Require an Open Session to Bill", "Check", COUNTER_MODULE,
			insert_after="tex_counter_code", default="1",
			depends_on="eval:doc.tex_is_tex_counter"),
		_field("tex_max_cash_in_drawer", "Warn Above Cash in Drawer", "Currency", COUNTER_MODULE,
			insert_after="tex_require_session", depends_on="eval:doc.tex_is_tex_counter",
			description="Nudges the cashier to drop cash to the safe. Zero means never."),
		_field("tex_counter_col", "", "Column Break", COUNTER_MODULE,
			insert_after="tex_max_cash_in_drawer"),
		_field("tex_cash_account", "Cash Account", "Link", COUNTER_MODULE, options="Account",
			insert_after="tex_counter_col", depends_on="eval:doc.tex_is_tex_counter",
			description="Where the drawer sits in the books. The day-close variance posts against it."),
		_field("tex_variance_account", "Cash Short / Over Account", "Link", COUNTER_MODULE,
			options="Account", insert_after="tex_cash_account",
			depends_on="eval:doc.tex_is_tex_counter"),
		_field("tex_return_warehouse", "Returns Go Back To", "Link", COUNTER_MODULE,
			options="Warehouse", insert_after="tex_variance_account",
			depends_on="eval:doc.tex_is_tex_counter"),
		_field("tex_damaged_warehouse", "Damaged Returns Go To", "Link", COUNTER_MODULE,
			options="Warehouse", insert_after="tex_return_warehouse",
			depends_on="eval:doc.tex_is_tex_counter"),
	],
	"POS Opening Entry": [
		_field("tex_branch", "Shop", "Link", COUNTER_MODULE, options="Branch",
			insert_after="pos_profile", read_only=1, in_standard_filter=1,
			ignore_user_permissions=1),
		_field("tex_denominations", "Opening Cash Count", "Table", COUNTER_MODULE,
			options="Tex Cash Denomination", insert_after="balance_details"),
		_field("tex_opened_from", "Opened From", "Data", COUNTER_MODULE,
			insert_after="tex_denominations", read_only=1, no_copy=1,
			description="The device the till was opened on. Audit only."),
	],
}


# --------------------------------------------------------------------------
# The textile item master.
# --------------------------------------------------------------------------
ITEM_FIELDS = {
	"Item": [
		_field("tex_section", "Textile", "Section Break", CATALOGUE_MODULE,
			insert_after="item_group", collapsible=1),
		_field("tex_item_kind", "Kind", "Select", CATALOGUE_MODULE, options=ITEM_KINDS,
			insert_after="tex_section", in_standard_filter=1,
			description="Garments carry sizes and colours; fabric is sold by the metre and tracked by lot."),
		_field("tex_sold_by", "Sold By", "Select", CATALOGUE_MODULE, options=SOLD_BY,
			insert_after="tex_item_kind",
			description="Drives which keypad the counter shows — whole pieces, or metres to two decimals."),
		_field("tex_style_code", "Style Code", "Data", CATALOGUE_MODULE,
			insert_after="tex_sold_by", search_index=1,
			description="The number on the shop's own tag."),
		_field("tex_fabric_type", "Fabric", "Link", CATALOGUE_MODULE, options="Tex Fabric Type",
			insert_after="tex_style_code"),
		_field("tex_composition", "Composition", "Data", CATALOGUE_MODULE,
			insert_after="tex_fabric_type", description="e.g. 60% Cotton 40% Polyester"),
		_field("tex_gsm", "GSM", "Int", CATALOGUE_MODULE, insert_after="tex_composition",
			depends_on="eval:['Fabric','Made-up'].includes(doc.tex_item_kind)"),
		_field("tex_width_inch", "Width (inches)", "Float", CATALOGUE_MODULE, precision="1",
			insert_after="tex_gsm", depends_on="eval:doc.tex_item_kind=='Fabric'"),
		_field("tex_col_break", "", "Column Break", CATALOGUE_MODULE, insert_after="tex_width_inch"),
		_field("tex_season", "Season", "Link", CATALOGUE_MODULE, options="Tex Season",
			insert_after="tex_col_break"),
		_field("tex_collection", "Collection", "Data", CATALOGUE_MODULE, insert_after="tex_season"),
		_field("tex_mrp", "MRP", "Currency", CATALOGUE_MODULE, insert_after="tex_collection",
			description="Printed on the tag. Drives the label and the GST slab warning."),
		_field("tex_no_return", "Cannot Be Returned", "Check", CATALOGUE_MODULE,
			insert_after="tex_mrp",
			description="Cut fabric and altered garments. The counter refuses a return on these."),
		_field("tex_care_instructions", "Care", "Small Text", CATALOGUE_MODULE,
			insert_after="tex_no_return"),
		# Cached, not a second source of truth. Written by overrides/item.py from
		# the variant's own attribute rows so a report can group by size without
		# joining a child table across sixty thousand items.
		_field("tex_size", "Size", "Data", CATALOGUE_MODULE, insert_after="tex_care_instructions",
			read_only=1, search_index=1, no_copy=1,
			description="Copied from the variant's Size attribute. Read-only cache for grouping."),
		_field("tex_colour", "Colour", "Data", CATALOGUE_MODULE, insert_after="tex_size",
			read_only=1, search_index=1, no_copy=1,
			description="Copied from the variant's Colour attribute. Read-only cache for grouping."),
		_field("tex_label_printed_on", "Label Last Printed", "Datetime", CATALOGUE_MODULE,
			insert_after="tex_colour", read_only=1, no_copy=1),
	],
}


# --------------------------------------------------------------------------
# Parties. Supplier gets no GSTIN field — india_compliance owns that.
# --------------------------------------------------------------------------
PARTY_FIELDS = {
	# The colour of a colour, so the counter can paint a chip the shade it names.
	# On the attribute value rather than in a stylesheet: a shop that adds its own
	# shade gets a working chip without anybody editing CSS.
	"Item Attribute Value": [
		_field("tex_swatch", "Swatch", "Color", CATALOGUE_MODULE,
			insert_after="abbr",
			description="What the counter paints this colour's chip. Leave blank for "
			            "a shade that is not one colour, like Printed."),
	],
	"Supplier": [
		_field("tex_section", "Textile Supplier", "Section Break", PURCHASE_MODULE,
			insert_after="supplier_group", collapsible=1),
		_field("tex_supplier_category", "Category", "Select", PURCHASE_MODULE,
			options=SUPPLIER_CATEGORIES, insert_after="tex_section", in_standard_filter=1),
		_field("tex_credit_days", "Credit Days", "Int", PURCHASE_MODULE,
			insert_after="tex_supplier_category"),
		_field("tex_lead_time_days", "Lead Time (days)", "Int", PURCHASE_MODULE,
			insert_after="tex_credit_days"),
		_field("tex_agent_commission_percent", "Agent Commission", "Percent", PURCHASE_MODULE,
			insert_after="tex_lead_time_days",
			depends_on="eval:doc.tex_supplier_category=='Commission Agent'"),
		_field("tex_supplier_col", "", "Column Break", PURCHASE_MODULE,
			insert_after="tex_agent_commission_percent"),
		_field("tex_default_transporter", "Usual Transporter", "Link", PURCHASE_MODULE,
			options="Supplier", insert_after="tex_supplier_col"),
		_field("tex_accepts_returns", "Takes Returns", "Check", PURCHASE_MODULE,
			insert_after="tex_default_transporter"),
		_field("tex_return_window_days", "Return Window (days)", "Int", PURCHASE_MODULE,
			insert_after="tex_accepts_returns", depends_on="eval:doc.tex_accepts_returns"),
	],
}

# Only when no sibling app already put a mobile column on Customer. One person
# walking into two of this bench's shops is one Customer; a second half-filled
# column is how you get two "customer not found" answers for one number.
CUSTOMER_MOBILE_FIELD = {
	"Customer": [
		_field("tex_mobile_no", "Mobile", "Data", RETAIL_MODULE, insert_after="customer_name",
			options="Phone", unique=1, search_index=1,
			description="The counter's search key."),
	],
}


# --------------------------------------------------------------------------
# Selling. The counter stamp is what ties a bill to a till and a day.
# --------------------------------------------------------------------------
SELLING_FIELDS = {
	"Sales Invoice": [
		_field("tex_section", "A3-Tex Counter", "Section Break", COUNTER_MODULE,
			insert_after="po_no", collapsible=1),
		# `ignore_user_permissions` on all three, and it is not optional.
		#
		# `apply_strict_user_permissions` is on, and ERPNext gives every employee a
		# User Permission on their own Employee record. A Link to Employee on the
		# invoice therefore becomes an access rule: a manager would be unable to
		# read a bill anybody else rang up — which breaks the day-close review, the
		# returns lookup and the reports, all with a bare PermissionError.
		#
		# These fields record *who served*, not who may look. The shop is scoped by
		# `branch`, which is the dimension that should decide.
		_field("tex_counter", "Counter", "Link", COUNTER_MODULE, options="POS Profile",
			insert_after="tex_section", read_only=1, no_copy=1,
			ignore_user_permissions=1),
		_field("tex_pos_opening_entry", "Counter Session", "Link", COUNTER_MODULE,
			options="POS Opening Entry", insert_after="tex_counter", read_only=1, no_copy=1,
			in_standard_filter=1, ignore_user_permissions=1,
			description="Which till and which day this bill belongs to. Day-close sums on it."),
		_field("tex_cashier", "Cashier", "Link", COUNTER_MODULE, options="Employee",
			insert_after="tex_pos_opening_entry", read_only=1, no_copy=1,
			ignore_user_permissions=1),
		# Which floor customer this bill was rung up for. `no_copy`, so a return
		# made from the bill does not claim the session a second time.
		_field("tex_sales_session", "Floor Session", "Link", RETAIL_MODULE,
			options="Tex Sales Session", insert_after="tex_cashier", read_only=1, no_copy=1,
			ignore_user_permissions=1,
			description="The tablet basket this bill came from. Billing it closes the session."),
		_field("tex_selling_col", "", "Column Break", COUNTER_MODULE,
			insert_after="tex_sales_session"),
		_field("tex_return_reason", "Return Reason", "Link", RETAIL_MODULE,
			options="Tex Return Reason", insert_after="tex_selling_col",
			depends_on="eval:doc.is_return"),
		_field("tex_return_remarks", "Return Remarks", "Small Text", RETAIL_MODULE,
			insert_after="tex_return_reason", depends_on="eval:doc.is_return"),
		_field("tex_refund_mode", "Refund Mode", "Select", RETAIL_MODULE, options=REFUND_MODES,
			insert_after="tex_return_remarks", depends_on="eval:doc.is_return"),
		_field("tex_exchange_of", "Exchange Of", "Link", RETAIL_MODULE, options="Sales Invoice",
			insert_after="tex_refund_mode", read_only=1, no_copy=1,
			description="On a fresh bill raised in an exchange: the return it settles against."),
		_field("tex_window_override_by", "Return Window Overridden By", "Link", RETAIL_MODULE,
			options="User", insert_after="tex_exchange_of", read_only=1, no_copy=1),
	],
	"Sales Invoice Item": [
		_field("tex_size", "Size", "Data", RETAIL_MODULE, insert_after="item_name",
			read_only=1, fetch_from="item_code.tex_size", print_hide=0),
		_field("tex_colour", "Colour", "Data", RETAIL_MODULE, insert_after="tex_size",
			read_only=1, fetch_from="item_code.tex_colour", print_hide=0),
		_field("tex_return_to_damaged", "Return to Damaged", "Check", RETAIL_MODULE,
			insert_after="tex_colour", print_hide=1,
			description="This piece came back unsellable and goes to the damaged shelf."),
	],
}


# --------------------------------------------------------------------------
# Buying. Retail price is set when the goods land, which is how a cloth shop
# actually works.
# --------------------------------------------------------------------------
_BUYING_LINE_FIELDS = [
	_field("tex_mrp", "MRP", "Currency", PURCHASE_MODULE, insert_after="rate"),
	_field("tex_selling_rate", "Selling Rate", "Currency", PURCHASE_MODULE, insert_after="tex_mrp",
		description="What this will be sold at. Published as an Item Price when the goods are received."),
	_field("tex_margin_percent", "Margin %", "Percent", PURCHASE_MODULE,
		insert_after="tex_selling_rate", read_only=1, print_hide=1),
	_field("tex_size", "Size", "Data", PURCHASE_MODULE, insert_after="item_name",
		read_only=1, fetch_from="item_code.tex_size"),
	_field("tex_colour", "Colour", "Data", PURCHASE_MODULE, insert_after="tex_size",
		read_only=1, fetch_from="item_code.tex_colour"),
]

_BUYING_HEAD_FIELDS = [
	_field("tex_return_section", "A3-Tex Return", "Section Break", PURCHASE_MODULE,
		insert_after="is_return", collapsible=1, depends_on="eval:doc.is_return"),
	_field("tex_return_reason", "Reason", "Select", PURCHASE_MODULE,
		options=PURCHASE_RETURN_REASONS, insert_after="tex_return_section",
		depends_on="eval:doc.is_return"),
	_field("tex_return_remarks", "Remarks", "Small Text", PURCHASE_MODULE,
		insert_after="tex_return_reason", depends_on="eval:doc.is_return"),
	_field("tex_purchase_return", "Purchase Return", "Link", PURCHASE_MODULE,
		options="Tex Purchase Return", insert_after="tex_return_remarks",
		read_only=1, no_copy=1, depends_on="eval:doc.is_return"),
	_field("tex_labels_printed", "Labels Printed", "Check", PURCHASE_MODULE,
		insert_after="tex_purchase_return", read_only=1, no_copy=1, print_hide=1),
]

BUYING_FIELDS = {
	"Purchase Invoice": list(_BUYING_HEAD_FIELDS),
	"Purchase Receipt": list(_BUYING_HEAD_FIELDS),
	"Purchase Invoice Item": list(_BUYING_LINE_FIELDS),
	"Purchase Receipt Item": list(_BUYING_LINE_FIELDS),
	"Purchase Order Item": [
		_field("tex_mrp", "MRP", "Currency", PURCHASE_MODULE, insert_after="rate"),
		_field("tex_selling_rate", "Selling Rate", "Currency", PURCHASE_MODULE,
			insert_after="tex_mrp"),
		_field("tex_margin_percent", "Margin %", "Percent", PURCHASE_MODULE,
			insert_after="tex_selling_rate", read_only=1, print_hide=1),
		_field("tex_size", "Size", "Data", PURCHASE_MODULE, insert_after="item_name",
			read_only=1, fetch_from="item_code.tex_size"),
		_field("tex_colour", "Colour", "Data", PURCHASE_MODULE, insert_after="tex_size",
			read_only=1, fetch_from="item_code.tex_colour"),
	],
}


ALL_FIELD_GROUPS = [
	COUNTER_FIELDS,
	ITEM_FIELDS,
	PARTY_FIELDS,
	SELLING_FIELDS,
	BUYING_FIELDS,
]


def run():
	"""Create every custom field this app owns. Idempotent.

	Fields are skipped when their doctype is missing, so an app removed after
	installation degrades instead of breaking migrate.
	"""
	_ensure_shared_branch_field()

	for group in ALL_FIELD_GROUPS:
		create_custom_fields(_installed_only(group), ignore_validate=True, update=True)

	_ensure_customer_mobile()
	_tag_module()
	_add_indexes()


def _ensure_shared_branch_field():
	"""Create `custom_branch` only where it is missing.

	The name is deliberately unprefixed because it is the documented join key,
	which also means a sibling app on a shared bench may already own the record.
	Re-creating it would steal the module tag and re-point the description; this
	leaves an existing one exactly as it found it.
	"""
	missing = {}
	for doctype, fields in BRANCH_BACKREF_FIELDS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		if frappe.db.exists("Custom Field", {"dt": doctype, "fieldname": "custom_branch"}):
			continue
		missing[doctype] = fields

	if missing:
		create_custom_fields(missing, ignore_validate=True, update=False)


def _ensure_customer_mobile():
	"""Give Customer a mobile column only if nothing on this site already has one.

	`api/customer.py` resolves whichever name is present, so a shared bench keeps
	one column and one answer to "who is 98470...?".
	"""
	if frappe.db.has_column("Customer", "a3_mobile_no"):
		return
	create_custom_fields(_installed_only(CUSTOMER_MOBILE_FIELD), ignore_validate=True, update=True)


def _installed_only(group: dict) -> dict:
	"""The part of a field group whose doctypes exist on this site."""
	return {
		doctype: fields for doctype, fields in group.items()
		if frappe.db.exists("DocType", doctype)
	}


def _add_indexes():
	"""Indexes the counter flows lean on."""
	targets = [
		("Sales Invoice", ["tex_pos_opening_entry"]),
		# Bills lists a shop's whole book, newest first, so the shop and the day
		# are read together on every page of it.
		("Sales Invoice", ["branch", "posting_date"]),
		("Item", ["tex_style_code"]),
	]
	if frappe.db.has_column("Customer", "tex_mobile_no"):
		targets.append(("Customer", ["tex_mobile_no"]))

	for doctype, columns in targets:
		try:
			frappe.db.add_index(doctype, columns)
		except Exception:
			# Index already present, or the column has not been created yet.
			pass


def _tag_module():
	"""Ensure every field we own carries an A3 Tex module."""
	fieldnames = set()
	for group in [*ALL_FIELD_GROUPS, CUSTOMER_MOBILE_FIELD]:
		for fields in group.values():
			fieldnames.update(field["fieldname"] for field in fields)

	for name in frappe.get_all(
		"Custom Field",
		filters={"fieldname": ["in", list(fieldnames)], "module": ["in", [None, ""]]},
		pluck="name",
	):
		frappe.db.set_value("Custom Field", name, "module", OPS_MODULE, update_modified=False)
