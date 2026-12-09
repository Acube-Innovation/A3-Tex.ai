# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Shared helpers for the standalone shop pages.

Every page under /tex is a shell: it guards the session, builds a context and
renders HTML. No queries, no business logic — that is `api/*`.
"""

import os

import frappe

# Every stylesheet and every page module. A token that only watched two named
# files would leave a browser holding yesterday's copy of a page module.
ASSET_FOLDERS = ("css", "js")

APP_NAME = "A3-Tex.AI"


def asset_version() -> str:
	"""A token that changes whenever this app's own CSS or JS changes.

	The shop pages link their stylesheet by path rather than through the desk's
	bundler, so without this a browser can hold a stale copy after the file on
	disk is fixed.
	"""
	if frappe.local.dev_server:
		return _stamp()

	if not hasattr(frappe.local, "a3_tex_asset_version"):
		frappe.local.a3_tex_asset_version = _stamp()
	return frappe.local.a3_tex_asset_version


def _stamp() -> str:
	newest = 0.0
	for folder in ASSET_FOLDERS:
		path = frappe.get_app_path("a3_tex", "public", folder)
		if not os.path.isdir(path):
			continue
		for name in os.listdir(path):
			if name.endswith((".css", ".js")):
				newest = max(newest, os.path.getmtime(os.path.join(path, name)))
	return str(int(newest))


def page_context(context, active: str):
	"""The guard and the context every shop page shares."""
	from a3_tex.api.staff import portal_employee, session_context

	context.asset_v = asset_version()
	context.no_cache = 1

	# A genuine shop login only. An ERPNext/desk session, the Administrator, or
	# a sibling app's staff account is sent to this app's own front door.
	if frappe.session.user == "Guest" or not portal_employee():
		frappe.local.flags.redirect_location = "/tex/login"
		raise frappe.Redirect

	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import company

	context.me = session_context()
	context.app_name = APP_NAME
	context.company = company() or APP_NAME
	context.initials = initials(context.me["employee_name"])
	context.active = active
	context.csrf_token = frappe.sessions.get_csrf_token()
	frappe.db.commit()
	return context


def counter_context(context, active: str):
	"""`page_context`, plus: you cannot be here without a till open.

	This is what makes "no session, no billing" true at the page as well as at
	the endpoint — a cashier sees the till screen rather than a POS that throws
	on the first click.
	"""
	context = page_context(context, active)

	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import requires_session
	from a3_tex.api.counter import _session

	if requires_session() and not _session(required=False):
		frappe.local.flags.redirect_location = "/tex/counter?open=1"
		raise frappe.Redirect

	return context


def initials(name: str) -> str:
	parts = [part for part in (name or "").split() if part]
	if not parts:
		return "AT"
	if len(parts) == 1:
		return parts[0][:2].upper()
	return (parts[0][0] + parts[-1][0]).upper()
