# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The role/permission matrix, applied as Custom DocPerms.

C create · R read · U write · D delete · S submit/cancel/amend · L select-only

Doctypes that do not exist on this site are skipped, so the app installs whether
or not every sibling app is present.

`L` matters more than it looks. `erpnext/accounts/party.py::account_perm_check`
refuses to price an invoice unless the caller holds `select` or `read` on
Account, so every counter role needs select on Account and Cost Center — and
only select, so a cashier can have an account chosen for them and never open the
ledger.
"""

import frappe
from frappe.permissions import add_permission, update_permission_property

PTYPE_MAP = {
	"C": ("create",),
	"R": ("read",),
	"U": ("write",),
	"D": ("delete",),
	"S": ("submit", "cancel", "amend"),
	"L": ("select",),
}

ADMIN = "A3 Tex Admin"
ACCOUNTS = "Tex Accounts"
MANAGER = "Tex Branch Manager"
CASHIER = "Tex Cashier"
SELLER = "Tex Salesperson"
BUYER = "Tex Purchase Officer"
KEEPER = "Tex Store Keeper"

PERMISSION_MATRIX: dict[str, dict[str, str]] = {
	# ------------------------------------------------------------- our own
	"Tex Branch Profile": {
		ADMIN: "CRUD", MANAGER: "R", ACCOUNTS: "R",
		CASHIER: "R", SELLER: "R", BUYER: "R", KEEPER: "R",
	},
	"A3 Tex Settings": {
		ADMIN: "CRU", MANAGER: "RU", ACCOUNTS: "R",
	},
	"Tex Counter Closing": {
		ADMIN: "CRUDS", ACCOUNTS: "CRUDS", MANAGER: "CRUS", CASHIER: "CRUS",
	},
	"Tex Held Bill": {
		ADMIN: "CRUD", MANAGER: "CRUD", CASHIER: "CRUD", SELLER: "CRUD",
	},
	# The floor's basket. A cashier reads it and marks it picked up; only the
	# floor makes and removes one.
	"Tex Sales Session": {
		ADMIN: "CRUD", MANAGER: "CRUD", SELLER: "CRUD", CASHIER: "RU", ACCOUNTS: "R",
	},
	"Tex Return Reason": {
		ADMIN: "CRUD", MANAGER: "R", CASHIER: "R", SELLER: "R",
	},
	"Tex Purchase Return": {
		ADMIN: "CRUDS", ACCOUNTS: "CRUS", MANAGER: "CRUS", BUYER: "CRUS", KEEPER: "CRU",
	},
	"Tex Fabric Type": {ADMIN: "CRUD", MANAGER: "R", BUYER: "R", SELLER: "R", CASHIER: "R"},
	"Tex Season": {ADMIN: "CRUD", MANAGER: "R", BUYER: "R", SELLER: "R", CASHIER: "R"},
	"Tex Size Chart": {ADMIN: "CRUD", MANAGER: "R", BUYER: "R", SELLER: "R", CASHIER: "R"},

	# --------------------------------------------------------- the counter
	"POS Profile": {
		ADMIN: "CRUD", MANAGER: "CRU", ACCOUNTS: "R",
		CASHIER: "R", SELLER: "R",
	},
	"POS Opening Entry": {
		ADMIN: "CRUDS", ACCOUNTS: "CRUDS", MANAGER: "CRUS", CASHIER: "CRUS",
	},
	"Mode of Payment": {
		ADMIN: "CRUD", ACCOUNTS: "CRU", MANAGER: "R", CASHIER: "R", SELLER: "R",
	},

	# ---------------------------------------------------------- selling
	"Sales Invoice": {
		ADMIN: "CRUDS", ACCOUNTS: "CRUDS", MANAGER: "CRUS",
		CASHIER: "CRUS", SELLER: "CRU",
	},
	"Customer": {
		ADMIN: "CRUD", ACCOUNTS: "CRU", MANAGER: "CRU",
		CASHIER: "CRU", SELLER: "CRU", BUYER: "R",
	},
	"Sales Person": {
		ADMIN: "CRUD", MANAGER: "CRU", ACCOUNTS: "R", CASHIER: "R", SELLER: "R",
	},

	# ---------------------------------------------------------- buying
	# A shop manager buys. In a chain this small the manager and the purchase
	# officer are frequently the same person, and a manager who cannot add the
	# mill they are standing in front of will add it through the desk instead.
	"Supplier": {
		ADMIN: "CRUD", ACCOUNTS: "CRU", BUYER: "CRU", MANAGER: "CRU", KEEPER: "R",
	},
	"Purchase Order": {
		ADMIN: "CRUDS", ACCOUNTS: "CRUS", BUYER: "CRUS", MANAGER: "CRUS", KEEPER: "R",
	},
	"Purchase Receipt": {
		ADMIN: "CRUDS", ACCOUNTS: "CRUS", BUYER: "CRUS", MANAGER: "CRUS", KEEPER: "CRU",
	},
	"Purchase Invoice": {
		ADMIN: "CRUDS", ACCOUNTS: "CRUDS", BUYER: "CRUS", MANAGER: "CRUS", KEEPER: "R",
	},
	"Landed Cost Voucher": {
		ADMIN: "CRUDS", ACCOUNTS: "CRUS", BUYER: "CRUS",
	},

	# ---------------------------------------------------------- stock
	"Item": {
		ADMIN: "CRUD", MANAGER: "CRU", BUYER: "CRU",
		KEEPER: "R", CASHIER: "R", SELLER: "R", ACCOUNTS: "R",
	},
	"Item Price": {
		ADMIN: "CRUD", MANAGER: "CRU", BUYER: "CRU",
		KEEPER: "R", CASHIER: "R", SELLER: "R",
	},
	"Item Attribute": {
		ADMIN: "CRUD", MANAGER: "R", BUYER: "R", KEEPER: "R", CASHIER: "R", SELLER: "R",
	},
	"Item Group": {
		ADMIN: "CRUD", MANAGER: "R", BUYER: "R", KEEPER: "R", CASHIER: "R", SELLER: "R",
	},
	"Brand": {
		ADMIN: "CRUD", MANAGER: "CRU", BUYER: "CRU", CASHIER: "R", SELLER: "R", KEEPER: "R",
	},
	"Stock Entry": {
		ADMIN: "CRUDS", MANAGER: "CRUS", KEEPER: "CRUS", BUYER: "CRU", ACCOUNTS: "R",
	},
	"Stock Reconciliation": {
		ADMIN: "CRUDS", MANAGER: "CRUS", KEEPER: "CRUS", ACCOUNTS: "R",
	},
	"Material Request": {
		ADMIN: "CRUDS", MANAGER: "CRUS", KEEPER: "CRUS", BUYER: "CRUS", ACCOUNTS: "R",
	},
	"Bin": {ADMIN: "R", MANAGER: "R", KEEPER: "R", BUYER: "R", CASHIER: "R", SELLER: "R"},
	"Stock Ledger Entry": {ADMIN: "R", MANAGER: "R", KEEPER: "R", BUYER: "R", ACCOUNTS: "R"},
	"Warehouse": {
		ADMIN: "CRUD", MANAGER: "R", KEEPER: "R", BUYER: "R", CASHIER: "R", SELLER: "R",
	},
	"Batch": {
		ADMIN: "CRUD", MANAGER: "CRU", KEEPER: "CRU", BUYER: "CRU", CASHIER: "R", SELLER: "R",
	},
	# Selling a batched item — which every fabric is, because a dye lot is what
	# tells two cuts apart — makes ERPNext raise a Serial and Batch Bundle, and it
	# saves that document *without* `ignore_permissions`. Without these rows a
	# cashier can sell a shirt and not a metre of cloth, and the refusal names a
	# doctype nobody at the counter has heard of.
	"Serial and Batch Bundle": {
		ADMIN: "CRUDS", MANAGER: "CRUS", ACCOUNTS: "CRUS",
		CASHIER: "CRUS", SELLER: "CRUS", KEEPER: "CRUS", BUYER: "CRUS",
	},
	"Serial and Batch Entry": {
		ADMIN: "CRUD", MANAGER: "CRU", CASHIER: "CRU", SELLER: "CRU",
		KEEPER: "CRU", BUYER: "CRU",
	},
	"Branch": {
		ADMIN: "CRUD", MANAGER: "R", ACCOUNTS: "R",
		CASHIER: "R", SELLER: "R", BUYER: "R", KEEPER: "R",
	},
	"Employee": {
		ADMIN: "CRUD", MANAGER: "R", ACCOUNTS: "R", CASHIER: "R", SELLER: "R",
	},

	# ---------------------------------------------------------- accounting
	# The counter never opens the books. `Journal Entry` is written by
	# `Tex Counter Closing` with `ignore_permissions` behind a role check; the
	# manager may read the one their day-close produced.
	"Journal Entry": {ADMIN: "CRUDS", ACCOUNTS: "CRUDS", MANAGER: "R"},
	# A cashier physically takes and hands back money, so recording a payment is
	# squarely their job — an exchange that needs a top-up creates one.
	"Payment Entry": {ADMIN: "CRUDS", ACCOUNTS: "CRUDS", MANAGER: "CRUS", CASHIER: "CRUS"},
	"Item Tax Template": {ADMIN: "CRUD", ACCOUNTS: "CRU", MANAGER: "R", BUYER: "R"},
	"Sales Taxes and Charges Template": {ADMIN: "CRUD", ACCOUNTS: "CRU", MANAGER: "R", CASHIER: "R"},
	"Purchase Taxes and Charges Template": {ADMIN: "CRUD", ACCOUNTS: "CRU", BUYER: "R"},
	"Price List": {ADMIN: "CRUD", ACCOUNTS: "R", MANAGER: "R", BUYER: "R", CASHIER: "R", SELLER: "R"},

	# Select only — enough to price an invoice, not enough to read a ledger.
	"Account": {MANAGER: "L", CASHIER: "L", SELLER: "L", BUYER: "L", KEEPER: "L"},
	"Cost Center": {MANAGER: "L", CASHIER: "L", SELLER: "L", BUYER: "L", KEEPER: "L"},
	"Company": {MANAGER: "L", CASHIER: "L", SELLER: "L", BUYER: "L", KEEPER: "L"},
}


def run(verbose: bool = False) -> int:
	"""Apply the whole matrix. Doctypes that do not exist here are skipped."""
	applied = 0
	for doctype, roles in PERMISSION_MATRIX.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		for role, flags in roles.items():
			if not frappe.db.exists("Role", role):
				continue
			_apply(doctype, role, flags)
			applied += 1

	frappe.clear_cache()
	if verbose:
		print(f"applied {applied} role permissions")
	return applied


def _apply(doctype: str, role: str, flags: str, permlevel: int = 0):
	"""Grant exactly `flags` to `role` on `doctype` (never revokes other roles)."""
	if not frappe.db.exists("Custom DocPerm",
	                        {"parent": doctype, "role": role, "permlevel": permlevel}):
		add_permission(doctype, role, permlevel)

	wanted = set()
	for flag in flags.upper():
		wanted.update(PTYPE_MAP.get(flag, ()))

	# Read is implied by every other permission — but not by select, which exists
	# precisely to let a role reference a record it may not open.
	if wanted - {"select"}:
		wanted.add("read")

	for ptype in ("read", "write", "create", "delete", "submit", "cancel", "amend", "select"):
		update_permission_property(doctype, role, permlevel, ptype,
		                           1 if ptype in wanted else 0, validate=False)

	desk = 1 if wanted - {"select"} else 0
	for ptype in ("report", "export", "print", "email", "share"):
		update_permission_property(doctype, role, permlevel, ptype, desk, validate=False)
