/* A3-Tex.AI — /tex/stock. What is on the shelves, and moving it. */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var boot = null;
	var view = "list";
	var filters = { query: "", kind: "", warehouse: "", low_only: 0, page: 1 };

	function start() {
		A3.call("a3_tex.api.stock.bootstrap").then(function (data) {
			boot = data;
			return A3.call("a3_tex.api.stock.kpis");
		}).then(function (numbers) {
			drawShell(numbers);
			load();
		}).catch(K.fail);
	}

	function drawShell(numbers) {
		$("#sub").textContent = boot.warehouses.length + " shelf/shelves";

		K.fill($("#main"), [
			el("section.ctiles", {}, [
				tile("Lines", String(numbers.lines || 0)),
				tile("Pieces", K.qty(numbers.pieces || 0)),
				tile("Worth", K.money(numbers.value || 0)),
				tile("Nearly out", String(numbers.low || 0), null,
					numbers.low ? "warn" : null)
			]),
			el("section.panel", {}, [
				el("div.panel-body", {}, [
					el("div.pos-search", {}, [
						el("input", { type: "search", placeholder: "Style, colour or code…",
							oninput: K.debounce(function (e) {
								filters.query = e.target.value; load(1);
							}, 200) }),
						el("select", {
							onchange: function (e) { filters.kind = e.target.value; load(1); }
						}, [el("option", { value: "", text: "Everything" })].concat(
							["Garment", "Fabric", "Made-up", "Accessory"].map(function (k) {
								return el("option", { value: k, text: k });
							}))),
						el("select", {
							onchange: function (e) { filters.warehouse = e.target.value; load(1); }
						}, [el("option", { value: "", text: "Every shelf" })].concat(
							boot.warehouses.map(function (w) {
								return el("option", { value: w, text: w });
							}))),
						el("select", {
							onchange: function (e) { view = e.target.value; load(1); }
						}, [
							el("option", { value: "list", text: "As a list" }),
							el("option", { value: "style", text: "By style" }),
							el("option", { value: "low", text: "Nearly out" })
						])
					])
				])
			]),
			el("div", { id: "body" })
		]);

		var actions = [];
		if (boot.can_move) {
			actions.push(el("button.btn.btn-outline.btn-sm", { text: "Move stock",
				onclick: moveDialog }));
			actions.push(el("button.btn.btn-outline.btn-sm", { text: "Write off",
				onclick: writeOffDialog }));
		}
		if (boot.can_count) {
			actions.push(el("button.btn.btn-primary.btn-sm", { text: "Stock count",
				onclick: countDialog }));
		}
		K.fill($("#actions"), actions);
	}

	function tile(label, value, foot, tone) {
		return el("div.ctile" + (tone ? " is-" + tone : ""), {}, [
			el("div.label", { text: label }), el("div.value", { text: value }),
			foot ? el("div.foot", { text: foot }) : null
		].filter(Boolean));
	}

	/* ---------------------------------------------------------------- views */
	function load(page) {
		filters.page = page || filters.page || 1;
		if (view === "style") {
			A3.call("a3_tex.api.stock.by_style", {
				query: filters.query, warehouse: filters.warehouse
			}).then(drawStyles).catch(K.fail);
			return;
		}
		A3.call("a3_tex.api.stock.live_stock", {
			query: filters.query, kind: filters.kind, warehouse: filters.warehouse,
			low_only: view === "low" ? 1 : 0, page: filters.page
		}).then(drawList).catch(K.fail);
	}

	function drawList(data) {
		var rows = data.rows.map(function (row) {
			var short = row.available <= boot.low_stock_floor;
			return el("tr.is-clickable", {
				onclick: function () {
					window.location.href = "/tex/ledger?item=" + encodeURIComponent(row.item_code);
				}
			}, [
				el("td", {}, [
					el("div", { text: row.item_name }),
					el("div.muted", { text: [row.tex_size, row.tex_colour]
						.filter(Boolean).join(" · ") })
				]),
				el("td", {}, [el("span.mono.muted", { text: row.tex_style_code || row.item_code })]),
				el("td", { text: row.item_group }),
				el("td.num", {}, [el("span.chip" + (short ? ".chip-warn" : ""),
					{ text: K.qty(row.available, row.stock_uom) })]),
				el("td.num", { text: K.money(row.value) }),
				el("td", {}, [el("span.chip.chip-info", { text: "Ledger" })])
			]);
		});

		K.fill($("#body"), [el("section.panel", {}, [
			el("div.panel-head", {}, [
				el("h2", { text: view === "low" ? "Nearly out" : "On the shelves" }),
				el("div.sub", { text: data.total + " line(s)" })
			]),
			el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
				el("table.tbl", {}, [
					el("thead", {}, [el("tr", {}, [
						el("th", { text: "Item" }), el("th", { text: "Style" }),
						el("th", { text: "Group" }), el("th.num", { text: "On hand" }),
						el("th.num", { text: "Worth" }), el("th", {})
					])]),
					el("tbody", {}, rows.length ? rows : [
						el("tr", {}, [el("td", { colspan: 6 }, [
							el("div.empty", {}, [el("p", { text: "Nothing here." })])])])
					])
				])
			])]),
			K.pager(data, load)
		].filter(Boolean))]);
	}

	function drawStyles(styles) {
		K.fill($("#body"), styles.length ? styles.map(function (style) {
			var head = el("tr", {}, [el("th.axis", { text: "Colour" })].concat(
				style.sizes.map(function (s) { return el("th", { text: s }); })));

			var body = style.colours.map(function (colour) {
				return el("tr", {}, [el("td.axis", { text: colour })].concat(
					style.sizes.map(function (size) {
						var cell = style.cells[size + "|" + colour];
						return el("td", {}, [el("button.cell" + (cell && cell.available > 0 ? "" : " is-out"), {
							type: "button",
							disabled: !cell,
							title: cell ? cell.item_code : "",
							onclick: cell ? function () {
								window.location.href = "/tex/ledger?item="
									+ encodeURIComponent(cell.item_code);
							} : null
						}, [el("div.c-qty", { text: cell ? K.qty(cell.available) : "—" })])]);
					})));
			});

			return el("section.panel", {}, [
				el("div.panel-head", {}, [
					el("div", {}, [
						el("h2", { text: style.item_name }),
						el("div.sub", { text: [style.style_code, style.brand]
							.filter(Boolean).join(" · ") })
					]),
					el("span.chip", { text: K.qty(style.total) + " on hand" })
				]),
				el("div.panel-body", {}, [el("div.grid-wrap", {}, [
					el("table.run", {}, [el("thead", {}, [head]), el("tbody", {}, body)])
				])])
			]);
		}) : [el("section.panel", {}, [el("div.panel-body", {}, [
			el("div.empty", {}, [el("p", { text: "No styles in stock." })])
		])])]);
	}

	/* -------------------------------------------------------------- actions */
	function picker(onPick) {
		var search = el("input", { type: "search", placeholder: "Find an item…",
			autofocus: true });
		var results = el("div");
		search.addEventListener("input", K.debounce(function () {
			A3.call("a3_tex.api.stock.search_items", { query: search.value })
				.then(function (rows) {
					K.fill(results, rows.map(function (row) {
						return el("button.btn.btn-outline.btn-block", {
							text: row.item_name + " · " + K.qty(row.available, row.stock_uom),
							onclick: function () { onPick(row); }
						});
					}));
				}).catch(K.fail);
		}, 200));
		return { search: search, results: results };
	}

	function linesDialog(title, note, extra, submit) {
		var chosen = [];
		var list = el("div");
		var find = picker(function (row) {
			chosen.push({ item_code: row.item_code, item_name: row.item_name,
				qty: 1, uom: row.stock_uom, available: row.available });
			redraw();
		});

		function redraw() {
			K.fill(list, chosen.length ? chosen.map(function (line, index) {
				return el("div.line", {}, [
					el("div.line-top", {}, [
						el("div.line-name", { text: line.item_name }),
						el("div.line-meta", { text: "on hand " + K.qty(line.available, line.uom) })
					]),
					el("div.line-ctl", {}, [
						el("input", { type: "number", value: line.qty, step: "0.01", min: "0",
							onchange: function (e) { line.qty = Number(e.target.value || 0); } }),
						el("span.line-meta", { text: line.uom || "" }),
						el("button.btn.btn-quiet.btn-sm.x", { text: "Remove",
							onclick: function () { chosen.splice(index, 1); redraw(); } })
					])
				]);
			}) : [el("p.hint", { text: "Nothing picked yet." })]);
		}

		var box = K.modal({
			title: title, wide: true,
			body: [el("p.hint", { text: note })].concat(extra || []).concat([
				el("div.field", {}, [find.search]), find.results,
				el("div.field", {}, [el("label", { text: "Picked" })]), list
			]),
			foot: [
				el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Do it",
					onclick: function (event) {
						if (!chosen.length) { K.toast("Pick something first.", "bad"); return; }
						event.currentTarget.disabled = true;
						submit(chosen, box, event.currentTarget);
					}
				})
			]
		});
		redraw();
		return box;
	}

	function moveDialog() {
		var from = el("select", {}, boot.warehouses.map(function (w) {
			return el("option", { value: w, text: w, selected: w === boot.default_warehouse });
		}));
		var to = el("select", {}, boot.warehouses.map(function (w) {
			return el("option", { value: w, text: w });
		}));

		linesDialog("Move stock", "Shelf to shelf. This writes a Stock Entry.", [
			el("div.field-row", {}, [
				el("div.field", {}, [el("label", { text: "From" }), from]),
				el("div.field", {}, [el("label", { text: "To" }), to])
			])
		], function (lines, box, button) {
			A3.call("a3_tex.api.stock.move_stock", {
				payload: { from_warehouse: from.value, to_warehouse: to.value, items: lines }
			}).then(function (result) {
				box.close();
				K.toast("Moved " + result.moved + " line(s) · " + result.entry, "ok");
				start();
			}).catch(function (error) { button.disabled = false; K.fail(error); });
		});
	}

	function writeOffDialog() {
		linesDialog("Write off", "Damaged or lost — these go to the damaged shelf.",
			[], function (lines, box, button) {
			A3.call("a3_tex.api.stock.write_off", { payload: { items: lines } })
				.then(function (result) {
					box.close();
					K.toast("Written off · " + result.entry, "ok");
					start();
				}).catch(function (error) { button.disabled = false; K.fail(error); });
		});
	}

	function countDialog() {
		var where = el("select", {}, boot.warehouses.map(function (w) {
			return el("option", { value: w, text: w, selected: w === boot.default_warehouse });
		}));

		linesDialog("Stock count",
			"Type what is actually on the shelf. The books will be corrected to match.", [
				el("div.field", {}, [el("label", { text: "Shelf" }), where])
			], function (lines, box, button) {
			A3.call("a3_tex.api.stock.adjust_stock", {
				payload: { warehouse: where.value, items: lines }
			}).then(function (result) {
				box.close();
				K.toast("Counted " + result.counted + " line(s) · " + result.entry, "ok");
				start();
			}).catch(function (error) { button.disabled = false; K.fail(error); });
		});
	}

	document.addEventListener("DOMContentLoaded", start);
})();
