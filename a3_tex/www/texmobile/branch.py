# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Which shop are you in today — /texmobile/branch.

A shell. The shops come from `api/floor.shops`, and the choice goes back to
`api/floor.choose_branch`, which checks it.
"""

import frappe

no_cache = 1


def get_context(context):
	from a3_tex.api.floor import shops
	from a3_tex.www.texmobile import floor_context

	context = floor_context(context, "branch", need_shop=False)
	context.shops = shops()
	return context
