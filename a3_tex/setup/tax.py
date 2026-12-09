# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Textile GST: the rate that changes with the price.

Apparel and made-ups in India are **5% GST at or below Rs 1,000 a piece and 12%
above it**. A shirt at Rs 990 and the same shirt at Rs 1,050 are taxed
differently, and no cloth shop can be billed correctly without that.

ERPNext ships the whole mechanism and none of the data:

  `Item Tax.minimum_net_rate` / `maximum_net_rate`   the band
  `get_item_details._get_item_tax_template`          picks the band whose range
                                                     contains `base_net_rate` —
                                                     the *per-unit* net rate,
                                                     which is exactly what the
                                                     slab is written against
  `_get_item_tax_template_from_item_group`           walks the group's ancestors

So this module writes seed data and **not one line of tax computation**. The
bands are declared on the **Item Group** tree rather than per HSN code: a shop
sorts its stock into menswear and fabric, there are eighteen thousand HSN codes
on this site, and the ancestor walk means "Shirts" inherits from "Menswear"
without anybody maintaining a list. `apply_to_hsn` is there for a tenant who
wants a specific code to differ.

Two upstream details this works around, both verified in the source:

  * `is_within_valid_range` returns True for any row whose `maximum_net_rate` is
    zero. A flat rate therefore *has* to be the zero-max row and a banded rate
    has to carry a real ceiling — 5% as 0–1000 and 12% as 1000.01–99999999,
    disjoint, so exactly one band ever matches.
  * `_get_item_tax_template` sorts with
    `key=lambda i: i.valid_from or tax.maximum_net_rate`, where `tax` is a
    leaked loop variable. With `valid_from` set on every row the key is the
    date and the sort is deterministic; without it, row order decides ties.
    Every row written here carries `valid_from`.
"""

import frappe
from frappe import _
from frappe.utils import flt

# (title, gst_rate, gst_treatment)
GST_TEMPLATES = [
	("GST 0%", 0.0, "Nil-Rated"),
	("GST 5%", 5.0, "Taxable"),
	("GST 12%", 12.0, "Taxable"),
	("GST 18%", 18.0, "Taxable"),
]

# Everything is dated, so the sort above is decided by the date and not by luck.
VALID_FROM = "2022-01-01"

# The ceiling on the upper band. Not zero — zero means "no range, always match".
NO_CEILING = 99_999_999.0

# Apparel and made-ups: the band that is the whole point of this module.
# (minimum_net_rate, maximum_net_rate, gst_rate)
APPAREL_SLAB = [
	(0.0, 1000.0, 5.0),
	(1000.01, NO_CEILING, 12.0),
]

# A flat rate is one row with no ceiling.
def _flat(rate: float) -> list[tuple]:
	return [(0.0, 0.0, rate)]


# What each part of the shop is taxed at. A group not named here inherits from
# its parent, which is why only the top of each branch needs a row.
GROUP_TAXES = {
	"Menswear": APPAREL_SLAB,
	"Womenswear": APPAREL_SLAB,
	"Kidswear": APPAREL_SLAB,
	"Home Textiles": APPAREL_SLAB,
	# Cloth by the metre is 5% whatever it costs.
	"Fabric": _flat(5.0),
	# Belts, buttons and the like are not apparel.
	"Textile Accessories": _flat(12.0),
	# Job work on textiles.
	"Textile Services": _flat(5.0),
}


def run(company: str | None = None, verbose: bool = False) -> int:
	"""Seed the templates and the bands. Idempotent.

	Skips a company that has no GST accounts yet — india_compliance raises those
	when a Company is created, and a site part-way through setup should not have
	migrate fail at it.
	"""
	companies = [company] if company else frappe.get_all("Company", pluck="name")

	applied = 0
	for name in companies:
		templates = ensure_templates(name, verbose=verbose)
		if not templates:
			continue
		applied += apply_group_bands(name, templates, verbose=verbose)
	return applied


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------
def ensure_templates(company: str, verbose: bool = False) -> dict:
	"""One Item Tax Template per rate, for this company. Returns {rate: name}.

	india_compliance validates that each intra-state account carries half the
	template's `gst_rate` and each inter-state account carries all of it, so the
	child rows are built from its own account list rather than guessed at.
	"""
	accounts = _gst_accounts(company)
	if not accounts:
		if verbose:
			print(f"  {company}: no GST accounts yet, skipping")
		return {}

	made = {}
	for title, rate, treatment in GST_TEMPLATES:
		abbr = frappe.get_cached_value("Company", company, "abbr")
		name = f"{title} - {abbr}"

		if frappe.db.exists("Item Tax Template", name):
			made[rate] = name
			continue

		doc = frappe.new_doc("Item Tax Template")
		doc.title = title
		doc.company = company
		if doc.meta.has_field("gst_treatment"):
			doc.gst_treatment = treatment
		if doc.meta.has_field("gst_rate"):
			doc.gst_rate = rate

		for account, is_intra in accounts:
			doc.append("taxes", {
				"tax_type": account,
				# CGST and SGST split the rate; IGST carries all of it.
				"tax_rate": rate / 2 if is_intra else rate,
			})

		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		made[rate] = doc.name
		if verbose:
			print(f"  {doc.name}")

	return made


def _gst_accounts(company: str) -> list[tuple]:
	"""[(account, is_intra_state)] for this company, deduped, or []."""
	try:
		from india_compliance.gst_india.overrides.transaction import get_valid_accounts
	except ImportError:
		return []

	try:
		_all, intra, inter = get_valid_accounts(
			company, for_sales=True, for_purchase=True, throw=False)
	except Exception:
		return []

	seen, out = set(), []
	for account in intra:
		if account and account not in seen:
			seen.add(account)
			out.append((account, True))
	for account in inter:
		if account and account not in seen:
			seen.add(account)
			out.append((account, False))
	return out


# ---------------------------------------------------------------------------
# Bands
# ---------------------------------------------------------------------------
def apply_group_bands(company: str, templates: dict, verbose: bool = False) -> int:
	"""Put each part of the shop's bands on its Item Group."""
	applied = 0
	for group, bands in GROUP_TAXES.items():
		if not frappe.db.exists("Item Group", group):
			continue
		if _write_bands(frappe.get_doc("Item Group", group), bands, templates):
			applied += 1
			if verbose:
				rates = " / ".join(f"{rate}%" for _lo, _hi, rate in bands)
				print(f"  {group}: {rates}")
	return applied


