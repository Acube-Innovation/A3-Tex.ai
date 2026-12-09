/* A3-Tex.AI — /texmobile/lookup. Price check, no customer attached.
 *
 * "How much is this?", "Do you have it in XL?", "Is there more of this lot?" —
 * asked on the floor all day, mostly before anybody gives a name. Scan the tag
 * or type a few letters; the answer is the price, the size run with what is on
 * the shelf, and which other shop has it.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;

	function find(text) {
		var code = String(text || "").trim();
		if (!code) return Promise.resolve(false);
		return A3.call("a3_tex.api.floor.lookup", { code: code }).then(function (card) {
			if (card && card.kind === "session") {
				window.location.href = "/texmobile/session?name=" + encodeURIComponent(card.name);
				return true;
			}
			if (card) { K.clear($("#matches")); drawCard(card); return true; }

			/* Not a tag — a few letters of a name. Show what matches. */
			return A3.call("a3_tex.api.floor.stock", { query: code, in_stock_only: 0, limit: 24 })
				.then(function (rows) {
					drawMatches(rows);
					if (!rows.length) K.toast("Nothing in the shop for “" + code + "”.", "bad");
					return rows.length > 0;
				});
		}).catch(function (error) { TM.fail(error); return false; });
	}

	function drawMatches(rows) {
		K.fill($("#matches"), rows.map(function (row) {
			return el("button.tile" + (row.available ? "" : ".is-out"), {
				type: "button",
				onclick: function () {
					A3.call("a3_tex.api.floor.item", { item_code: row.item_code }).then(drawCard).catch(TM.fail);
				}
			}, [
				el("div.t-name", { text: row.item_name }),
				el("div.t-meta", { text: [row.tex_style_code, row.item_group].filter(Boolean).join(" · ") }),
				el("div.t-foot", {}, [el("span.t-rate", { text: K.money(row.rate) }),
					el("span.chip" + (row.available ? "" : ".chip-bad"), { text: K.qty(row.available) + " here" })])
			]);
		}));
	}

	function drawCard(card) {
		if (!card) return;
		var host = $("#card");
		var style = card.kind === "style";
		var grid = style ? card.grid : null;
		var name = style ? grid.template.item_name : card.item_name;

		var price, here;
		if (style) {
			var cells = Object.keys(grid.cells).map(function (k) { return grid.cells[k]; });
			var rates = cells.map(function (c) { return Number(c.rate || 0); }).filter(Boolean);
			var low = Math.min.apply(null, rates.length ? rates : [0]);
			var high = Math.max.apply(null, rates.length ? rates : [0]);
			price = low === high ? K.money(low) : K.money(low) + " – " + K.money(high);
			here = cells.reduce(function (sum, c) { return sum + Number(c.available || 0); }, 0);
		} else {
			price = K.money(card.rate) + (card.tex_sold_by === "Metre" ? " / m" : "");
			here = card.available;
		}

		var facts = card.facts || {};
		var parts = [
			el("div.tm-sheet-head", {}, [
				card.image ? el("img", { src: card.image, alt: "" }) : TM.thumb(null, name),
				el("div", {}, [
					el("h2", { text: name }),
					el("div.price", { text: price }),
					el("div.facts", {}, [
						(style ? grid.template.tex_style_code : card.tex_style_code)
							? el("span.chip", { text: style ? grid.template.tex_style_code : card.tex_style_code }) : null,
						facts.tex_fabric_type ? el("span.chip", { text: facts.tex_fabric_type }) : null,
						facts.tex_composition ? el("span.chip", { text: facts.tex_composition }) : null,
						facts.tex_width_inch ? el("span.chip", { text: facts.tex_width_inch + "″ wide" }) : null,
						card.tex_no_return ? el("span.chip.chip-warn", { text: "No returns" }) : null
					].filter(Boolean))
				])
			]),
			el("div.tm-stock-here", {}, [
				el("span.chip" + (here > 0 ? ".chip-ok" : ".chip-bad"), {
					text: K.qty(here, style ? "" : (card.tex_sold_by === "Metre" ? "m" : "")) + " here at "
						+ document.body.dataset.branch
				})
			].concat((card.elsewhere || []).map(function (row) {
				return el("span.chip.chip-info", { text: row.branch + " · " + K.qty(row.available) });
			})))
		];

		if (style) parts.push(runTable(grid, card.focus));
		if (!style && card.batches && card.batches.length) {
			parts.push(el("div.field", {}, [el("label", { text: "Dye lots on the shelf" }),
				el("div.tm-lots", {}, card.batches.map(function (b) {
					return el("div.tm-lot", {}, [el("span.grow", { text: "Lot " + b.batch_no }),
						el("span.chip", { text: K.qty(b.available, "m") })]);
				}))]));
		}
		if (card.slab_hint) parts.push(el("div.line-hint", { text: card.slab_hint }));

		K.fill(host, parts);
	}

	/* The size run, read-only: the number is what is on the shelf here. */
	function runTable(grid, focus) {
		var used = Object.keys(grid.cells);
		var sizes = (grid.sizes.length ? grid.sizes : [""]).filter(function (s) {
			return used.some(function (k) { return k.split("|")[0] === s; });
		});
		var colours = (grid.colours.length ? grid.colours : [""]).filter(function (c) {
			return used.some(function (k) { return k.split("|")[1] === c; });
		});
		return el("div.grid-wrap", {}, [el("table.run.tm-run", {}, [
			el("thead", {}, [el("tr", {}, [el("th.axis", { text: "Colour" })].concat(
				sizes.map(function (s) { return el("th", { text: s || "—" }); })))]),
			el("tbody", {}, colours.map(function (colour) {
				return el("tr", {}, [el("td.axis", { text: colour || "—" })].concat(sizes.map(function (size) {
					var cell = grid.cells[size + "|" + colour];
					if (!cell) return el("td", {}, [el("div.cell", {}, [el("div.c-new", { text: "—" })])]);
					return el("td", {}, [el("div.cell" + (cell.available > 0 ? "" : ".is-out")
						+ (cell.item_code === focus ? ".is-focus" : ""), {}, [
						el("div.c-qty", { text: K.qty(cell.available) }),
						el("div.c-new", { text: K.money(cell.rate, { bare: true }) })
					])]);
				})));
			}))
		])]);
	}

	document.addEventListener("DOMContentLoaded", function () {
		var scanner = new TM.Scanner($("#scanner"), {
			continuous: true,
			hint: "Point the camera at any hang tag to see its price and sizes.",
			onCode: function (code) { $("#q").value = code; return find(code); }
		});

		$("#find").addEventListener("submit", function (event) {
			event.preventDefault();
			find($("#q").value);
		});
		TM.onWedge(function (code) { $("#q").value = code; find(code).then(TM.feedback); });

		var first = document.body.dataset.code;
		if (first) find(first);
		else if (scanner) { $("#q").focus(); }
	});
})();
