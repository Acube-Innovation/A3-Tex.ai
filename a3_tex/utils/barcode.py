# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Code128 barcodes for hang tags and shelf labels.

A textile shop's scanner reads the tag stapled to the garment, so the barcode
has to be a real linear code a wedge scanner can decode — not a QR, which most
counter scanners will not read at all.

**Do not copy A3 Retail's helper.** It reaches for `frappe.utils.get_barcode`,
which does not exist in this Frappe (checked across the whole `apps/frappe`
tree), so its `except ImportError` path is the only path: every "barcode" it has
ever drawn is silently a QR code. That is fine there — a job card is pulled off a
rack by a phone — and useless here.

`python-barcode` and Pillow are both in the bench environment, so this calls
them directly. Everything is returned as a data URI because wkhtmltopdf runs
with `--disable-local-file-access` and cannot fetch a file.
"""

import base64
import io

import frappe

# 24 characters is about as much as fits under a 50mm label at a density a
# counter scanner reads first time. Longer codes still work; they just print
# narrower bars.
COMFORTABLE_LENGTH = 24


def code128(value: str, height_mm: float = 12.0, with_text: bool = False,
            quiet_zone: float = 2.0) -> str:
	"""A Code128 barcode as a PNG data URI.

	Falls back to a QR code only when the barcode writer is genuinely missing,
	and says so in the error log rather than quietly handing back the wrong kind
	of code — which is the failure this module exists to avoid.
	"""
	if not value:
		return ""

	try:
		import barcode
		from barcode.writer import ImageWriter
	except ImportError:
		frappe.log_error(
			"python-barcode is not installed, so hang tags fell back to QR codes. "
			"A counter scanner will not read them.",
			"A3-Tex: barcode",
		)
		return _qr_fallback(value)

	try:
		buffer = io.BytesIO()
		barcode.get("code128", str(value), writer=ImageWriter()).write(
			buffer,
			options={
				"module_height": float(height_mm),
				"write_text": bool(with_text),
				"quiet_zone": float(quiet_zone),
			},
		)
		encoded = base64.b64encode(buffer.getvalue()).decode()
		return f"data:image/png;base64,{encoded}"
	except Exception:
		frappe.log_error(frappe.get_traceback(), "A3-Tex: could not draw a barcode")
		return _qr_fallback(value)


def _qr_fallback(value: str) -> str:
	"""Better than nothing on a label, and never silent."""
	try:
		import pyqrcode
	except ImportError:
		return ""

	buffer = io.BytesIO()
	pyqrcode.create(str(value), error="M").png(buffer, scale=3, quiet_zone=1)
	return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def is_scannable(value: str) -> bool:
	"""Whether this string makes a barcode a counter scanner will read.

	Code128 encodes the whole printable ASCII range, so the question is only
	whether it is ASCII at all and short enough to print at a readable density.
	"""
	if not value:
		return False
	try:
		value.encode("ascii")
	except UnicodeEncodeError:
		return False
	return len(value) <= COMFORTABLE_LENGTH
