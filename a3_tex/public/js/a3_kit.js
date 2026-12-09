/* A3-Tex.AI — the small DOM kit every screen shares.
 *
 * Not a framework. Enough helpers that a screen module can be about the shop
 * rather than about `document.createElement`.
 */
(function () {
	"use strict";

	function $(selector, root) { return (root || document).querySelector(selector); }
	function $$(selector, root) {
		return Array.prototype.slice.call((root || document).querySelectorAll(selector));
	}

	/* el("div.panel", {id: "x"}, [child, "text"]) */
	function el(spec, attrs, children) {
		var parts = String(spec).split(".");
		var node = document.createElement(parts.shift() || "div");
		if (parts.length) node.className = parts.join(" ");

		Object.keys(attrs || {}).forEach(function (key) {
			var value = attrs[key];
			if (value === null || value === undefined || value === false) return;
			if (key === "text") { node.textContent = value; return; }
			if (key === "html") { node.innerHTML = value; return; }
			if (key.slice(0, 2) === "on" && typeof value === "function") {
				node.addEventListener(key.slice(2).toLowerCase(), value);
				return;
			}
			if (key === "dataset") {
				Object.keys(value).forEach(function (k) { node.dataset[k] = value[k]; });
				return;
			}
			node.setAttribute(key, value === true ? "" : value);
		});

		[].concat(children || []).forEach(function (child) {
			if (child === null || child === undefined || child === false) return;
			node.appendChild(child.nodeType ? child : document.createTextNode(String(child)));
		});
		return node;
	}

	function clear(node) { while (node && node.firstChild) node.removeChild(node.firstChild); }

	function fill(node, children) {
		clear(node);
		[].concat(children || []).forEach(function (child) {
			if (child) node.appendChild(child.nodeType ? child : document.createTextNode(String(child)));
		});
		return node;
	}

	/* ---------------------------------------------------------------- money */
	var RUPEE = "₹";

	function money(value, options) {
		var number = Number(value || 0);
		var text = number.toLocaleString("en-IN", {
			minimumFractionDigits: (options && options.decimals !== undefined) ? options.decimals : 2,
			maximumFractionDigits: (options && options.decimals !== undefined) ? options.decimals : 2
		});
		return (options && options.bare) ? text : RUPEE + " " + text;
	}

	/* Quantities: a shirt is 2, cloth is 2.50. Trailing zeros on a whole number
	 * of pieces read as an error to the person holding them. */
	function qty(value, uom) {
		var number = Number(value || 0);
		var text = Number.isInteger(number)
			? String(number)
			: number.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 3 });
		return uom ? text + " " + uom : text;
	}

	function pct(value) { return (Number(value || 0)).toFixed(1) + "%"; }

	/* ---------------------------------------------------------------- dates */
	function date(value) {
		if (!value) return "";
		var d = new Date(String(value).replace(" ", "T"));
		if (isNaN(d)) return String(value);
		return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
	}

	function time(value) {
		if (!value) return "";
		var d = new Date(String(value).replace(" ", "T"));
		if (isNaN(d)) return String(value);
		return d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: true });
	}

	function since(value) {
		if (!value) return "";
		var d = new Date(String(value).replace(" ", "T"));
		if (isNaN(d)) return "";
		var minutes = Math.floor((Date.now() - d.getTime()) / 60000);
		if (minutes < 1) return "just now";
		if (minutes < 60) return minutes + " min";
		var hours = Math.floor(minutes / 60);
		if (hours < 24) return hours + "h " + (minutes % 60) + "m";
		return Math.floor(hours / 24) + "d";
	}

	/* ---------------------------------------------------------------- toast */
	function toast(message, kind) {
		var tray = $(".toasts");
		if (!tray) {
			tray = el("div.toasts");
			document.body.appendChild(tray);
		}
		var node = el("div.toast" + (kind ? " is-" + kind : ""), { text: message });
		tray.appendChild(node);
		setTimeout(function () {
			node.style.opacity = "0";
			node.style.transition = "opacity .2s";
			setTimeout(function () { node.remove(); }, 220);
		}, kind === "bad" ? 6000 : 3200);
		return node;
	}

	/* An error is shown, never swallowed. A signed-out session goes to the door —
	 * this app's door, which a page names in `<meta name="a3-login">`: the floor
	 * tablet has its own, and sending a salesperson to the counter's sign-in
	 * would land them on the wrong app. */
	var LOGIN = (document.querySelector('meta[name="a3-login"]') || {}).content || "/tex/login";

	function fail(error) {
		var message = (error && error.message) || "Something went wrong.";
		if (error && error.signedOut) {
			toast(message, "bad");
			setTimeout(function () { window.location.href = LOGIN; }, 1200);
			return;
		}
		toast(message, "bad");
	}

	/* ---------------------------------------------------------------- modal */
	function modal(options) {
		var back = el("div.modal-back");
		var box = el("div.modal" + (options.wide ? " modal-wide" : ""));

		var close = function () {
			back.remove();
			document.removeEventListener("keydown", onKey);
			if (options.onClose) options.onClose();
		};
		var onKey = function (event) { if (event.key === "Escape") close(); };

		/* A title is usually a string, but some of them name a thing the shop
		 * recognises by colour — a till, a person — so nodes are allowed too. */
		var heading = el("h2", {});
		if (options.title && typeof options.title !== "string") {
			[].concat(options.title).forEach(function (part) {
				if (part === null || part === undefined || part === false) return;
				heading.appendChild(part.nodeType ? part
					: document.createTextNode(String(part)));
			});
		} else {
			heading.textContent = options.title || "";
		}

		box.appendChild(el("div.modal-head", {}, [
			heading,
			el("button.btn.btn-quiet", { text: "×", onclick: close, "aria-label": "Close" })
		]));
		box.appendChild(el("div.modal-body", {}, options.body || []));
		if (options.foot) box.appendChild(el("div.modal-foot", {}, options.foot));

		back.appendChild(box);
		back.addEventListener("click", function (event) { if (event.target === back) close(); });
		document.addEventListener("keydown", onKey);
		document.body.appendChild(back);

		var first = box.querySelector("input, select, textarea, button");
		if (first) first.focus();

		return { close: close, box: box, back: back };
	}

	/* --------------------------------------------------------------- glyph */
	/* An icon the page rendered once, cloned. `_icons.html` stays the only place
	 * a glyph is drawn; JavaScript only ever copies one. Returns null when the
	 * page ships no shelf, so a caller can fall back to a word. */
	function glyph(name) {
		var shelf = document.getElementById("icons");
		var found = shelf && shelf.content.querySelector('[data-ico="' + name + '"] svg');
		return found ? found.cloneNode(true) : null;
	}

	/* --------------------------------------------------------------- pager */
	/* Every list endpoint answers with the same four keys — rows, total, page,
	 * pages — so one control serves all of them. Returns null when there is
	 * only one page, because a dead pair of buttons is worse than none. */
	function pager(data, onPage) {
		var page = Number(data.page || 1);
		var pages = Number(data.pages || 1);
		var total = Number(data.total || 0);
		if (pages <= 1) return null;

		var size = (data.rows || []).length;
		var first = (page - 1) * (size || 1) + 1;

		return el("div.pager", {}, [
			el("span.pager-count", {
				text: "Showing " + first + "–" + (first + size - 1) + " of " + total
			}),
			el("div.pager-buttons", {}, [
				el("button.btn.btn-outline.btn-sm", {
					text: "← Earlier", disabled: page <= 1,
					onclick: function () { onPage(page - 1); }
				}),
				el("span.pager-page", { text: "Page " + page + " of " + pages }),
				el("button.btn.btn-outline.btn-sm", {
					text: "Later →", disabled: page >= pages,
					onclick: function () { onPage(page + 1); }
				})
			])
		]);
	}

	/* ---------------------------------------------------------------- misc */
	function debounce(fn, wait) {
		var timer;
		return function () {
			var args = arguments, self = this;
			clearTimeout(timer);
			timer = setTimeout(function () { fn.apply(self, args); }, wait || 220);
		};
	}

	/* A barcode scanner is a keyboard that types fast and ends with Enter.
	 * Anything typed slower than `gap` is a person, and is left alone. */
	function onScan(handler, options) {
		var buffer = "";
		var last = 0;
		var gap = (options && options.gap) || 40;
		var min = (options && options.min) || 4;

		document.addEventListener("keydown", function (event) {
			var now = Date.now();
			if (now - last > gap) buffer = "";
			last = now;

			if (event.key === "Enter") {
				if (buffer.length >= min) {
					event.preventDefault();
					handler(buffer);
				}
				buffer = "";
				return;
			}
			if (event.key.length === 1) buffer += event.key;
		});
	}

	function collapsibleSidebar() {
		var button = $("#side-collapse");
		var side = $("#side");
		if (!button || !side) return;

		var KEY = "a3_tex_side_collapsed";
		try {
			if (localStorage.getItem(KEY) === "1") side.classList.add("is-collapsed");
		} catch (e) { /* private window; the sidebar just starts open */ }

		button.addEventListener("click", function () {
			side.classList.toggle("is-collapsed");
			try {
				localStorage.setItem(KEY, side.classList.contains("is-collapsed") ? "1" : "0");
			} catch (e) { /* nothing to remember it with; fine */ }
		});
	}

	window.K = {
		$: $, $$: $$, el: el, clear: clear, fill: fill,
		money: money, qty: qty, pct: pct,
		date: date, time: time, since: since,
		toast: toast, fail: fail, modal: modal, pager: pager, glyph: glyph,
		debounce: debounce, onScan: onScan,
		collapsibleSidebar: collapsibleSidebar,
		RUPEE: RUPEE
	};

	document.addEventListener("DOMContentLoaded", collapsibleSidebar);
})();
