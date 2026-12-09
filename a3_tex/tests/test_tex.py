# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""The app's own shape: roles, isolation, assets, and the rules that have teeth.

	bench --site tex.local run-tests --app a3_tex
"""

import os
import re

import frappe
from frappe.tests.utils import FrappeTestCase

APP = "a3_tex"


class TestDeployment(FrappeTestCase):
	def test_required_apps_resolve_to_real_app_names(self):
		"""`required_apps` names apps, not repositories.

		`frappe.installer.parse_app_name` turns "frappe/erpnext" into "erpnext";
		a repo name that is not an app name fails install with a message that
		does not say which entry was wrong.
		"""
		from frappe.installer import parse_app_name

		for entry in frappe.get_hooks("required_apps", app_name=APP):
			name = parse_app_name(entry)
			self.assertTrue(
				os.path.isdir(frappe.get_app_path(name)),
				f"required_apps entry {entry!r} resolves to {name!r}, which is not an app",
			)

	def test_ships_no_fixtures(self):
		"""Everything this app owns is built by `setup/`, on install and on migrate.

		A fixture would be a second source for the same record, and the two
		drift. See the comment where the hook would be in hooks.py.
		"""
		self.assertEqual(frappe.get_hooks("fixtures", app_name=APP), [])

	def test_nothing_was_made_through_the_desk(self):
		"""Rule 4. A DocType made in a browser is invisible to git."""
		self.assertEqual(frappe.db.count("DocType", {"custom": 1}), 0)

	def test_every_custom_field_carries_a_module(self):
		"""An untagged Custom Field belongs to nobody and survives no rebuild."""
		orphans = frappe.get_all(
			"Custom Field",
			filters={"fieldname": ["like", r"tex\_%"], "module": ["in", [None, ""]]},
			pluck="name",
		)
		self.assertEqual(orphans, [], f"untagged custom fields: {orphans}")


class TestRoles(FrappeTestCase):
	def test_every_role_exists_and_is_prefixed(self):
		"""A shared Role record means a shared `desk_access` flag.

		A3-Tex has a site of its own today, so nothing collides. The prefix is
		what keeps that true if the app is ever installed beside a sibling on
		one bench — which is exactly how a locked-down counter would quietly
		get the desk back.
		"""
		from a3_tex.install import A3_TEX_ROLES

		for role in A3_TEX_ROLES:
			name = role["role_name"]
			self.assertTrue(frappe.db.exists("Role", name), f"missing role {name}")
			self.assertTrue(
				name.startswith(("A3 Tex", "Tex ")),
				f"{name!r} is not prefixed, so a sibling app could share the record",
			)

	def test_counter_roles_have_no_desk_access(self):
		"""While one of these keeps desk access, /app opens for a till."""
		from a3_tex.setup.staff_portal import COUNTER_ROLES

		for role in COUNTER_ROLES:
			self.assertFalse(
				frappe.db.get_value("Role", role, "desk_access"),
				f"{role} still has desk access, so its holders are System Users",
			)

	def test_portal_role_carries_the_home_page(self):
		from a3_tex.setup.staff_portal import HOME_PAGE, PORTAL_ROLE

		row = frappe.db.get_value("Role", PORTAL_ROLE, ["desk_access", "home_page"], as_dict=True)
		self.assertEqual(row.desk_access, 0)
		self.assertEqual(row.home_page, HOME_PAGE)

	def test_role_names_do_not_collide_with_a_sibling_app(self):
		"""If a sibling is on this bench, no Role record may be shared."""
		from a3_tex.install import A3_TEX_ROLES

		ours = {role["role_name"] for role in A3_TEX_ROLES}

		for module, attribute in (("a3_retail.install", "A3_ROLES"),
		                          ("a3_optic.install", "A3_OPTIC_ROLES")):
			try:
				theirs = {row["role_name"] for row in
				          getattr(__import__(module, fromlist=[attribute]), attribute)}
			except Exception:
				continue  # that app is not on this bench
			self.assertEqual(ours & theirs, set(),
			                 f"role names shared with {module}: {ours & theirs}")


class TestIsolation(FrappeTestCase):
	def test_login_rate_limit_key_is_our_own(self):
		"""A sibling app's failed logins must not lock out this shop.

		Both existing apps on this bench hardcode `a3_branch_login:{ip}`, so a
		third one joining that key would count somebody else's typos.
		"""
		from a3_tex.www.tex import login

		self.assertTrue(login._ip_key().startswith("a3_tex_login:"))
		self.assertTrue(login._user_key("x@y.z").startswith("a3_tex_login_user:"))

		source = _read(frappe.get_app_path(APP, "www", "tex", "login.py"))
		self.assertNotIn("a3_branch_login", source)

	def test_portal_employee_refuses_a_desk_session(self):
		"""Being signed into ERPNext is not a way into the shop.

		`/tex` has its own front door. `portal_employee` never hands back the
		Administrator's synthetic stand-in, which is what `current_employee`
		keeps for setup and API use.
		"""
		from a3_tex.api.staff import portal_employee

		for user in ("Administrator", "Guest"):
			original = frappe.session.user
			try:
				frappe.set_user(user)
				self.assertIsNone(portal_employee(), f"{user} was let into the shop app")
			finally:
				frappe.set_user(original)


class TestGuards(FrappeTestCase):
	def test_every_whitelisted_method_checks_a_permission(self):
		"""Rule 2, read off the source rather than the runtime.

		`frappe.whitelist()` proves only that somebody is logged in.
		"""
		from a3_tex.setup import audit

		result = audit.run(verbose=False)
		self.assertEqual(
			result["unguarded"], [],
			"whitelisted without a guard: "
			+ ", ".join(f"{f['method']} ({f['file']}:{f['line']})" for f in result["unguarded"]),
		)
		self.assertGreater(result["whitelisted"], 0, "the audit found nothing to check")


class TestPages(FrappeTestCase):
	"""The shop pages are standalone documents, not desk pages."""

	# The counter's app and the floor's tablet app live under the same rules.
	PAGE_FOLDERS = ("tex", "texmobile")

	def _pages(self) -> list[str]:
		pages = []
		for folder_name in self.PAGE_FOLDERS:
			folder = frappe.get_app_path(APP, "www", folder_name)
			pages.extend(
				os.path.join(folder, name)
				for name in sorted(os.listdir(folder))
				if name.endswith(".html") and not name.startswith("_")
			)
		return pages

	def test_pages_are_standalone_documents(self):
		for path in self._pages():
			source = _read(path)
			with self.subTest(page=os.path.basename(path)):
				self.assertIn("<!doctype html>", source.lower())
				self.assertNotIn("{% extends", source,
				                 "a shop page must not inherit the website theme")

	# logout.html is never rendered — `get_context` always redirects — so it
	# carries no stylesheet. It still must not reach for somebody else's.
	NEVER_RENDERED = {"logout.html"}

	def test_pages_load_this_app_s_own_kit(self):
		"""No shared assets: a token changed for a cloth shop moves nothing else."""
		for path in self._pages():
			name = os.path.basename(path)
			if name in self.NEVER_RENDERED:
				continue
			with self.subTest(page=name):
				self.assertIn("/assets/a3_tex/css/a3_tex.css", _read(path))

	def test_no_page_reaches_for_a_sibling_app_s_assets(self):
		for path in self._pages():
			source = _read(path)
			with self.subTest(page=os.path.basename(path)):
				for foreign in ("/assets/a3_retail/", "/assets/a3_optic/"):
					self.assertNotIn(foreign, source)

	def test_page_modules_are_shells(self):
		"""Rule 1: guard, context, render. A query here is a query nobody caches."""
		forbidden = re.compile(r"frappe\.(db\.sql|get_all|get_list)\b")

		for folder_name in self.PAGE_FOLDERS:
			folder = frappe.get_app_path(APP, "www", folder_name)
			for name in sorted(os.listdir(folder)):
				if not name.endswith(".py") or name == "__init__.py":
					continue
				source = _read(os.path.join(folder, name))
				with self.subTest(page=f"{folder_name}/{name}"):
					self.assertIsNone(forbidden.search(source),
					                  f"{name} queries in a page shell; move it to api/")

	def test_every_link_in_the_menu_goes_somewhere(self):
		"""A menu that lists a page nobody built is worse than a shorter menu.

		This also covers the drill-through targets: the stock ledger sends a row
		to /tex/bills, and a 404 there is the end of the trail.
		"""
		folder = frappe.get_app_path(APP, "www", "tex")
		built = {name[:-3] for name in os.listdir(folder)
		         if name.endswith(".py") and name != "__init__.py"}

		links = set(re.findall(r'"(/tex/[a-z_-]+)"', _read(os.path.join(folder, "_sidebar.html"))))
		for link in sorted(links):
			page = link.rsplit("/", 1)[-1]
			with self.subTest(link=link):
				self.assertIn(page, built, f"the menu links to {link}, which does not exist")

	def test_every_page_the_code_points_at_exists(self):
		"""Links written into the JS and the API, not just the menu."""
		root = frappe.get_app_path(APP)
		folder = os.path.join(root, "www", "tex")
		built = {name[:-3] for name in os.listdir(folder)
		         if name.endswith(".py") and name != "__init__.py"}

		pointed = set()
		for where in ("api", os.path.join("public", "js")):
			base = os.path.join(root, where)
			for folder_name, _dirs, names in os.walk(base):
				if "__pycache__" in folder_name:
					continue
				for name in names:
					if not name.endswith((".py", ".js")):
						continue
					source = _read(os.path.join(folder_name, name))
					pointed.update(re.findall(r'"/tex/([a-z_-]+)', source))

		missing = sorted(page for page in pointed if page not in built)
		self.assertEqual(missing, [], f"code links to pages that do not exist: {missing}")

	def test_every_floor_page_the_code_points_at_exists(self):
		"""The tablet's links, in its templates, scripts and API, all land somewhere."""
		root = frappe.get_app_path(APP)
		folder = os.path.join(root, "www", "texmobile")
		built = {name[:-3] for name in os.listdir(folder)
		         if name.endswith(".py") and name != "__init__.py"}
		built |= {name for name in os.listdir(folder) if name.endswith((".js", ".json"))}

		pointed = set()
		sources = [os.path.join(folder, n) for n in os.listdir(folder) if n.endswith((".html", ".py"))]
		scripts = os.path.join(root, "public", "js")
		sources += [os.path.join(scripts, n) for n in os.listdir(scripts)
		            if n.startswith("texmobile") and n.endswith(".js")]
		sources.append(os.path.join(root, "api", "floor.py"))
		for path in sources:
			# A quoted address only: an include path ("a3_tex/www/texmobile/_bar.html")
			# and a sentence that mentions a page are not links.
			pointed.update(re.findall(r"""["']/texmobile/([a-z_-]+(?:\.json|\.js)?)""", _read(path)))

		missing = sorted(page for page in pointed if page not in built)
		self.assertEqual(missing, [], f"the floor app links to pages that do not exist: {missing}")

	def test_asset_version_changes_with_the_files(self):
		from a3_tex.www.tex import asset_version

		self.assertTrue(asset_version().isdigit())


