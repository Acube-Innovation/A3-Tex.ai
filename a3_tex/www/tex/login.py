# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Shop sign-in — /tex/login.

The form posts to this page and the session is opened server-side, so signing in
never depends on JavaScript, a fetch polyfill or a CSRF header. A shop-floor app
has to work on whatever browser is on the counter.

Rate limiting is per IP *and* per username. Per IP alone means one person
mistyping their password locks out the whole shop, which share one connection.
"""

import frappe
from frappe import _
from frappe.utils import cint

no_cache = 1

MAX_ATTEMPTS_PER_IP = 30
MAX_ATTEMPTS_PER_USER = 10
ATTEMPT_WINDOW_SECONDS = 900


def get_context(context):
	from a3_tex.api.staff import HOME_PAGE, portal_employee
	from a3_tex.www.tex import APP_NAME, asset_version

	context.asset_v = asset_version()
	context.no_cache = 1
	context.app_name = APP_NAME
	context.company = frappe.db.get_single_value("Global Defaults", "default_company") or APP_NAME
	context.home_page = HOME_PAGE
	context.error = None
	context.username = ""

	# Already signed in as shop staff? Go straight in.
	if frappe.session.user != "Guest" and portal_employee():
		frappe.local.flags.redirect_location = HOME_PAGE
		raise frappe.Redirect

	# Signed in as somebody who does not belong here — say so, rather than
	# failing silently when they type their own credentials over the top.
	context.other_session = frappe.session.user if frappe.session.user != "Guest" else ""

	if frappe.local.request.method == "POST":
		_sign_in(context)

	return context


def _sign_in(context, destination=None):
	"""Authenticate the posted form. `/texmobile/login` shares this, limits and all,
	and passes where its own people should land next."""
	username = (frappe.form_dict.get("usr") or "").strip()
	password = frappe.form_dict.get("pwd") or ""
	context.username = username

	if not username or not password:
		context.error = _("Enter your email and password.")
		return

	if _too_many_attempts(username):
		context.error = _("Too many tries. Wait a few minutes and start again.")
		return

	try:
		frappe.local.login_manager.authenticate(user=username, pwd=password)
		frappe.local.login_manager.post_login()
	except frappe.AuthenticationError:
		_record_attempt(username)
		context.error = _("That email and password do not match.")
		return
	except frappe.SecurityException:
		context.error = _("This account is locked. Ask your shop manager.")
		return

	frappe.local.flags.redirect_location = destination or _destination()
	raise frappe.Redirect


def _destination() -> str:
	"""Shop staff land in the app; anyone else goes where they belong."""
	from a3_tex.api.staff import HOME_PAGE, portal_employee

	if portal_employee():
		return HOME_PAGE
	if frappe.db.get_value("User", frappe.session.user, "user_type") == "System User":
		return "/app"
	return "/tex"


def _ip_key() -> str:
	return f"a3_tex_login:{getattr(frappe.local, 'request_ip', 'unknown')}"


def _user_key(username: str) -> str:
	return f"a3_tex_login_user:{(username or '').lower()}"


def _too_many_attempts(username: str) -> bool:
	cache = frappe.cache()
	return (
		cint(cache.get_value(_ip_key())) >= MAX_ATTEMPTS_PER_IP
		or cint(cache.get_value(_user_key(username))) >= MAX_ATTEMPTS_PER_USER
	)


def _record_attempt(username: str):
	cache = frappe.cache()
	for key in (_ip_key(), _user_key(username)):
		cache.set_value(key, cint(cache.get_value(key)) + 1,
		                expires_in_sec=ATTEMPT_WINDOW_SECONDS)
