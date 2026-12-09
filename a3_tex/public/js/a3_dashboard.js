/* A3-Tex.AI — /tex/dashboard. */
(function () {
	"use strict";

	var el = K.el, $ = K.$;

	function load() {
		A3.call("a3_tex.api.dashboard.summary")
			.then(render)
			.catch(K.fail);
	}

	function render(data) {
		renderTiles(data.tiles || []);
		K.fill($("#panels"), [
			counters(data.counters || []),
			bills(data.recent_bills || []),
			lowStock(data.low_stock || [])
		].filter(Boolean));
	}

	function renderTiles(tiles) {
		K.fill($("#kpis"), tiles.map(function (tile) {
			var value = tile.kind === "money" ? K.money(tile.value) : String(tile.value);
			return el("div.ctile" + (tile.tone ? " is-" + tile.tone : ""), {}, [
				el("div.label", { text: tile.label }),
				el("div.value", { text: value })
			]);
		}));
	}

	function panel(title, sub, body, action) {
		return el("section.panel", {}, [
			el("div.panel-head", {}, [
				el("div", {}, [el("h2", { text: title }), sub && el("div.sub", { text: sub })].filter(Boolean)),
				action || null
			]),
			el("div.panel-body" + (body.tagName === "TABLE" ? ".flush" : ""), {},
				body.tagName === "TABLE" ? [el("div.tbl-wrap", {}, [body])] : [body])
		]);
	}

	function empty(message) { return el("div.empty", {}, [el("p", { text: message })]); }

	function table(headers, rows) {
		var head = el("thead", {}, [el("tr", {}, headers.map(function (h) {
			return el("th" + (h.num ? ".num" : ""), { text: h.label || h });
		}))]);
		return el("table.tbl", {}, [head, el("tbody", {}, rows)]);
	}

	/* ------------------------------------------------------------ counters */
	function counters(rows) {
		if (!rows.length) return null;

		var body = rows.map(function (row) {
			return el("tr", {}, [
				el("td", {}, [el("strong", { text: row.code })]),
				el("td", {}, [
					el("span.chip" + (row.is_open ? ".chip-ok" : ""), {
						text: row.is_open ? "Open" : "Closed"
					})
				]),
				el("td", { text: row.user || "—" }),
				el("td", { text: row.since ? K.time(row.since) + " (" + K.since(row.since) + ")" : "—" })
			]);
		});

		return panel("Tills", null, table(["Counter", "State", "Cashier", "Open since"], body),
			el("a.btn.btn-outline.btn-sm", { href: "/tex/counter", text: "Go to counter" }));
	}

	/* --------------------------------------------------------------- bills */
	function bills(rows) {
		if (!rows.length) return panel("Today's bills", null, empty("Nothing sold yet today."));

		var body = rows.map(function (row) {
			return el("tr.is-clickable", {
				onclick: function () { window.location.href = "/tex/bills?bill=" + encodeURIComponent(row.name); }
			}, [
				el("td", {}, [el("span.mono", { text: row.name })]),
				el("td", { text: row.customer_name || "Walk-in" }),
				el("td", {}, [
					el("span.chip" + (row.is_return ? ".chip-warn" : ""), { text: row.kind })
				]),
				el("td", { text: K.time(row.posting_time) }),
				el("td.num", { text: K.money(row.grand_total) })
			]);
		});

		return panel("Today's bills", null,
			table(["Bill", "Customer", "Kind", "Time", { label: "Total", num: true }], body),
			el("a.btn.btn-outline.btn-sm", { href: "/tex/bills", text: "All bills" }));
	}

	/* ----------------------------------------------------------- low stock */
	function lowStock(rows) {
		if (!rows.length) return null;

		var body = rows.map(function (row) {
			var what = [row.tex_size, row.tex_colour].filter(Boolean).join(" · ");
			return el("tr", {}, [
				el("td", {}, [
					el("div", { text: row.item_name }),
					what ? el("div.muted", { text: what }) : null
				].filter(Boolean)),
				el("td", {}, [el("span.mono.muted", { text: row.tex_style_code || row.item_code })]),
				el("td.num", {}, [
					el("span.chip.chip-warn", { text: K.qty(row.available, row.stock_uom) })
				])
			]);
		});

		return panel("Nearly out", "Reorder before somebody asks for it",
			table(["Item", "Style", { label: "Left", num: true }], body),
			el("a.btn.btn-outline.btn-sm", { href: "/tex/stock", text: "Stock" }));
	}

	document.addEventListener("DOMContentLoaded", function () {
		load();
		var refresh = $("#refresh");
		if (refresh) refresh.addEventListener("click", load);
	});
})();