def apply_to_hsn(hsn_code: str, bands: list[tuple], company: str,
                 verbose: bool = False) -> bool:
	"""The same bands against one HSN code, for a tenant who needs an exception.

	india_compliance copies an HSN's `taxes` onto every Item that carries the
	code, so this reaches items the group tree would have answered differently.
	"""
	if not frappe.db.exists("GST HSN Code", hsn_code):
		return False

	templates = ensure_templates(company)
	if not templates:
		return False

	changed = _write_bands(frappe.get_doc("GST HSN Code", hsn_code), bands, templates)
	if changed and verbose:
		print(f"  HSN {hsn_code} banded")
	return changed


def _write_bands(doc, bands: list[tuple], templates: dict) -> bool:
	"""Add the band rows this company needs, leaving any others alone.

	A row is identified by its template, so re-running is a no-op and another
	company's rows on the same group survive untouched.
	"""
	existing = {row.item_tax_template for row in (doc.get("taxes") or [])}

	added = False
	for minimum, maximum, rate in bands:
		template = templates.get(rate)
		if not template or template in existing:
			continue

		doc.append("taxes", {
			"item_tax_template": template,
			"minimum_net_rate": flt(minimum),
			"maximum_net_rate": flt(maximum),
			# Always dated: it is what makes the upstream sort deterministic.
			"valid_from": VALID_FROM,
		})
		added = True

	if added:
		doc.flags.ignore_permissions = True
		doc.save(ignore_permissions=True)
	return added


# ---------------------------------------------------------------------------
# What the counter needs to know
# ---------------------------------------------------------------------------
def slab_warning(item_code: str, rate: float) -> str | None:
	"""'Rs 1,020 a piece is 12% GST. At Rs 1,000 or less it is 5%.'

	Shown when a typed rate lands near the boundary. The slab is read off the
	*per-unit* net rate, so a bill-level discount does not move it — which is
	invisible unless somebody says so.
	"""
	from a3_tex.a3_tex_operations.doctype.a3_tex_settings.a3_tex_settings import (
		slab_threshold, warns_on_slab_boundary,
	)

	if not warns_on_slab_boundary():
		return None

	threshold = slab_threshold()
	if not threshold or not _is_slabbed(item_code):
		return None

	rate = flt(rate)
	near = threshold * 0.1
	if not (threshold - near <= rate <= threshold + near):
		return None

	if rate > threshold:
		return _("{0} a piece is 12% GST. At {1} or less it is 5%.").format(
			frappe.format_value(rate, {"fieldtype": "Currency"}),
			frappe.format_value(threshold, {"fieldtype": "Currency"}),
		)
	return _("{0} a piece is 5% GST. Above {1} it becomes 12%.").format(
		frappe.format_value(rate, {"fieldtype": "Currency"}),
		frappe.format_value(threshold, {"fieldtype": "Currency"}),
	)


def _is_slabbed(item_code: str) -> bool:
	"""Whether this item's group is one of the banded ones."""
	group = frappe.db.get_value("Item", item_code, "item_group")
	if not group:
		return False

	from frappe.utils.nestedset import get_ancestors_of

	banded = {name for name, bands in GROUP_TAXES.items() if bands is APPAREL_SLAB}
	if group in banded:
		return True
	return bool(banded & set(get_ancestors_of("Item Group", group)))
