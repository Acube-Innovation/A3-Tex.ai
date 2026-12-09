# Copyright (c) 2026, Acube Innovations Pvt Ltd and contributors
# For license information, please see license.txt
"""Security audit for the whitelisted surface.

    bench --site <site> execute a3_tex.setup.audit.run

Reads the source rather than the runtime, so it catches an endpoint added
without a check even when no test exercises it.
"""

import ast
import os

import frappe

APP = "a3_tex"

# Anything that proves the caller is allowed to be here.
GUARDS = {
	"require_permission",
	"require_role",
	"require_branch_access",
	"has_permission",
	# The shop app's own gate: refuses a guest, an account with no active
	# Employee, a shop that is not ours and a user with no A3-Tex role.
	"_me",
	# The counter's gate: `_me()` plus the one open session for this user.
	"_require_session",
	# Per-document gates, each of which opens with `_me()` and a shop check.
	"_open_purchase",
	# The returns desks' own gates: `_me()` plus the shop the document belongs to.
	"_open_return",
	"_open_invoice",
	# The floor app's gates: `_me()`, a floor role and the shop chosen at sign-in;
	# the second adds "this shop's session, by name".
	"_floor",
	"_floor_session",
}

DOCUMENTED_EXCEPTIONS: dict[str, str] = {}


def run(verbose: bool = True) -> dict:
	findings = []
	whitelisted = 0

	for path in _python_files():
		module = _module_name(path)
		tree = ast.parse(open(path).read(), filename=path)

		for node in ast.walk(tree):
			if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
				continue
			if not _is_whitelisted(node):
				continue

			whitelisted += 1
			qualified = f"{module}.{node.name}"

			if qualified in DOCUMENTED_EXCEPTIONS or _is_document_method(node, tree):
				continue
			if _has_guard(node):
				continue

			findings.append({
				"method": qualified,
				"line": node.lineno,
				"file": os.path.relpath(path, frappe.get_app_path(APP)),
			})

	if verbose:
		print(f"\nWhitelisted methods: {whitelisted}")
		if findings:
			print(f"\nUnguarded ({len(findings)}):")
			for finding in findings:
				print(f"  {finding['method']}  {finding['file']}:{finding['line']}")
		else:
			print("\nEvery whitelisted method checks a permission.")

	return {"whitelisted": whitelisted, "unguarded": findings}


def _python_files() -> list[str]:
	root = frappe.get_app_path(APP)
	files = []
	for folder, _dirs, names in os.walk(root):
		if "node_modules" in folder or "__pycache__" in folder:
			continue
		files.extend(os.path.join(folder, name) for name in names if name.endswith(".py"))
	return sorted(files)


def _module_name(path: str) -> str:
	relative = os.path.relpath(path, os.path.dirname(frappe.get_app_path(APP)))
	return relative[:-3].replace(os.sep, ".").removesuffix(".__init__")


def _is_whitelisted(node) -> bool:
	return any(_decorator_name(d) == "whitelist" for d in node.decorator_list)


def _decorator_name(decorator) -> str:
	target = decorator.func if isinstance(decorator, ast.Call) else decorator
	if isinstance(target, ast.Attribute):
		return target.attr
	if isinstance(target, ast.Name):
		return target.id
	return ""


def _is_document_method(node, tree) -> bool:
	"""A method on a Document subclass — Frappe checks access before calling it."""
	for parent in ast.walk(tree):
		if isinstance(parent, ast.ClassDef) and node in parent.body:
			return True
	return False


def _has_guard(node) -> bool:
	for child in ast.walk(node):
		if isinstance(child, ast.Call) and _decorator_name(child) in GUARDS:
			return True
		if isinstance(child, ast.Attribute) and child.attr in GUARDS:
			return True
		if isinstance(child, ast.Name) and child.id in GUARDS:
			return True
	return False
