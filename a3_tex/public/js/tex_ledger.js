/* A3-Tex.AI — /tex/ledger. Where did the six maroon larges go?
 *
 * Opening, every movement, closing. Each row goes through to the document
 * behind it, because "Sold, 14 Sept" is only half an answer.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var state = { item: null, warehouse: "", batch: "", from: null, to: null, page: 1 };
	var boot = null;

	function start() {
		A3.call("a3_tex.api.stock.bootstrap").then(function (data) {
			boot = data;
			state.to = new Date().toISOString().slice(0, 10);
			state.from = new Date(Date.now() - 90 * 864e5).toISOString().slice(0, 10);
			drawPicker();

			var wanted = new URLSearchParams(window.location.search).get("item");
			if (wanted) { state.item = wanted; load(); }
		}).catch(K.fail);
	}

	/* --------------------------------------------------------------- picker */
	function drawPicker() {
		$("#for-item").textContent = "";

		var search = el("input", { type: "search", id: "find", autofocus: true,
			placeholder: "Scan a tag, or type a style, colour or code…" });
		var results = el("div", { id: "found" });

		var run = K.debounce(function () {
			if (search.value.trim().length < 2) { K.fill(results, []); return; }
			A3.call("a3_tex.api.stock.search_items", { query: search.value })
				.then(function (rows) {
					K.fill(results, rows.length ? [el("div.tbl-wrap", {}, [
						el("table.tbl", {}, [el("tbody", {}, rows.map(function (row) {
							return el("tr.is-clickable", {
								onclick: function () { state.item = row.item_code; state.page = 1; load(); }
							}, [
								el("td", {}, [
									el("div", { text: row.item_name }),
									el("div.muted", { text: [row.tex_size, row.tex_colour]
										.filter(Boolean).join(" · ") })
								]),
								el("td", {}, [el("span.mono.muted", { text: row.item_code })]),
								el("td.num", {}, [el("span.chip", {
									text: K.qty(row.available, row.stock_uom) })])
							]);
						}))])
					])] : [el("p.hint", { text: "Nothing matches that." })]);
				}).catch(K.fail);
		}, 200);
		search.addEventListener("input", run);

		K.fill($("#main"), [
			el("section.panel", {}, [
				el("div.panel-head", {}, [
					el("h2", { text: "Which item?" }),
					el("div.sub", { text: "A ledger is always about one thing." })
				]),
				el("div.panel-body", {}, [search, results])
			]),
			el("div", { id: "ledger" })
		]);

		K.onScan(function (code) { search.value = code; run(); });
	}

	/* --------------------------------------------------------------- ledger */
	function load() {
		A3.call("a3_tex.api.ledger.item_ledger", {
			item_code: state.item, warehouse: state.warehouse, batch_no: state.batch,
			from_date: state.from, to_date: state.to, page: state.page
		}).then(draw).catch(K.fail);
	}

	function draw(data) {
		var item = data.item;

		// The ledger is always about one thing, so that thing belongs in the
		// heading beside "Stock Ledger" and at the same size — not shrunk into
		// the line underneath, where it reads as a caption rather than a subject.
		$("#for-item").textContent = item.item_name;
		$("#sub").textContent = [item.tex_size, item.tex_colour, item.item_code]
			.filter(Boolean).join(" \u00b7 ");
		document.title = item.item_name + " \u00b7 Stock Ledger";

		var strip = el("section.ctiles", {}, [
			tile("Opening", K.qty(data.opening.qty, item.stock_uom), K.money(data.opening.value)),
			tile("Came in", K.qty(data.totals["in"], item.stock_uom), null, "ok"),
			tile("Went out", K.qty(data.totals.out, item.stock_uom), null, "warn"),
			tile("Closing", K.qty(data.closing.qty, item.stock_uom), K.money(data.closing.value))
		]);

		var rows = data.rows.map(function (row) {
			return el("tr", {}, [
				el("td", {}, [
					el("div", { text: K.date(row.datetime) }),
					el("div.muted", { text: K.time(row.datetime) })
				]),
				el("td", {}, [el("span.chip" + (row.qty_in ? ".chip-ok" : ".chip-warn"),
					{ text: row.what })]),
				el("td", {}, [row.url
					? el("a.mono", { href: row.url, target: "_blank", text: row.voucher_no })
					: el("span.mono", { text: row.voucher_no })]),
				el("td", { text: row.party || "—" }),
				el("td", { text: row.warehouse }),
				el("td", { text: row.batch_no || "—" }),
				el("td.num", { text: row.qty_in ? K.qty(row.qty_in) : "" }),
				el("td.num", { text: row.qty_out ? K.qty(row.qty_out) : "" }),
				el("td.num", {}, [el("strong", { text: K.qty(row.balance) })]),
				el("td.num", { text: K.money(row.rate) })
			]);
		});

		var pager = data.pages > 1 ? el("div.panel-body", {}, [
			el("div.pay-modes", {}, [
				el("button.btn.btn-outline", { text: "Earlier", disabled: state.page <= 1,
					onclick: function () { state.page -= 1; load(); } }),
				el("button.btn.btn-outline", { text: "Later", disabled: state.page >= data.pages,
					onclick: function () { state.page += 1; load(); } })
			])
		]) : null;

		K.fill($("#ledger"), [
			strip,
			el("section.panel", {}, [
				el("div.panel-head", {}, [
					el("div", {}, [
						el("h2", { text: "Every movement" }),
						el("div.sub", { text: data.showing + " of " + data.total
							+ " · " + K.date(data.filters.from_date)
							+ " to " + K.date(data.filters.to_date) })
					]),
					filters(data)
				]),
				el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
					el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "When" }), el("th", { text: "What" }),
							el("th", { text: "Document" }), el("th", { text: "Who" }),
							el("th", { text: "Shelf" }), el("th", { text: "Lot" }),
							el("th.num", { text: "In" }), el("th.num", { text: "Out" }),
							el("th.num", { text: "Balance" }), el("th.num", { text: "Rate" })
						])]),
						el("tbody", {}, rows.length ? rows : [
							el("tr", {}, [el("td", { colspan: 10 }, [
								el("div.empty", {}, [
									el("p", { text: "Nothing moved in this window." })])
							])])
						])
					])
				])]),
				pager
			].filter(Boolean))
		]);

		K.fill($("#actions"), [
			el("button.btn.btn-outline.btn-sm", { text: "Download", onclick: download })
		]);
	}

	function filters(data) {
		var from = el("input", { type: "date", value: data.filters.from_date,
			"aria-label": "From date",
			onchange: function (e) { state.from = e.target.value; state.page = 1; load(); } });
		var to = el("input", { type: "date", value: data.filters.to_date,
			"aria-label": "To date",
			onchange: function (e) { state.to = e.target.value; state.page = 1; load(); } });
		var where = el("select", {
			onchange: function (e) { state.warehouse = e.target.value; state.page = 1; load(); }
		}, [el("option", { value: "", text: "Every shelf" })].concat(
			(boot.warehouses || []).map(function (w) {
				return el("option", { value: w, text: w, selected: w === state.warehouse });
			})));

		return el("div.ledger-filters", {}, [
			el("label.ff", {}, [el("span", { text: "From" }), from]),
			el("label.ff", {}, [el("span", { text: "To" }), to]),
			el("label.ff.ff-wide", {}, [el("span", { text: "Shelf" }), where])
		]);
	}

	function tile(label, value, foot, tone) {
		return el("div.ctile" + (tone ? " is-" + tone : ""), {}, [
			el("div.label", { text: label }),
			el("div.value", { text: value }),
			foot ? el("div.foot", { text: foot }) : null
		].filter(Boolean));
	}

	function download() {
		A3.call("a3_tex.api.ledger.export_rows", {
			item_code: state.item, warehouse: state.warehouse, batch_no: state.batch,
			from_date: state.from, to_date: state.to
		}).then(function (rows) {
			var csv = rows.map(function (row) {
				return row.map(function (cell) {
					var text = String(cell === null || cell === undefined ? "" : cell);
					return /[",\n]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
				}).join(",");
			}).join("\n");

			var blob = new Blob([csv], { type: "text/csv" });
			var link = document.createElement("a");
			link.href = URL.createObjectURL(blob);
			link.download = state.item + "-ledger.csv";
			link.click();
			URL.revokeObjectURL(link.href);
		}).catch(K.fail);
	}

	document.addEventListener("DOMContentLoaded", start);
})();