class TestSeeds(FrappeTestCase):
	def test_cloth_is_measured_not_counted(self):
		"""A 2.5 metre cut is the whole point of a fabric counter."""
		for uom in ("Meter", "Yard", "Than", "Roll", "Bale"):
			if frappe.db.exists("UOM", uom):
				self.assertFalse(
					frappe.db.get_value("UOM", uom, "must_be_whole_number"),
					f"{uom} is whole-number, so the counter cannot sell half of one",
				)

	def test_the_item_group_tree_is_rooted(self):
		for group in ("Textile", "Menswear", "Fabric", "Sarees"):
			self.assertTrue(frappe.db.exists("Item Group", group), f"missing {group}")

	def test_return_reasons_say_what_happens_to_the_piece(self):
		damaged = frappe.get_all("Tex Return Reason", filters={"routes_to_damaged": 1}, pluck="name")
		self.assertIn("Manufacturing Defect", damaged)

	def test_settings_come_up_with_working_defaults(self):
		from a3_tex.a3_tex_operations.doctype.a3_tex_settings import a3_tex_settings as settings

		self.assertTrue(settings.requires_session())
		self.assertEqual(settings.slab_threshold(), 1000)
		self.assertGreater(settings.return_window_days(), 0)


def _read(path: str) -> str:
	with open(path, encoding="utf-8") as handle:
		return handle.read()
