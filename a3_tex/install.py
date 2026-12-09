# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Install-time hooks.

`before_install` runs *before* the DocType sync, which is the only safe place to
create the Roles that our DocType permission rows link to — a missing Role makes
`sync_for()` fail with a link validation error on a fresh site.

Every role name is prefixed. A3-Tex has a site of its own today, so nothing
collides; the prefix is what keeps that true if the app is ever installed beside
A3 Retail or A3 Optic on one bench. Sharing a single Role record means sharing
one `desk_access` flag, and that is how a locked-down counter quietly gets the
desk back. `tests/test_tex.py` asserts the prefix.
"""

import frappe

# `desk_access` decides where a role's holders work. Shop-floor roles are 0 so
# their accounts become Website Users and the app at /tex is the only way in;
# head-office roles keep the desk.
A3_TEX_ROLES = [
	{"role_name": "A3 Tex Admin", "desk_access": 1},
	{"role_name": "Tex Accounts", "desk_access": 1},
	{"role_name": "Tex Branch Manager", "desk_access": 0},
	{"role_name": "Tex Cashier", "desk_access": 0},
	{"role_name": "Tex Salesperson", "desk_access": 0},
	{"role_name": "Tex Purchase Officer", "desk_access": 0},
	{"role_name": "Tex Store Keeper", "desk_access": 0},
	{"role_name": "A3 Tex Staff", "desk_access": 0},
]


def create_roles():
	"""Idempotently create the A3-Tex roles."""
	for role in A3_TEX_ROLES:
		if frappe.db.exists("Role", role["role_name"]):
			continue
		doc = frappe.new_doc("Role")
		doc.update(role)
		doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True)


def before_install():
	create_roles()
	frappe.db.commit()


def after_install():
	from a3_tex.setup.install_defaults import run as install_defaults

	create_roles()
	install_defaults()
	frappe.db.commit()


def after_migrate():
	"""Keep roles and defaults in sync on every `bench migrate`."""
	from a3_tex.setup.install_defaults import run as install_defaults

	create_roles()
	install_defaults()


def before_tests():
	"""Prepare the site for `bench run-tests --app a3_tex`.

	`skip_test_records` stops Frappe from auto-creating ERPNext's `_Test *`
	dependency records for every link field it finds on our doctypes; those
	records fail india_compliance's GST validation. Our tests build the fixtures
	they need instead.
	"""
	from a3_tex.setup.install_defaults import run as install_defaults

	frappe.flags.skip_test_records = True

	create_roles()
	install_defaults()
	frappe.db.commit()
