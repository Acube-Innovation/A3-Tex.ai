# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Shared helpers for the floor app — /texmobile, the tablet a salesperson
carries round the racks.

Every page is a shell, exactly as under /tex: guard, context, render. No
queries, no business logic; that is `api/floor.py`. The guard asks two things
/tex does not: does this account work the floor, and has it said which shop it
is standing in today.
"""

import frappe

LOGIN = "/texmobile/login"
CHOOSE_SHOP = "/texmobile/branch"
HOME = "/texmobile/home"


def floor_context(context, active: str, need_shop: bool = True):
	"""The guard and the context every floor page shares."""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import company
	from a3_tex.api.floor import chosen_branch, floor_staff, whoami
	from a3_tex.www.tex import APP_NAME, asset_version, initials

	context.asset_v = asset_version()
	context.no_cache = 1

	if frappe.session.user == "Guest" or not floor_staff():
		go(LOGIN)
	if need_shop and not chosen_branch():
		go(CHOOSE_SHOP)

	context.me = whoami()
	context.app_name = APP_NAME
	context.company = company() or APP_NAME
	context.initials = initials(context.me["employee_name"])
	context.active = active
	context.csrf_token = frappe.sessions.get_csrf_token()
	frappe.db.commit()
	return context


def login_context(context):
	"""The tablet's front door. Shares /tex's sign-in — its rate limits included."""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import company
	from a3_tex.api.floor import floor_staff
	from a3_tex.www.tex import APP_NAME, asset_version
	from a3_tex.www.tex.login import _sign_in

	context.asset_v = asset_version()
	context.no_cache = 1
	context.app_name = APP_NAME
	context.company = company() or APP_NAME
	context.error = None
	context.username = ""
	context.signed_out = bool(frappe.form_dict.get("bye"))

	if frappe.session.user != "Guest" and floor_staff():
		go(CHOOSE_SHOP)

	context.other_session = frappe.session.user if frappe.session.user != "Guest" else ""

	if frappe.local.request.method == "POST":
		_sign_in(context, destination=CHOOSE_SHOP)
	return context


def entry():
	"""/texmobile — straight to wherever this person should be."""
	from a3_tex.api.floor import chosen_branch, floor_staff

	if frappe.session.user == "Guest" or not floor_staff():
		go(LOGIN)
	go(HOME if chosen_branch() else CHOOSE_SHOP)


def sign_out():
	"""Forget the shop, end the login, and leave the tablet at the door."""
	if frappe.session.user != "Guest":
		from a3_tex.api.floor import forget_shop

		forget_shop()
		frappe.local.login_manager.logout()
		frappe.db.commit()
	go(LOGIN + "?bye=1")


def go(path: str):
	frappe.local.flags.redirect_location = path
	raise frappe.Redirect
