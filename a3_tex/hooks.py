app_name = "a3_tex"
app_title = "A3-Tex.AI"
app_publisher = "Acube Innovations Pvt Ltd"
app_description = "Textile and garment shop management for ERPNext"
app_email = "saaspurchases@acube.co"
app_license = "mit"

# What this app cannot run without.
#
# erpnext: Item, Item Variant, Customer, Supplier, Sales Invoice, Purchase
#   Order/Receipt/Invoice, Stock Entry, Bin, Stock Ledger Entry, POS Profile,
#   POS Opening Entry — the ledgers and masters this app is a layer over.
# india_compliance: GST accounts and tax templates, HSN codes, GSTIN on parties,
#   place of supply. The textile rate slabs are seeded on top of its machinery.
#
# Each setup module still skips whatever is missing rather than throwing, so an
# app removed after installation degrades instead of breaking migrate.
# Named by app, not by repository: `frappe.installer.parse_app_name` turns
# "resilient-tech/india-compliance" into the repo name; the app it installs is
# called "india_compliance". A bare app name is matched directly and is what
# actually works.
required_apps = ["frappe/erpnext", "india_compliance"]

# Modules owned by this app.
A3_TEX_MODULES = [
	"A3 Tex Retail",
	"A3 Tex Counter",
	"A3 Tex Purchase",
	"A3 Tex Catalogue",
	"A3 Tex Inventory",
	"A3 Tex Operations",
	"A3 Tex Dashboard",
]

# ---------------------------------------------------------------------------
# Includes
# ---------------------------------------------------------------------------
# The shop app under /tex is a standalone document and loads its own assets by
# path; only the desk needs anything global.
app_include_css = "/assets/a3_tex/css/a3_tex_desk.css"

# ---------------------------------------------------------------------------
# Install
# ---------------------------------------------------------------------------
before_install = "a3_tex.install.before_install"
after_install = "a3_tex.install.after_install"
after_migrate = "a3_tex.install.after_migrate"
before_tests = "a3_tex.install.before_tests"

# ---------------------------------------------------------------------------
# Fixtures — deliberately none.
#
# Every customisation this app owns is built by a `setup/` module on install and
# again on every migrate. Exporting the same records as fixtures would give each
# of them two sources that drift apart, and some are tenant-shaped: letter heads
# are generated per shop. `tests/test_tex.py` asserts the hook stays empty.
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Permissions — branch isolation on list views and reports.
# ---------------------------------------------------------------------------
permission_query_conditions = {
	"Tex Branch Profile": "a3_tex.utils.permissions.tex_branch_profile_query",
	"Tex Counter Closing": "a3_tex.utils.permissions.tex_counter_closing_query",
	"Tex Held Bill": "a3_tex.utils.permissions.tex_held_bill_query",
	"Tex Purchase Return": "a3_tex.utils.permissions.tex_purchase_return_query",
	"Tex Sales Session": "a3_tex.utils.permissions.tex_sales_session_query",
}

# ---------------------------------------------------------------------------
# Document events
# ---------------------------------------------------------------------------
doc_events = {
	# Every transaction that has a `branch` field gets one filled in. ERPNext's
	# own mappers leave it blank, and a blank shop is a document nobody's report
	# can see.
	"*": {
		"before_validate": "a3_tex.overrides.transactions.stamp_branch",
	},
	"Item": {
		"validate": "a3_tex.overrides.item.validate",
	},
	# The margin is recomputed on every buying document, because most of them are
	# mapped from the one before rather than typed.
	"Purchase Order": {"validate": "a3_tex.overrides.buying.set_margins"},
	"Purchase Receipt": {"validate": "a3_tex.overrides.buying.set_margins"},
	"Purchase Invoice": {"validate": "a3_tex.overrides.buying.set_margins"},
	"Sales Invoice": {
		# Stamp the till on the way in, whatever route made the bill, so one can
		# never exist un-stamped.
		"validate": "a3_tex.api.pos.stamp_session",
		# No till open, no bill — otherwise a sale exists that the day-close would
		# never count. A bill rung up for a floor customer closes their tablet
		# session; cancelling it puts them back in the counter's list.
		"on_submit": [
			"a3_tex.api.counter.on_invoice_submit",
			"a3_tex.a3_tex_retail.doctype.tex_sales_session.tex_sales_session.on_invoice_submit",
		],
		"on_cancel": [
			"a3_tex.api.counter.on_invoice_cancel",
			"a3_tex.a3_tex_retail.doctype.tex_sales_session.tex_sales_session.on_invoice_cancel",
		],
	},
}

# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------
scheduler_events = {
	"daily": [
		# A card reading "Sold today" has to mean today, not the day it was built.
		"a3_tex.setup.dashboards.refresh_today",
	],
	"hourly": [
		# Nags about a till left open overnight. Never closes one by itself:
		# nobody but the person who counted it may say what was in a drawer.
		"a3_tex.api.counter.flag_stale_sessions",
	],
}

# ---------------------------------------------------------------------------
# Jinja — what the print formats call
# ---------------------------------------------------------------------------
jinja = {
	"methods": [
		"a3_tex.print_helpers.tex_barcode",
		"a3_tex.print_helpers.tex_money",
		"a3_tex.print_helpers.tex_words",
		"a3_tex.print_helpers.tex_qty",
		"a3_tex.print_helpers.tex_branch_profile",
		"a3_tex.print_helpers.tex_company_name",
		"a3_tex.print_helpers.tex_setting",
		"a3_tex.print_helpers.tex_counter_code",
		"a3_tex.print_helpers.tex_posted_at",
		"a3_tex.print_helpers.tex_rate_summary",
		"a3_tex.print_helpers.tex_hsn_summary",
		"a3_tex.print_helpers.tex_label_rows",
		"a3_tex.print_helpers.tex_style_runs",
	],
}
