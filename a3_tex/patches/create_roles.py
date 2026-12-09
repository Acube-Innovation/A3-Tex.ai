# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Create the A3-Tex roles on a site that has the app but not yet the roles.

`before_install` covers a fresh install. This covers the site that was migrated
onto a build where a role was added, and runs in `pre_model_sync` for the same
reason `before_install` does: permission rows link to Roles.
"""

from a3_tex.install import create_roles


def execute():
	create_roles()
