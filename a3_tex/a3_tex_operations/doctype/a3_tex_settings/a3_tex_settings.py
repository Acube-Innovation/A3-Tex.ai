# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""A3 Tex Settings — the one place a shop's own rules live.

Read through the helpers below rather than `get_single_value` scattered about,
so a default lives in one place and a screen and its endpoint never disagree.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt

DOCTYPE = "A3 Tex Settings"


class A3TexSettings(Document):
	pass


def get(fieldname: str, default=None):
	"""One setting, cached for the request."""
	value = frappe.db.get_single_value(DOCTYPE, fieldname)
	return default if value in (None, "") else value


def company() -> str | None:
	return get("default_company") or frappe.db.get_single_value("Global Defaults", "default_company")


def requires_session() -> bool:
	return bool(cint(get("require_open_session", 1)))


def one_session_per_counter() -> bool:
	return bool(cint(get("one_session_per_counter", 1)))


def requires_denominations() -> bool:
	return bool(cint(get("require_denominations", 0)))


def max_unapproved_variance() -> float:
	return flt(get("max_unapproved_variance", 100))


def posts_variance_journal() -> bool:
	return bool(cint(get("post_variance_journal", 1)))


def stale_session_hours() -> int:
	return cint(get("auto_close_after_hours", 18)) or 18


def shows_item_images() -> bool:
	"""Whether the counter puts a photo on each tile.

	Off by default: a catalogue with no photos yet would show a grid of grey
	boxes, which is worse than a grid of names.
	"""
	return bool(cint(get("show_item_images", 0)))


def max_discount_percent() -> float:
	return flt(get("max_discount_percent", 10))


def return_window_days() -> int:
	return cint(get("return_window_days", 7))


def exchange_window_days() -> int:
	return cint(get("exchange_window_days", 15))


def allows_cash_refund() -> bool:
	return bool(cint(get("allow_cash_refund", 1)))


def cash_refund_limit() -> float:
	return flt(get("cash_refund_limit", 5000))


def purchase_flow() -> str:
	return get("purchase_flow", "Order, Receipt then Invoice")


def slab_threshold() -> float:
	"""Where apparel GST turns from 5% to 12%."""
	return flt(get("apparel_slab_threshold", 1000))


def warns_on_slab_boundary() -> bool:
	return bool(cint(get("warn_on_slab_boundary", 1)))


def default_markup_percent() -> float:
	return flt(get("default_markup_percent", 45))


def low_stock_floor() -> int:
	return cint(get("low_stock_floor", 3))
