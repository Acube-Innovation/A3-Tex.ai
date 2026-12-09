# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Sign out of the tablet — /texmobile/logout. Forgets the shop too."""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.www.texmobile import sign_out

	sign_out()
