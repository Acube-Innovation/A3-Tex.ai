# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Floor sign-in — /texmobile/login.

The form posts to this page, like /tex/login, so signing in on a tablet never
depends on JavaScript. Next stop is the shop picker.
"""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.www.texmobile import login_context

	return login_context(context)
