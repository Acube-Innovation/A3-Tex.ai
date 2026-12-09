/* A3-Tex.AI — /tex/purchase. Entering a delivery, a grid at a time.
 *
 * A delivery is a list of lines, so entry is a grid: one row per line, Tab
 * across the fields, Enter for the next row, a typeahead in the item cell. A
 * garment style carries a colour and a size on its row; pick a style and those
 * two cells wake up. The whole run of a style — every colour and size at once —
 * comes from the variants popup rather than thirty rows typed by hand.
 *
 * The server takes two row shapes and this screen only reshapes into them at
 * the last moment: a flat item posts as { item_code, qty, … }, a variant as
 * { template, colour, run: { size: qty } }. Nothing on the server changed.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$, glyph = K.glyph;
	var boot = null;
	var seq = 0;
	var masters = null;   /* item groups, brands, sizes… — fetched once */
	var doc = { supplier: null, supplier_name: null, supplier_terms: null,
	            bill_no: "", bill_date: "", discount_percent: 0, discount_amount: 0,
	            rows: [], doctype: null, name: null };

	/* A cell to move the cursor to after the grid is rebuilt — structural edits
	 * (a new row, picking a style) redraw the table, and the cursor must land
	 * where the hand expects rather than at the top. */
	var focusAfter = null;

	function uid() { return "r" + (++seq); }

	function blankRow() {
		return { key: uid(), is_style: false, item_code: null, template: null,
		         item_name: "", colour: "", size: "", sizes: [], colours: [], cells: {},
		         qty: null, uom: "", conversion_factor: 1,
		         rate: null, mrp: null, selling_rate: null, slab_hint: null };
	}

	function start() {
		A3.call("a3_tex.api.purchase.bootstrap").then(function (data) {
			boot = data;
			doc.doctype = data.first_stage;
			$("#sub").textContent = "Buying into " + data.warehouse + " · "
				+ data.flow.toLowerCase();
			if (!doc.rows.length) doc.rows.push(blankRow());
			draw();
		}).catch(K.fail);
	}

	/* ---------------------------------------------------------------- draw */
	function draw() {
		K.fill($("#main"), [header(), grid(), el("div", { id: "foot" })]);
		K.fill($("#actions"), [
			el("button.btn.btn-outline.btn-sm", {
				type: "button", text: "Save as draft",
				disabled: !ready(), onclick: function () { save(false); }
			}),
			el("a.btn.btn-quiet", { href: "/tex/purchases", text: "All purchases" })
		]);
		drawFoot();
		scheduleTotals();
		restoreFocus();
	}

	function restoreFocus() {
		if (!focusAfter) return;
		var want = focusAfter; focusAfter = null;
		var node = document.querySelector(
			'[data-key="' + want.key + '"][data-col="' + want.col + '"]');
		if (node) { node.focus(); if (node.select) node.select(); }
	}

	/* Reshape into what the server takes — and only now. */
	function payload() {
		return {
			doctype: doc.doctype, name: doc.name, supplier: doc.supplier,
			bill_no: doc.bill_no, bill_date: doc.bill_date,
			discount_percent: doc.discount_percent,
			discount_amount: doc.discount_amount,
			rows: doc.rows.filter(hasItem).map(function (row) {
				if (row.is_style) {
					var run = {}; run[row.size || ""] = Number(row.qty || 0);
					return {
						template: row.template, item_name: row.item_name,
						colour: row.colour, run: run,
						rate: Number(row.rate || 0), mrp: Number(row.mrp || 0),
						selling_rate: Number(row.selling_rate || 0),
						sample_variant: (row.cells[cellKey(row)] || {}).item_code
					};
				}
				return {
					item_code: row.item_code, item_name: row.item_name,
					qty: Number(row.qty || 0), rate: Number(row.rate || 0),
					uom: row.uom, conversion_factor: row.conversion_factor || 1,
					mrp: Number(row.mrp || 0), selling_rate: Number(row.selling_rate || 0)
				};
			})
		};
	}

	function cellKey(row) { return (row.size || "") + "|" + (row.colour || ""); }
	function hasItem(row) { return Boolean(row.item_code || row.template); }
	function rowPieces(row) { return Number(row.qty || 0); }

	/* -------------------------------------------------------------- header */
	function header() {
		return el("section.panel", {}, [
			party(),
			el("div.panel-body", {}, [
				el("div.field-row-3", {}, [
					el("div.field", {}, [
						el("label", { text: "Their bill number" }),
						el("input", { type: "text", id: "bill_no", value: doc.bill_no,
							onchange: function (e) { doc.bill_no = e.target.value; } })
					]),
					el("div.field", {}, [
						el("label", { text: "Bill date" }),
						el("input", { type: "date", id: "bill_date", value: doc.bill_date,
							onchange: function (e) { doc.bill_date = e.target.value; } })
					]),
					el("div.field", {}, [
						el("label", { text: "Make a" }),
						el("select", { id: "stage",
							onchange: function (e) { doc.doctype = e.target.value; }
						}, boot.stages.map(function (stage) {
							return el("option", { value: stage, text: stage,
								selected: stage === doc.doctype });
						}))
					])
				])
			])
		]);
	}

	function party() {
		if (!doc.supplier) {
			return el("div.party-band", {}, [el("button.btn.btn-accent.btn-block", {
				type: "button",
				text: "No supplier yet - Tap to Add / Find",
				onclick: supplierDialog
			})]);
		}
		return el("div.party-band.is-named", {}, [el("div.party", {}, [
			el("span.party-face", { text: initials(doc.supplier_name) }),
			el("div.party-id", {}, [
				el("div.nm", { text: doc.supplier_name }),
				el("div.mo", { text: doc.supplier_terms || "No terms on file" })
			]),
			el("button.party-edit", {
				type: "button", title: "Change who this is from",
				"aria-label": "Change who this is from", onclick: supplierDialog
			}, [glyph("pencil") || document.createTextNode("Change")])
		])]);
	}

	function initials(name) {
		var parts = String(name || "").split(/\s+/).filter(Boolean);
		return parts.slice(0, 2).map(function (p) { return p.charAt(0).toUpperCase(); })
			.join("") || "?";
	}

	function terms(row) {
		return [row.category, row.credit_days ? row.credit_days + " days credit" : null]
			.filter(Boolean).join(" · ");
	}

	function supplierDialog() {
		var search = el("input", { type: "search", autofocus: true,
			placeholder: "Which mill or wholesaler?" });
		var results = el("div.stack");

		function show(rows) {
			K.fill(results, rows.length ? rows.map(function (row) {
				return el("button.btn.btn-outline.btn-block", {
					type: "button",
					text: row.supplier_name + (terms(row) ? " · " + terms(row) : ""),
					onclick: function () {
						doc.supplier = row.name;
						doc.supplier_name = row.supplier_name;
						doc.supplier_terms = terms(row);
						box.close();
						draw();
					}
				});
			}) : [el("p.hint", { text: "Nobody by that name yet." })]);
		}

		var run = K.debounce(function () {
			A3.call("a3_tex.api.suppliers.search", { query: search.value, limit: 8 })
				.then(show).catch(K.fail);
		}, 200);
		search.addEventListener("input", run);

		var box = K.modal({
			title: "Who is this from?",
			body: [el("div.field", {}, [search]), results],
			foot: [el("button.btn.btn-outline", { text: "Cancel",
				onclick: function () { box.close(); } })]
		});
		A3.call("a3_tex.api.suppliers.search", { limit: 8 }).then(show).catch(K.fail);
	}

	/* ---------------------------------------------------------------- grid */
	function grid() {
		var head = el("tr", {}, [
			el("th.pg-item", { text: "Item" }),
			el("th.pg-var", { text: "Colour" }),
			el("th.pg-var", { text: "Size" }),
			el("th.pg-num", { text: "Qty" }),
			el("th.pg-uom", { text: "UOM" }),
			el("th.pg-num", { text: "Cost" }),
			el("th.pg-num", { text: "MRP" }),
			el("th.pg-num", { text: "Sells at" }),
			el("th.pg-amt", { text: "Amount" }),
			el("th.pg-x", {})
		]);

		var body = [];
		doc.rows.forEach(function (row, index) {
			body.push(gridRow(row, index));
			if (row.slab_hint) {
				body.push(el("tr.pg-hintrow", {}, [
					el("td", { colspan: 10 }, [
						el("div.line-hint", { text: row.slab_hint })])
				]));
			}
		});

		var table = el("table.pgrid", {}, [
			el("thead", {}, [head]), el("tbody", {}, body)
		]);

		/* Enter anywhere in the grid (but not inside an open item menu — that
		 * handler stops the event first) starts the next line. It is the fastest
		 * thing a buyer's hands do, so it costs nothing but a keypress. */
		table.addEventListener("keydown", function (e) {
			if (e.key !== "Enter") return;
			var t = e.target;
			if (!t || !t.matches("input, select")) return;
			e.preventDefault();
			addRow();
		});

		return el("section.panel", {}, [
			el("div.panel-head", {}, [
				el("h2", { text: "What arrived" }),
				el("div.pg-tools", {}, [
					el("button.btn.btn-outline.btn-sm", {
						type: "button", title: "Name a style or item the shop has never bought",
						onclick: function () { newItemDialog("", null); }
					}, [glyph("tag"), document.createTextNode(" New item")]),
					el("button.btn.btn-outline.btn-sm", {
						type: "button", onclick: uploadDialog
					}, [glyph("upload"), document.createTextNode(" Upload")]),
					el("button.btn.btn-primary.btn-sm", {
						type: "button", text: "+ Add row", onclick: function () { addRow(); }
					})
				])
			]),
			el("div.pg-wrap", {}, [table]),
			el("p.pg-tip", { text: "Tab moves across · Enter starts a new row · "
				+ "pick a style to fill in its colour and size" })
		]);
	}

	function gridRow(row, index) {
		return el("tr.pg-row", { "data-row": row.key }, [
			el("td.pg-item", {}, [itemCombo(row)]),
			el("td.pg-var", {}, [row.is_style ? variantSelect(row, "colour") : muted()]),
			el("td.pg-var", {}, [row.is_style ? variantSelect(row, "size") : muted()]),
			el("td.pg-num", {}, [numCell(row, "qty", { step: row.is_style ? "1" : "0.01" })]),
			el("td.pg-uom", {}, [uomCell(row)]),
			el("td.pg-num", {}, [numCell(row, "rate", { step: "0.01" })]),
			el("td.pg-num", {}, [numCell(row, "mrp", { step: "1" })]),
			el("td.pg-num", {}, [numCell(row, "selling_rate",
				{ step: "1", onblur: function () { checkSlab(row); } })]),
			el("td.pg-amt", { "data-amt": row.key }, [
				document.createTextNode(K.money(rowPieces(row) * Number(row.rate || 0)))]),
			el("td.pg-x", {}, [rowMenu(row, index)])
		]);
	}

	function muted() { return el("span.pg-muted", { text: "—" }); }

	function uomCell(row) {
		if (row.is_style) return muted();
		return el("input.pg-in", {
			type: "text", value: row.uom || "", "data-key": row.key, "data-col": "uom",
			title: "Unit", "aria-label": "Unit for " + (row.item_name || "this line"),
			onchange: function (e) { row.uom = e.target.value; }
		});
	}

	function numCell(row, field, opts) {
		opts = opts || {};
		var input = el("input.pg-in.pg-r", {
			type: "number", step: opts.step || "1", min: "0",
			value: row[field] == null ? "" : row[field],
			"data-key": row.key, "data-col": field,
			"aria-label": field + " for " + (row.item_name || "this line"),
			oninput: function (e) {
				row[field] = e.target.value === "" ? null : Number(e.target.value);
				if (field === "qty" || field === "rate") liveAmount(row);
				if (field === "qty" || field === "rate") scheduleTotals();
			}
		});
		if (opts.onblur) input.addEventListener("blur", opts.onblur);
		return input;
	}

	/* Only the figures that moved, so typing a number never loses the cursor. */
	function liveAmount(row) {
		var cell = document.querySelector('[data-amt="' + row.key + '"]');
		if (cell) cell.textContent = K.money(rowPieces(row) * Number(row.rate || 0));
	}

	function rowMenu(row, index) {
		var buttons = [];
		if (row.is_style) {
			buttons.push(el("button.btn.btn-quiet.btn-sm", {
				type: "button", title: "Add every colour and size of this style",
				"aria-label": "Manage variants", onclick: function () { variantMatrix(row); }
			}, [glyph("grid") || document.createTextNode("Variants")]));
		}
		buttons.push(el("button.pg-del", {
			type: "button", text: "×", title: "Remove this line",
			"aria-label": "Remove this line",
			onclick: function () { removeRow(index); }
		}));
		return el("div.pg-rowmenu", {}, buttons);
	}

	function addRow() {
		var row = blankRow();
		doc.rows.push(row);
		focusAfter = { key: row.key, col: "item" };
		draw();
	}

	function removeRow(index) {
		doc.rows.splice(index, 1);
		if (!doc.rows.length) doc.rows.push(blankRow());
		draw();
	}

	/* --------------------------------------------------------- item combo */
	/* A typeahead in the item cell: type, the matches drop down, arrows move
	 * through them, Enter takes the highlighted one. Closed, Enter belongs to
	 * the grid (next row), so the combo only swallows the key while it is open. */
	function itemCombo(row) {
		var input = el("input.pg-in.pg-combo", {
			type: "text", value: row.item_name || "",
			placeholder: "Type a style, fabric or item…",
			autocomplete: "off", spellcheck: false,
			"data-key": row.key, "data-col": "item",
			"aria-label": "Item on this line"
		});
		var menu = el("div.combo-menu", { hidden: true });
		var wrap = el("div.combo", {}, [input, menu]);

		var state = { options: [], active: -1, open: false };

		function close() { state.open = false; menu.hidden = true; K.fill(menu, []); }

		function render() {
			K.fill(menu, state.options.length ? state.options.map(function (opt, i) {
				return el("div.combo-opt" + (i === state.active ? ".is-active" : ""), {
					onmousedown: function (e) { e.preventDefault(); pick(opt); }
				}, [
					el("span.combo-nm", { text: opt.item_name
						+ (opt.has_variants ? "  · style" : "") }),
					el("span.combo-meta", { text: [opt.tex_style_code, opt.item_group]
						.filter(Boolean).join("  ·  ") })
				]);
			}) : [el("div.combo-new", {
				onmousedown: function (e) {
					e.preventDefault();
					close();
					newItemDialog(input.value.trim(), function (opt) { pick(opt); });
				}
			}, [
				glyph("tag"),
				el("span", { text: input.value.trim()
					? "Create “" + input.value.trim() + "”…"
					: "Create a new item…" })
			])]);
			menu.hidden = false;
			state.open = true;
		}

		var run = K.debounce(function () {
			var q = input.value.trim();
			if (q.length < 1) { close(); return; }
			A3.call("a3_tex.api.catalogue.search", { query: q, limit: 10 })
				.then(function (rows) {
					state.options = rows; state.active = rows.length ? 0 : -1;
					render();
				}).catch(K.fail);
		}, 160);

		input.addEventListener("input", function () {
			row.item_name = input.value;   /* what they typed, until they pick */
			run();
		});

		input.addEventListener("keydown", function (e) {
			if (!state.open) return;                 /* closed: Enter falls to the grid */
			if (e.key === "ArrowDown") {
				state.active = Math.min(state.active + 1, state.options.length - 1);
				e.preventDefault(); e.stopPropagation(); render();
			} else if (e.key === "ArrowUp") {
				state.active = Math.max(state.active - 1, 0);
				e.preventDefault(); e.stopPropagation(); render();
			} else if (e.key === "Enter") {
				if (state.options[state.active]) {
					e.preventDefault(); e.stopPropagation();
					pick(state.options[state.active]);
				}
			} else if (e.key === "Escape") {
				e.stopPropagation(); close();
			} else if (e.key === "Tab") {
				close();
			}
		});

		input.addEventListener("blur", function () { setTimeout(close, 120); });

		function pick(opt) {
			close();
			if (opt.has_variants) { pickStyle(row, opt); }
			else { pickFlat(row, opt); }
		}

		return wrap;
	}

	function pickFlat(row, item) {
		row.is_style = false;
		row.template = null;
		row.item_code = item.item_code;
		row.item_name = item.item_name;
		row.uom = item.stock_uom || "";
		row.conversion_factor = 1;
		row.mrp = row.mrp || item.tex_mrp || null;
		row.selling_rate = row.selling_rate || item.rate || null;
		if (row.qty == null) row.qty = 1;
		focusAfter = { key: row.key, col: "qty" };
		draw();
	}

	function pickStyle(row, style) {
		A3.call("a3_tex.api.catalogue.variant_grid", { template: style.item_code })
			.then(function (g) {
				row.is_style = true;
				row.item_code = null;
				row.template = style.item_code;
				row.item_name = style.item_name;
				row.sizes = g.sizes || [];
				row.colours = g.colours || [];
				row.cells = g.cells || {};
				row.colour = row.colours[0] || "";
				row.size = row.sizes[0] || "";
				row.uom = (g.template && g.template.stock_uom) || "";
				row.mrp = row.mrp || (g.template && g.template.tex_mrp) || null;
				row.selling_rate = row.selling_rate
					|| (g.template && g.template.tex_mrp) || null;
				if (row.qty == null) row.qty = 1;
				focusAfter = { key: row.key, col: "colour" };
				draw();
			}).catch(K.fail);
	}

	function variantSelect(row, field) {
		var values = field === "colour" ? row.colours : row.sizes;
		if (!values.length) return muted();
		return el("select.pg-in", {
			"data-key": row.key, "data-col": field,
			"aria-label": field + " for " + row.item_name,
			onchange: function (e) { row[field] = e.target.value; }
		}, values.map(function (v) {
			return el("option", { value: v, text: v, selected: v === row[field] });
		}));
	}

	/* ---------------------------------------------------- manage variants */
	/* The whole run of a style at once: tick the colours and the sizes that came
	 * in, and every combination lands as its own row, ready for its quantity.
	 * This is the "thirty rows for one shirt" case done in two taps. */
	function variantMatrix(row) {
		var colours = row.colours.length ? row.colours : [""];
		var sizes = row.sizes.length ? row.sizes : [""];

		var cTicks = colours.map(function (c) {
			return { v: c, box: el("input", { type: "checkbox",
				checked: c === row.colour }) };
		});
		var sTicks = sizes.map(function (s) {
			return { v: s, box: el("input", { type: "checkbox", checked: true }) };
		});

		function ticked(list) {
			return list.filter(function (t) { return t.box.checked; })
				.map(function (t) { return t.v; });
		}

		var box = K.modal({
			title: "Add the run · " + row.item_name,
			wide: true,
			body: [
				el("p.hint", { text: "Tick the colours and sizes that arrived. Each "
					+ "combination becomes its own row for you to price and count." }),
				el("div.vm-cols", {}, [
					el("div", {}, [
						el("label.vm-h", { text: "Colours" }),
						el("div.vm-list", {}, cTicks.map(tickRow))
					]),
					el("div", {}, [
						el("label.vm-h", { text: "Sizes" }),
						el("div.vm-list", {}, sTicks.map(tickRow))
					])
				])
			],
			foot: [
				el("button.btn.btn-outline", { text: "Cancel",
					onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Add rows",
					onclick: function () {
						var cs = ticked(cTicks), ss = ticked(sTicks);
						if (!cs.length || !ss.length) {
							K.toast("Tick at least one colour and one size.", "bad");
							return;
						}
						spawnVariants(row, cs, ss);
						box.close();
					}
				})
			]
		});

		function tickRow(t) {
			return el("label.vm-tick", {}, [t.box,
				el("span", { text: t.v || "(only colour)" })]);
		}
	}

	function spawnVariants(source, colours, sizes) {
		/* The first combination fills the row they opened this from; the rest are
		 * fresh rows after it, so nothing already typed is thrown away. */
		var at = doc.rows.indexOf(source);
		var fresh = [];
		colours.forEach(function (c) {
			sizes.forEach(function (s) {
				fresh.push(Object.assign(blankRow(), {
					is_style: true, template: source.template, item_name: source.item_name,
					sizes: source.sizes, colours: source.colours, cells: source.cells,
					colour: c, size: s, uom: source.uom,
					rate: source.rate, mrp: source.mrp, selling_rate: source.selling_rate,
					qty: null
				}));
			});
		});
		var head = fresh.shift();
		doc.rows.splice(at, 1, head);          /* replace the opener */
		doc.rows.splice.apply(doc.rows, [at + 1, 0].concat(fresh));
		focusAfter = { key: head.key, col: "qty" };
		draw();
	}

	/* --------------------------------------------------------- slab hint */
	function checkSlab(row) {
		var probe = row.is_style ? (row.cells[cellKey(row)] || {}).item_code : row.item_code;
		if (!probe || !row.selling_rate) {
			if (row.slab_hint) { row.slab_hint = null; draw(); }
			return;
		}
		A3.call("a3_tex.api.purchase.suggest_selling_rate", {
			item_code: probe, purchase_rate: row.rate || 0, mrp: row.selling_rate
		}).then(function (hint) {
			row.slab_hint = hint.slab_hint || null;
			draw();
		}).catch(function () {});
	}

	/* ----------------------------------------------------- new item */
	/* The desk's Item form, brought to the counter. A buyer holding a bale of a
	 * style the shop has never carried names it here and posts the delivery on
	 * it — no trip to /app. What the form shows follows the kind, because a
	 * garment has sizes and a fabric has a dye lot, and neither wants the other's
	 * fields. The server (`catalogue.quick_item`) still owns every rule. */
	function loadMasters() {
		if (masters) return Promise.resolve(masters);
		return A3.call("a3_tex.api.catalogue.masters").then(function (m) {
			masters = m; return m;
		});
	}

	function newItemDialog(prefill, onCreated) {
		loadMasters().then(function (m) { buildItemForm(m, prefill, onCreated); })
			.catch(K.fail);
	}

	function buildItemForm(m, prefill, onCreated) {
		var pickedSizes = {}, pickedColours = {};

		var name = el("input", { type: "text", value: prefill || "", autofocus: true });
		var code = el("input", { type: "text", placeholder: "Left blank, the name is the code" });
		var style = el("input", { type: "text", placeholder: "e.g. KRT-4471" });
		var group = select(["", ].concat(m.item_groups || []), "");
		var brand = select(["", ].concat(m.brands || []), "");
		var uom = select(m.uoms || ["Nos"], "Nos");
		var hsn = hsnCombo();
		var mrp = el("input", { type: "number", min: "0", step: "1", placeholder: "0" });
		var noReturn = el("input", { type: "checkbox" });

		// Fabric-only
		var composition = el("input", { type: "text", placeholder: "e.g. 60% cotton 40% poly" });
		var gsm = el("input", { type: "number", min: "0", step: "1" });
		var width = el("input", { type: "number", min: "0", step: "0.5" });
		var fabric = select(["", ].concat(m.fabric_types || []), "");

		var kind = select(m.kinds || ["Garment"], "Garment");

		function chips(values, into) {
			return el("div.chip-pick", {}, (values || []).map(function (v) {
				var val = v.value || v;
				var b = el("button.chip-tog", { type: "button", text: val,
					onclick: function () {
						if (into[val]) { delete into[val]; b.classList.remove("is-on"); }
						else { into[val] = 1; b.classList.add("is-on"); }
					} });
				return b;
			}));
		}

		var sizeChips = chips(m.sizes, pickedSizes);
		var colourChips = chips(m.colours, pickedColours);

		/* Sections that appear or vanish with the kind. */
		var variantBlock = el("div", {}, [
			field("Sizes that come in this style", sizeChips),
			field("Colours", colourChips),
			el("p.hint", { text: "Tick any that apply — the shop can add more sizes or "
				+ "colours later just by buying them. Leave both empty for a one-off piece." })
		]);
		var fabricBlock = el("div", {}, [
			el("div.field-row", {}, [
				field("Composition", composition), field("Fabric type", fabric)
			]),
			el("div.field-row", {}, [field("GSM", gsm), field("Width (inch)", width)])
		]);

		function applyKind() {
			var k = kind.value;
			variantBlock.hidden = !(k === "Garment" || k === "Made-up");
			fabricBlock.hidden = k !== "Fabric";
			// UOM and the code hint follow the kind, the way quick_item defaults them.
			if (k === "Fabric" && uom.value === "Nos") uom.value = "Meter";
			if (k !== "Fabric" && uom.value === "Meter") uom.value = "Nos";
		}
		kind.addEventListener("change", applyKind);
		applyKind();

		var box = K.modal({
			title: "New item",
			wide: true,
			body: [
				field("What is it?", kind),
				el("div.field-row", {}, [
					field("Name", name), field("Item code (optional)", code)
				]),
				el("div.field-row-3", {}, [
					field("Item group", group), field("Brand", brand), field("Style code", style)
				]),
				el("div.field-row-3", {}, [
					field("HSN code", hsn.wrap), field("MRP", mrp),
					el("div.field", {}, [el("label", { text: "No returns" }),
						el("label.inline-check", {}, [noReturn,
							el("span", { text: "Cannot be brought back" })])])
				]),
				el("p.hint", { text: "HSN decides the GST rate. Copy it from a similar item "
					+ "or the supplier's bill; without it the item cannot be sold." }),
				variantBlock,
				fabricBlock
			],
			foot: [
				el("button.btn.btn-outline", { text: "Cancel",
					onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", { text: "Create item", onclick: create })
			]
		});

		function create(event) {
			if (!name.value.trim()) { K.toast("Give the item a name.", "bad"); return; }
			var button = event.currentTarget; button.disabled = true;

			A3.call("a3_tex.api.catalogue.quick_item", {
				payload: {
					item_name: name.value.trim(),
					item_code: code.value.trim() || null,
					tex_item_kind: kind.value,
					item_group: group.value || null,
					brand: brand.value || null,
					stock_uom: uom.value,
					gst_hsn_code: hsn.value() || null,
					tex_mrp: Number(mrp.value || 0),
					tex_style_code: style.value.trim() || null,
					tex_no_return: noReturn.checked ? 1 : 0,
					tex_composition: composition.value.trim() || null,
					tex_gsm: Number(gsm.value || 0),
					tex_width_inch: Number(width.value || 0),
					tex_fabric_type: fabric.value || null,
					sizes: Object.keys(pickedSizes),
					colours: Object.keys(pickedColours)
				}
			}).then(function (made) {
				box.close();
				K.toast(made.item_name + " created.", "ok");
				if (onCreated) onCreated({
					item_code: made.item_code, item_name: made.item_name,
					has_variants: made.has_variants, stock_uom: uom.value,
					tex_mrp: Number(mrp.value || 0)
				});
			}).catch(function (error) {
				button.disabled = false;
				K.fail(error);   /* the server's own words — e.g. "HSN code needed" */
			});
		}
	}

	function field(label, node) {
		return el("div.field", {}, [el("label", { text: label }), node]);
	}

	/* A search over the real HSN master — a picked code can never be rejected on
	 * save, the way a typed one can be (wrong length, or simply not a real code). */
	function hsnCombo() {
		var input = el("input.pg-combo", { type: "text", autocomplete: "off",
			spellcheck: false, placeholder: "Search HSN by code or description…" });
		var menu = el("div.combo-menu", { hidden: true });
		var wrap = el("div.combo", {}, [input, menu]);
		var st = { options: [], active: -1, open: false, picked: "" };

		function close() { st.open = false; menu.hidden = true; K.fill(menu, []); }
		function render() {
			K.fill(menu, st.options.length ? st.options.map(function (o, i) {
				return el("div.combo-opt" + (i === st.active ? ".is-active" : ""), {
					onmousedown: function (e) { e.preventDefault(); choose(o); }
				}, [
					el("span.combo-nm", { text: o.name }),
					el("span.combo-meta", { text: (o.description || "").slice(0, 52) })
				]);
			}) : [el("div.combo-empty", { text: "No HSN like that." })]);
			menu.hidden = false; st.open = true;
		}
		function choose(o) {
			st.picked = o.name; input.value = o.name; close();
		}
		var run = K.debounce(function () {
			st.picked = "";                       /* editing invalidates a prior pick */
			A3.call("a3_tex.api.catalogue.search_hsn", { query: input.value.trim() })
				.then(function (rows) {
					st.options = rows; st.active = rows.length ? 0 : -1; render();
				}).catch(K.fail);
		}, 180);
		input.addEventListener("input", run);
		input.addEventListener("keydown", function (e) {
			if (!st.open) return;
			if (e.key === "ArrowDown") { st.active = Math.min(st.active + 1, st.options.length - 1); e.preventDefault(); render(); }
			else if (e.key === "ArrowUp") { st.active = Math.max(st.active - 1, 0); e.preventDefault(); render(); }
			else if (e.key === "Enter" && st.options[st.active]) { e.preventDefault(); choose(st.options[st.active]); }
			else if (e.key === "Escape") { close(); }
		});
		input.addEventListener("blur", function () { setTimeout(close, 120); });

		return { wrap: wrap, value: function () {
			/* a picked code, or a code typed in full if the buyer knows it */
			return st.picked || input.value.trim();
		} };
	}

	function select(values, current) {
		return el("select", {}, values.map(function (v) {
			var val = v.value || v;
			return el("option", { value: val, text: val || "—",
				selected: val === current });
		}));
	}

	/* ------------------------------------------------------------- upload */
	function uploadDialog() {
		var box = K.modal({
			title: "Paste the mill's list",
			wide: true,
			body: [
				el("p.hint", { text: "One line each, from a spreadsheet or the bill. "
					+ "Columns, in order: item, colour, size, qty, cost, MRP, sells at. "
					+ "A style needs a colour and size; a fabric or accessory ignores them." }),
				el("textarea.pg-paste", { rows: 8, autofocus: true, spellcheck: false,
					placeholder: "KRT-4471\tMaroon\tL\t6\t420\t999\t749\n"
						+ "Cotton Shirting 60\"\t\t\t40\t95\t\t160" }),
				el("div", { id: "up-report" })
			],
			foot: [
				el("button.btn.btn-outline", { text: "Cancel",
					onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", { text: "Add to grid", onclick: parse })
			]
		});
		var area = box.box.querySelector(".pg-paste");

		function parse() {
			var text = area.value;
			if (!text.trim()) { K.toast("Nothing pasted yet.", "bad"); return; }
			A3.call("a3_tex.api.purchase.parse_upload", { text: text })
				.then(function (out) {
					(out.rows || []).forEach(function (r) {
						doc.rows.push(Object.assign(blankRow(), r,
							{ cells: r.cells || {} }));
					});
					pruneBlank();
					if (out.errors && out.errors.length) {
						K.fill($("#up-report", box.box), [
							el("div.up-err", {}, [
								el("div.up-err-h", { text: out.errors.length
									+ " line(s) could not be matched:" }),
								el("ul", {}, out.errors.map(function (m) {
									return el("li", { text: m }); }))
							]),
							el("p.hint", { text: (out.rows || []).length
								+ " line(s) added. Fix the rest above and add again, "
								+ "or close and type them in." })
						]);
						draw();
						if (out.rows && out.rows.length) K.toast(
							out.rows.length + " line(s) added.", "ok");
					} else {
						box.close();
						draw();
						K.toast((out.rows || []).length + " line(s) added.", "ok");
					}
				}).catch(K.fail);
		}
	}

	function pruneBlank() {
		doc.rows = doc.rows.filter(hasItem);
		if (!doc.rows.length) doc.rows.push(blankRow());
	}

	/* ------------------------------------------------------------- totals */
	var ZERO = { pieces: 0, before_gst: 0, discount: 0, gst: 0, after_gst: 0 };
	var sums = ZERO, sumsError = null, sumsSeq = 0;
	var scheduleTotals = K.debounce(function () { refreshTotals(); }, 280);

	function refreshTotals() {
		if (!ready()) { sums = ZERO; sumsError = null; sumsSeq++; drawFoot(); return; }
		var s = ++sumsSeq;
		A3.call("a3_tex.api.purchase.totals", { payload: payload() }).then(function (data) {
			if (s !== sumsSeq) return;
			sums = data; sumsError = null; drawFoot();
		}).catch(function (error) {
			if (s !== sumsSeq) return;
			sumsError = error.message; drawFoot();
		});
	}

	function sumRow(label, value, cls) {
		return el("div.cart-sub" + (cls ? "." + cls : ""), {}, [
			el("span", { text: label }), el("span", { text: value })
		]);
	}

	function drawFoot() {
		var live = ready();
		var clear = el("button.btn.btn-danger.btn-ico", {
			type: "button", title: "Clear this purchase", "aria-label": "Clear this purchase",
			disabled: !doc.rows.some(hasItem), onclick: clearPurchase
		}, [glyph("trash") || document.createTextNode("Clear")]);

		K.fill($("#foot"), [el("section.panel", {}, [el("div.panel-body", {}, [
			sumRow(K.qty(sums.pieces) + " piece(s) before GST", K.money(sums.before_gst)),
			sumRow("Discount", sums.discount ? "−" + K.money(sums.discount) : K.money(0),
				sums.discount ? "is-off" : null),
			sumRow("GST Amount", K.money(sums.gst)),
			el("div.cart-total", {}, [
				el("span.lbl", { text: "After GST" }),
				el("span.val", { text: K.money(sums.after_gst) })
			]),
			sumsError ? el("div.line-hint", { text: sumsError }) : null,
			el("div.cart-actions", {}, [
				clear,
				el("button.btn.btn-outline", { type: "button", text: "Discount",
					disabled: !live, onclick: discountDialog }),
				el("button.btn.btn-primary", { type: "button", text: "Post it",
					disabled: !live, onclick: function () { save(true); } })
			])
		].filter(Boolean))])]);
	}

	function clearPurchase() {
		var box = K.modal({
			title: "Clear this purchase?",
			body: [el("p", { text: doc.rows.filter(hasItem).length
				+ " line(s) will come off. Nothing has been posted, so nothing is "
				+ "undone in the books — but the delivery starts again." })],
			foot: [
				el("button.btn.btn-outline", { text: "Keep it",
					onclick: function () { box.close(); } }),
				el("button.btn.btn-danger", {
					text: "Clear it",
					onclick: function () {
						box.close();
						doc.rows = [blankRow()];
						doc.discount_percent = 0;
						doc.discount_amount = 0;
						draw();
					}
				})
			]
		});
	}

	/* ----------------------------------------------------------- discount */
	function discountDialog() {
		var full = Number(sums.after_gst || 0) + Number(sums.discount || 0);
		var percent = el("input", { type: "number", min: "0", max: "100", step: "0.5",
			value: doc.discount_percent || "", autofocus: true });
		var amount = el("input", { type: "number", min: "0", step: "0.01",
			value: doc.discount_amount || "" });
		var note = el("p.hint", {});

		function off() {
			var pc = Number(percent.value || 0);
			return pc ? full * pc / 100 : Number(amount.value || 0);
		}
		function retell() {
			var given = off();
			note.textContent = given
				? K.money(full) + " becomes " + K.money(full - given) + " — "
					+ K.money(given) + " off, GST included."
				: "What the mill took off the bottom of their bill.";
		}
		percent.addEventListener("input", function () {
			if (percent.value) amount.value = ""; retell();
		});
		amount.addEventListener("input", function () {
			if (amount.value) percent.value = ""; retell();
		});
		retell();

		var box = K.modal({
			title: "Discount",
			body: [
				el("p.hint", { text: "Their trade discount, either way it is written "
					+ "— the bill falls by the same amount, GST and all." }),
				el("div.field-row", {}, [
					el("div.field", {}, [el("label", { text: "Percent off" }), percent]),
					el("div.field", {}, [el("label", { text: "Or rupees off" }), amount])
				]),
				note
			],
			foot: [
				el("button.btn.btn-quiet", {
					text: "Take it off",
					onclick: function () {
						doc.discount_percent = 0; doc.discount_amount = 0;
						refreshTotals(); box.close();
					}
				}),
				el("button.btn.btn-outline", { text: "Cancel",
					onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Apply",
					onclick: function () {
						doc.discount_percent = Number(percent.value || 0);
						doc.discount_amount = Number(amount.value || 0);
						refreshTotals(); box.close();
					}
				})
			]
		});
	}

	function ready() { return Boolean(doc.supplier && doc.rows.some(function (row) {
		return hasItem(row) && Number(row.qty || 0) > 0;
	})); }

	/* ---------------------------------------------------------------- save */
	function save(andPost) {
		if (doc.doctype == null) doc.doctype = boot.first_stage;
		var stage = $("#stage");
		if (stage) doc.doctype = stage.value;

		A3.call("a3_tex.api.purchase.save_purchase", { payload: payload() })
		.then(function (saved) {
			doc.name = saved.name; doc.doctype = saved.doctype;
			if (!andPost) {
				K.toast("Saved " + saved.name + " · " + saved.lines + " line(s)", "ok");
				return null;
			}
			return A3.call("a3_tex.api.purchase.submit_purchase", {
				doctype: saved.doctype, name: saved.name, print_labels: 1
			});
		}).then(function (posted) {
			if (!posted) return;
			K.toast("Posted " + posted.name + " · "
				+ posted.prices_published + " price(s) published", "ok");
			if (posted.grn_url) window.open(posted.grn_url, "_blank");
			if (posted.labels && posted.labels.url) {
				K.modal({
					title: "Print the tags?",
					body: [el("p", { text: posted.labels.copies
						+ " stickers, one per piece." })],
					foot: [
						el("button.btn.btn-outline", { text: "Not now",
							onclick: function () { window.location.href = "/tex/purchases"; } }),
						el("a.btn.btn-primary", { href: posted.labels.url, target: "_blank",
							text: "Print tags" })
					]
				});
			} else {
				window.location.href = "/tex/purchases";
			}
		}).catch(K.fail);
	}

	document.addEventListener("DOMContentLoaded", start);
})();
