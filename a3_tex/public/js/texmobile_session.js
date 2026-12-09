/* A3-Tex.AI — /texmobile/session. One customer, one basket.
 *
 * Left: who they are and what they have picked. Right: two ways to add — the
 * camera reading hang tags, or the shop's stock on the tablet. Held upright,
 * the two become tabs at the foot. Every change goes to the server and the
 * basket is redrawn from its answer: the tablet never keeps a basket of its own.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var NAME = document.body.dataset.session;
	var boot = null;
	var doc = null;
	var scanner = null;
	var mode = "scan";
	var kind = "";
	var stockLoaded = false;
	var cameraWasOn = false;
	var recent = [];
	var freshLine = null;
	var pending = {};

	/* ---------------------------------------------------------------- boot */
	function start() {
		Promise.all([
			A3.call("a3_tex.api.floor.bootstrap"),
			A3.call("a3_tex.api.floor.get", { name: NAME })
		]).then(function (answers) {
			boot = answers[0];
			TM.setColours(boot.masters.colours);
			drawKinds();
			set(answers[1]);
		}).catch(function (error) {
			if (error && error.payload && /DoesNotExist/.test(error.payload.exc_type || "")) {
				TM.flash("That customer's session is gone — someone may have deleted it.", "bad");
				window.location.href = "/texmobile/home";
				return;
			}
			TM.fail(error);
		});
	}

	function set(data) {
		var before = doc;
		doc = data;
		draw();
		if (before && before.status !== data.status) announce(data);
	}

	function reload() {
		if (Object.keys(pending).length) return;
		A3.call("a3_tex.api.floor.get", { name: NAME }).then(set).catch(function () {
			/* a missed refresh is not worth a toast; the next one will land */
		});
	}

	function announce(now) {
		if (now.status === "At Counter") {
			K.toast((now.picked_by_name || "The cashier") + " has #" + now.token + " at "
				+ (now.counter_code || "the counter") + ".", "ok");
		} else if (now.status === "Billed") {
			TM.feedback(true);
			K.toast("#" + now.token + " billed — " + K.money(now.billed_amount) + ".", "ok");
		}
	}

	/* ---------------------------------------------------------------- draw */
	function draw() {
		drawTitle();
		drawActions();
		drawBanner();
		drawCustomer();
		drawLines();
		drawFoot();
		drawAdd();
		$("#tab-count").textContent = doc.item_count || 0;
	}

	function drawTitle() {
		K.fill($("#title"), [
			el("h1", {}, [TM.token(doc.token), el("span", { text: doc.customer_name })]),
			el("p", {}, [TM.statusChip(doc.status), el("span", {
				text: "with " + (doc.salesperson_name || "—") + " · since " + K.time(doc.opened_at)
			})])
		]);
		document.title = "#" + doc.token + " " + doc.customer_name + " · " + doc.branch;
	}

	function drawActions() {
		K.fill($("#actions"), [
			doc.items.length ? el("button.btn.btn-outline", {
				type: "button", title: "Send the list to the customer on WhatsApp",
				onclick: function () { TM.whatsapp(doc, boot.company); }
			}, [K.glyph("whatsapp"), el("span", { text: "WhatsApp" })]) : null,
			el("button.tm-icon-btn", { type: "button", title: "More", "aria-label": "More actions",
				onclick: menu }, [K.glyph("more")])
		].filter(Boolean));
	}

	function drawBanner() {
		var host = $("#banner");
		var tone = null, icon = null, text = null, extra = null;

		if (doc.status === "Sent to Counter") {
			tone = "is-sent"; icon = "send";
			text = "Sent to the counter " + TM.ago(doc.sent_at) + ". The customer says token #"
				+ doc.token + " — you can still add to the basket.";
			extra = el("button.btn.btn-sm.btn-outline", { type: "button", onclick: showHandoff },
				[K.glyph("qr"), "Show QR"]);
		} else if (doc.status === "At Counter") {
			tone = "is-counter"; icon = "bag"; text = doc.locked_reason;
		} else if (doc.status === "Billed") {
			tone = "is-billed"; icon = "check";
			text = "Billed " + K.money(doc.billed_amount) + " on " + doc.sales_invoice
				+ (doc.counter_code ? " at " + doc.counter_code : "") + ". Well done.";
		} else if (doc.status === "Cancelled") {
			tone = "is-lost"; icon = "undo";
			text = "Didn't buy — " + (doc.cancel_reason || "no reason given")
				+ (doc.cancel_note ? ": " + doc.cancel_note : "") + ".";
			extra = doc.can_reopen ? el("button.btn.btn-sm.btn-primary", { type: "button", onclick: reopen },
				[K.glyph("undo"), "They came back — reopen"]) : null;
		} else if (doc.locked_reason) {
			tone = ""; icon = "user"; text = doc.locked_reason;
		}

		host.hidden = !text;
		host.className = "tm-banner" + (tone ? " " + tone : "");
		if (text) K.fill(host, [K.glyph(icon), el("span.grow", { text: text }), extra].filter(Boolean));
	}

	function drawCustomer() {
		var host = $("#customer");
		host.classList.add("is-named");

		var notes = [];
		var card = doc.customer_card;
		if (card && card.customer) {
			notes.push(el("span.chip", { text: "Returning · " + card.visits + (card.visits === 1 ? " visit" : " visits")
				+ (card.last_visit ? " · last " + K.date(card.last_visit) : "") }));
			if (card.last_items && card.last_items.length) {
				notes.push(el("span.chip", { text: "Bought " + card.last_items[0] }));
			}
		}
		if (doc.notes) notes.push(el("span", { text: doc.notes.replace(/\n/g, " · ") }));

		K.fill(host, [
			el("div.party", {}, [
				el("span.party-face", { text: TM.initials(doc.customer_name) }),
				el("div.party-id", {}, [
					el("div.nm", { text: doc.customer_name }),
					el("div.mo", { text: TM.mobile(doc.mobile_no) })
				]),
				doc.can_edit ? el("button.party-edit", { type: "button", title: "Change name, number or note",
					"aria-label": "Change name, number or note", onclick: editSheet }, [K.glyph("pencil")]) : null
			].filter(Boolean)),
			notes.length ? el("div.tm-party-note", {}, notes) : null
		].filter(Boolean));
	}

	/* ------------------------------------------------------------- the lines */
	function drawLines() {
		var host = $("#lines");
		if (!doc.items.length) {
			K.fill(host, [el("div.empty", {}, [
				K.glyph("bag"),
				el("h3", { text: "The basket is empty" }),
				el("p", { text: doc.can_edit
					? "Scan a hang tag, or pick from the shop's stock."
					: "Nothing was picked for this customer." })
			])]);
			return;
		}
		K.fill(host, doc.items.map(lineRow));
		if (freshLine) {
			var node = host.querySelector('[data-row="' + freshLine + '"]');
			if (node) {
				node.scrollIntoView({ block: "nearest", behavior: "smooth" });
				setTimeout(function () { node.classList.remove("is-new"); }, 900);
			}
			freshLine = null;
		}
	}

	function unit(line) { return line.by_metre ? (line.uom === "Meter" ? "m" : (line.uom || "m")) : ""; }

	function lineRow(line) {
		var amount = el("div.tm-line-amt", {}, [K.money(line.amount),
			el("small", { text: K.qty(line.qty, unit(line)) + " × " + K.money(line.rate) })]);
		var short = line.qty > line.available
			? el("div.line-hint", { text: line.available > 0
				? "Only " + K.qty(line.available, unit(line)) + " on the shelf here."
				: "None on the shelf here — check the back store." })
			: null;

		var controls;
		if (doc.can_edit) {
			controls = [
				stepper(line, amount),
				el("span.grow"),
				el("button.tm-mini", { type: "button", title: "A note for the counter",
					"aria-label": "Note on " + line.item_name, onclick: function () { noteSheet(line); } },
					[K.glyph("pencil")]),
				el("button.tm-mini.is-danger", { type: "button", title: "Take it out",
					"aria-label": "Take " + line.item_name + " out", onclick: function () { removeLine(line); } },
					[K.glyph("trash")])
			];
		} else {
			controls = [el("span.line-meta", { text: line.source === "Scan" ? "Scanned" : "From stock" })];
		}

		return el("div.tm-line" + (line.name === freshLine ? ".is-new" : ""), { dataset: { row: line.name } }, [
			TM.thumb(line.image, line.item_name),
			el("div", {}, [
				el("div.tm-line-name", { text: line.item_name }),
				el("div.line-marks", {}, TM.marks(line)),
				line.note ? el("div.tm-line-note", { text: "“" + line.note + "”" }) : null
			].filter(Boolean)),
			amount,
			el("div.tm-line-ctl", {}, controls),
			short
		].filter(Boolean));
	}

	/* Minus, the number, plus. Garments step by one and never go below one —
	 * taking a piece out is the bin, on purpose. Cloth steps by half a metre,
	 * and tapping the number opens the metre pad. */
	function stepper(line, amount) {
		var step = line.by_metre ? 0.5 : 1;
		var least = line.by_metre ? 0.1 : 1;
		var value = el("button.val", { type: "button", text: K.qty(line.qty, unit(line)) });
		var minus = el("button", { type: "button", "aria-label": "One less", disabled: line.qty - step < least },
			[K.glyph("minus")]);

		function nudge(delta) {
			var next = Math.round((line.qty + delta) * 100) / 100;
			if (next < least) return;
			line.qty = next;
			line.amount = line.qty * line.rate;
			value.textContent = K.qty(line.qty, unit(line));
			minus.disabled = line.qty - step < least;
			amount.firstChild.textContent = K.money(line.amount);
			send(line);
		}
		minus.addEventListener("click", function () { nudge(-step); });
		value.addEventListener("click", function () {
			if (line.by_metre) metrePad(line); else countPad(line);
		});

		return el("div.tm-step", {}, [
			minus, value,
			el("button", { type: "button", "aria-label": "One more", onclick: function () {
				if (!line.by_metre && line.qty + 1 > line.available && line.available >= 0) {
					K.toast("Only " + K.qty(line.available) + " on the shelf here.", "bad");
				}
				nudge(step);
			} }, [K.glyph("plus")])
		]);
	}

	/* Taps arrive faster than a round trip; only the last one is sent. */
	function send(line) {
		clearTimeout(pending[line.name]);
		pending[line.name] = setTimeout(function () {
			A3.call("a3_tex.api.floor.set_line", { name: NAME, row: line.name, qty: line.qty })
				.then(function (data) { delete pending[line.name]; set(data); })
				.catch(function (error) { delete pending[line.name]; TM.fail(error); reload(); });
		}, 450);
	}

	function countPad(line) {
		var input = el("input", { type: "number", inputmode: "numeric", min: "1", step: "1", value: line.qty });
		var box = K.modal({
			title: "How many — " + line.item_name,
			body: [el("div.field", {}, [input]),
				line.available ? el("p.hint", { text: K.qty(line.available) + " on the shelf here." }) : null
			].filter(Boolean),
			foot: [el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", { text: "Set", onclick: function () {
					var n = Math.round(Number(input.value || 0));
					if (n < 1) { K.toast("At least one — use the bin to take it out.", "bad"); return; }
					box.close();
					setLine(line, { qty: n });
				} })]
		});
		input.select();
	}

	function metrePad(line) {
		measureSheet({ item_code: line.item_code, item_name: line.item_name, rate: line.rate,
			available: line.available, stock_uom: line.uom, batches: null }, {
			qty: line.qty, onSet: function (qty) { setLine(line, { qty: qty }); }
		});
	}

	function setLine(line, change) {
		A3.call("a3_tex.api.floor.set_line", Object.assign({ name: NAME, row: line.name }, change))
			.then(set).catch(TM.fail);
	}

	function removeLine(line) {
		A3.call("a3_tex.api.floor.remove_line", { name: NAME, row: line.name }).then(function (data) {
			set(data);
			K.toast(line.item_name + " taken out.", "ok");
		}).catch(TM.fail);
	}

	function noteSheet(line) {
		var input = el("input", { type: "text", value: line.note || "", maxlength: "140",
			placeholder: "Shorten sleeves by 1 inch · gift wrap · matching lining…" });
		var box = K.modal({
			title: "Note — " + line.item_name,
			body: [el("p.hint", { text: "Printed nowhere; shown to the cashier with this line." }),
				el("div.field", {}, [input])],
			foot: [
				line.note ? el("button.btn.btn-quiet", { text: "Clear", onclick: function () {
					box.close(); setLine(line, { note: "" }); } }) : null,
				el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", { text: "Save", onclick: function () {
					box.close(); setLine(line, { note: input.value }); } })
			].filter(Boolean)
		});
	}

	/* ------------------------------------------------------------- the foot */
	function drawFoot() {
		var pieces = 0, metres = 0;
		doc.items.forEach(function (line) { if (line.by_metre) metres += line.qty; else pieces += line.qty; });
		var said = [];
		if (pieces) said.push(K.qty(pieces) + (pieces === 1 ? " piece" : " pieces"));
		if (metres) said.push(K.qty(metres, "m") + " of cloth");

		var main = null;
		if (doc.status === "Open" && doc.can_edit) {
			main = el("button.btn.btn-primary.btn-lg", { type: "button", disabled: !doc.items.length,
				onclick: sendToCounter }, [K.glyph("send"), "Send to counter"]);
		} else if (doc.status === "Sent to Counter") {
			main = el("button.btn.btn-accent.btn-lg", { type: "button", onclick: showHandoff },
				[K.glyph("qr"), "Show token #" + doc.token]);
		} else if (doc.status === "Cancelled" && doc.can_reopen) {
			main = el("button.btn.btn-primary.btn-lg", { type: "button", onclick: reopen },
				[K.glyph("undo"), "Reopen"]);
		} else {
			main = el("a.btn.btn-outline.btn-lg", { href: "/texmobile/home" }, [K.glyph("back"), "Back to customers"]);
		}

		K.fill($("#foot"), [
			el("div.tm-sum", {}, [
				el("span.lbl", { text: said.length ? said.join(" · ") : "Nothing yet" }),
				el("span.val", { text: K.money(doc.status === "Billed" ? doc.billed_amount : doc.estimated_total) })
			]),
			el("p.tm-sum-note", { text: doc.status === "Billed"
				? "What the customer paid, GST included."
				: "Estimate before GST and any discount — the counter works out the bill." }),
			el("div.tm-foot-actions", {}, [
				el("button.btn.btn-outline.btn-lg.btn-ico", { type: "button", title: "WhatsApp the list",
					"aria-label": "WhatsApp the list", disabled: !doc.items.length,
					onclick: function () { TM.whatsapp(doc, boot.company); } }, [K.glyph("whatsapp")]),
				el("button.btn.btn-outline.btn-lg.btn-ico", { type: "button", title: "Token and QR for the counter",
					"aria-label": "Token and QR for the counter", disabled: !doc.items.length, onclick: showHandoff },
					[K.glyph("qr")]),
				main
			])
		]);
	}

	/* ---------------------------------------------------------- the add side */
	function drawAdd() {
		var locked = !doc.can_edit;
		var add = $("#add");
		var notice = $("#add-locked");

		if (locked) {
			if (scanner && scanner.running) scanner.stop(true);
			$("#modes").hidden = true;
			$("#mode-scan").hidden = true;
			$("#mode-stock").hidden = true;
			if (!notice) {
				notice = el("div.empty", { id: "add-locked" });
				add.appendChild(notice);
			}
			K.fill(notice, [K.glyph("bag"), el("h3", { text: "Nothing more can go in" }),
				el("p", { text: doc.locked_reason || "" })]);
			return;
		}

		if (notice) notice.remove();
		$("#modes").hidden = false;
		setMode(mode, true);
		if (!scanner) {
			scanner = new TM.Scanner($("#scanner"), {
				auto: true, continuous: true, onCode: onCode,
				hint: "Hold each hang tag up to the camera. It goes straight into the basket — keep going."
			});
		}
	}

	function setMode(next, quiet) {
		mode = next;
		K.$$("#modes button").forEach(function (b) { b.classList.toggle("is-on", b.dataset.mode === next); });
		$("#mode-scan").hidden = next !== "scan";
		$("#mode-stock").hidden = next !== "stock";

		if (!scanner || quiet) {
			if (next === "stock" && !stockLoaded) loadStock();
			return;
		}
		if (next === "stock") {
			cameraWasOn = scanner.running;
			if (scanner.running) scanner.stop(true);
			if (!stockLoaded) loadStock();
			setTimeout(function () { $("#stock-q").focus(); }, 50);
		} else if (cameraWasOn) {
			scanner.start();
		}
	}

	function setPane(pane) {
		$("#split").dataset.pane = pane;
		K.$$("#tabbar button").forEach(function (b) { b.classList.toggle("is-on", b.dataset.pane === pane); });
		if (pane === "scan" || pane === "stock") setMode(pane);
		else if (scanner && scanner.running && window.matchMedia("(max-width: 980px)").matches) {
			cameraWasOn = true;
			scanner.stop(true);
		}
	}

	/* What the camera, a Bluetooth scanner or the box read. */
	function onCode(code) {
		code = String(code || "").trim();
		if (!code) return Promise.resolve(false);
		if (/^TEX-SS-/i.test(code)) {
			K.toast("That is a customer's QR, not a hang tag.", "bad");
			remember(code, "A customer's QR — not a tag", false);
			return Promise.resolve(false);
		}
		return A3.call("a3_tex.api.floor.scan", { name: NAME, code: code }).then(function (r) {
			if (r.kind === "added") {
				freshLine = r.line;
				set(r.session);
				remember(code, r.item_name, true);
				K.toast("Added " + r.item_name + (r.available <= 0 ? " — none left on the shelf" : ""),
					r.available <= 0 ? "bad" : "ok");
				return true;
			}
			if (r.kind === "style") {
				remember(code, r.grid.template.item_name + " — pick the size", true);
				styleSheet(r.grid, { source: "Scan" });
				return true;
			}
			if (r.kind === "measure") {
				remember(code, r.item.item_name + " — how many metres?", true);
				measureSheet(r.item, { source: "Scan" });
				return true;
			}
			remember(code, "Nothing in the shop with this tag", false);
			K.toast("No item with the tag " + code + ".", "bad");
			return false;
		}).catch(function (error) {
			remember(code, error.message, false);
			TM.fail(error);
			return false;
		});
	}

	function remember(code, text, ok) {
		recent.unshift({ code: code, text: text, ok: ok, at: new Date() });
		recent = recent.slice(0, 6);
		K.fill($("#recent"), recent.length ? [el("h3", { text: "Just scanned" })].concat(recent.map(function (r) {
			return el("div.hit" + (r.ok ? ".is-ok" : ".is-bad"), {}, [
				K.glyph(r.ok ? "check" : "close"),
				el("span", { text: r.text }),
				el("span.when", { text: r.code })
			]);
		})) : []);
	}

	/* ---------------------------------------------------------------- stock */
	var KINDS = [["", "Everything"], ["Garment", "Garments"], ["Fabric", "Fabric"], ["Made-up", "Home"],
	             ["Accessory", "Accessories"]];

	function drawKinds() {
		K.fill($("#kinds"), KINDS.map(function (pair) {
			var chip = el("button.tm-chip" + (pair[0] === kind ? ".is-on" : ""), { type: "button", text: pair[1] });
			chip.addEventListener("click", function () {
				kind = pair[0];
				K.$$("#kinds .tm-chip").forEach(function (c) { c.classList.toggle("is-on", c === chip); });
				loadStock();
			});
			return chip;
		}));
	}

	var loadStock = K.debounce(function () {
		stockLoaded = true;
		A3.call("a3_tex.api.floor.stock", {
			query: $("#stock-q").value, kind: kind, in_stock_only: $("#stock-in").checked ? 1 : 0, limit: 60
		}).then(drawTiles).catch(TM.fail);
	}, 220);

	function drawTiles(rows) {
		if (!rows.length) {
			K.fill($("#stock-tiles"), [el("div.empty", {}, [el("h3", { text: "Nothing found" }),
				el("p", { text: "Try the style number or a colour, or include what is out of stock." })])]);
			return;
		}
		K.fill($("#stock-tiles"), rows.map(function (row) {
			var out = !row.available;
			var photo = boot.show_images && row.image ? el("img.t-photo", { src: row.image, alt: "", loading: "lazy" }) : null;
			return el("button.tile" + (out ? ".is-out" : "") + (photo ? ".has-photo" : ""), {
				type: "button", onclick: function () { openItem(row.item_code); }
			}, [
				photo,
				el("div.t-name", { text: row.item_name }),
				el("div.t-meta", {}, [row.item_group ? el("span.t-cat", { text: row.item_group }) : null,
					[row.tex_style_code, row.brand].filter(Boolean).join(" · ")].filter(Boolean)),
				el("div.t-foot", {}, [
					el("span.t-rate", { text: K.money(row.rate) + (row.tex_sold_by === "Metre" ? "/m" : "") }),
					el("span.chip" + (out ? ".chip-bad" : ""), { text: row.has_variants
						? K.qty(row.available) + " in stock" : K.qty(row.available, row.stock_uom) })
				])
			].filter(Boolean));
		}));
	}

	function openItem(code) {
		A3.call("a3_tex.api.floor.item", { item_code: code }).then(function (card) {
			if (!card) { K.toast("That item is no longer in the catalogue.", "bad"); return; }
			if (card.kind === "style") styleSheet(card.grid, { card: card, source: "Stock" });
			else if (card.tex_sold_by === "Metre") measureSheet(card, { source: "Stock" });
			else pieceSheet(card);
		}).catch(TM.fail);
	}

	/* --------------------------------------------------------------- sheets */
	function sheet(options) {
		if (scanner) scanner.pause(true);
		var onClose = options.onClose;
		options.onClose = function () {
			if (scanner) scanner.pause(false);
			if (onClose) onClose();
		};
		return K.modal(options);
	}

	function elsewhere(list) {
		if (!list || !list.length) return null;
		return el("div.tm-elsewhere", {}, [K.glyph("store"), "Also at"].concat(list.map(function (row) {
			return el("span.chip.chip-info", { text: row.branch + " · " + K.qty(row.available) });
		})));
	}

	function head(item, priceText) {
		var facts = item.facts || {};
		return el("div.tm-sheet-head", {}, [
			item.image ? el("img", { src: item.image, alt: "" }) : TM.thumb(null, item.item_name),
			el("div", {}, [
				el("div.price", {}, [priceText,
					item.tex_mrp && Number(item.tex_mrp) > Number(item.rate)
						? el("span.mrp", { text: K.money(item.tex_mrp) }) : null].filter(Boolean)),
				el("div.facts", {}, [
					item.tex_style_code ? el("span.chip", { text: item.tex_style_code }) : null,
					facts.tex_fabric_type ? el("span.chip", { text: facts.tex_fabric_type }) : null,
					facts.tex_composition ? el("span.chip", { text: facts.tex_composition }) : null,
					facts.tex_width_inch ? el("span.chip", { text: facts.tex_width_inch + "″ wide" }) : null
				].filter(Boolean)),
				elsewhere(item.elsewhere)
			].filter(Boolean))
		]);
	}

	/* The size run. Each tap on a cell is one more piece; the badge takes one off. */
	function styleSheet(grid, options) {
		options = options || {};
		var picks = {};
		var cells = grid.cells;
		var used = Object.keys(cells);
		var sizes = (grid.sizes.length ? grid.sizes : [""]).filter(function (s) {
			return used.some(function (k) { return k.split("|")[0] === s; });
		});
		var colours = (grid.colours.length ? grid.colours : [""]).filter(function (c) {
			return used.some(function (k) { return k.split("|")[1] === c; });
		});
		var total = el("span.tm-sheet-total");
		var addButton = el("button.btn.btn-primary.btn-lg", { type: "button", text: "Add to basket", disabled: true });

		function retotal() {
			var n = 0, money = 0;
			Object.keys(picks).forEach(function (code) {
				n += picks[code].qty; money += picks[code].qty * picks[code].rate;
			});
			total.textContent = n ? n + (n === 1 ? " piece · " : " pieces · ") + K.money(money) : "Tap a size to add it";
			addButton.disabled = !n;
			addButton.textContent = n ? "Add " + n + " to basket" : "Add to basket";
		}

		function cellButton(cell) {
			var badge = el("span.c-pick");
			var button = el("button.cell" + (cell.available <= 0 ? ".is-out" : "")
				+ (options.focus === cell.item_code ? ".is-focus" : ""), {
				type: "button", title: cell.item_code, disabled: cell.available <= 0
			}, [
				el("div.c-qty", { text: K.qty(cell.available) }),
				el("div.c-new", { text: K.money(cell.rate, { bare: true }) })
			]);
			function paint() {
				var p = picks[cell.item_code];
				button.classList.toggle("is-picked", !!p);
				if (p) { badge.textContent = p.qty; if (!badge.parentNode) button.appendChild(badge); }
				else if (badge.parentNode) badge.remove();
				retotal();
			}
			button.addEventListener("click", function () {
				var p = picks[cell.item_code] || { qty: 0, rate: cell.rate };
				if (p.qty + 1 > cell.available) {
					K.toast("Only " + K.qty(cell.available) + " in " + [cell.size, cell.colour].filter(Boolean).join(" ")
						+ " here.", "bad");
					return;
				}
				p.qty += 1;
				picks[cell.item_code] = p;
				paint();
			});
			badge.addEventListener("click", function (event) {
				event.stopPropagation();
				var p = picks[cell.item_code];
				if (!p) return;
				p.qty -= 1;
				if (p.qty <= 0) delete picks[cell.item_code];
				paint();
			});
			return button;
		}

		var table = el("table.run.tm-run", {}, [
			el("thead", {}, [el("tr", {}, [el("th.axis", { text: "Colour" })].concat(
				sizes.map(function (s) { return el("th", { text: s || "—" }); })))]),
			el("tbody", {}, colours.map(function (colour) {
				return el("tr", {}, [el("td.axis", { text: colour || "—" })].concat(sizes.map(function (size) {
					var cell = cells[size + "|" + colour];
					return el("td", {}, [cell ? cellButton(cell)
						: el("button.cell", { type: "button", disabled: true }, [el("div.c-new", { text: "—" })])]);
				})));
			}))
		]);

		var rates = used.map(function (k) { return Number(cells[k].rate || 0); }).filter(Boolean);
		var low = Math.min.apply(null, rates.length ? rates : [0]);
		var high = Math.max.apply(null, rates.length ? rates : [0]);
		var card = Object.assign({ item_name: grid.template.item_name, tex_style_code: grid.template.tex_style_code,
			tex_mrp: grid.template.tex_mrp }, options.card || {});

		var box = sheet({
			title: grid.template.item_name,
			wide: true,
			body: [
				head(card, low === high ? K.money(low) : K.money(low) + " – " + K.money(high)),
				el("p.hint", { text: "Tap a size to add one; tap again for another. The number is what is on the shelf here." }),
				el("div.grid-wrap", {}, [table])
			],
			foot: [total, el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				addButton]
		});
		retotal();

		addButton.addEventListener("click", function () {
			var lines = Object.keys(picks).map(function (code) {
				return { item_code: code, qty: picks[code].qty, source: options.source || "Stock" };
			});
			addButton.disabled = true;
			add(lines).then(function () { box.close(); }).catch(function () { addButton.disabled = false; });
		});
	}

	/* Cloth: how many metres, and from which dye lot. */
	var PRESETS = [0.5, 1, 1.25, 1.5, 2, 2.25, 2.5, 3, 3.5, 4, 5, 6];

	function measureSheet(item, options) {
		options = options || {};
		var editing = !!options.onSet;
		var metres = el("input", { type: "number", inputmode: "decimal", step: "0.05", min: "0.1",
			value: options.qty || "", placeholder: "0.00" });
		var note = el("input", { type: "text", maxlength: "140", placeholder: "For a blouse · matching lining…" });
		var lot = null;
		var total = el("span.tm-sheet-total");
		var go = el("button.btn.btn-primary.btn-lg", { type: "button" });

		function qty() { return Math.round(Number(metres.value || 0) * 100) / 100; }
		function retotal() {
			var q = qty();
			total.textContent = q ? K.qty(q, "m") + " · " + K.money(q * Number(item.rate || 0)) : "How many metres?";
			go.disabled = !(q > 0);
			go.textContent = editing ? "Set " + (q ? K.qty(q, "m") : "") : (q ? "Add " + K.qty(q, "m") : "Add");
		}
		metres.addEventListener("input", retotal);

		var presets = el("div.tm-presets", {}, PRESETS.map(function (value) {
			return el("button.tm-chip", { type: "button", text: K.qty(value) + " m", onclick: function () {
				metres.value = value; retotal();
			} });
		}));

		var lots = null;
		var batches = item.batches || [];
		if (!editing && batches.length) {
			var rows = [];
			var choose = function (row, value) {
				lot = value;
				rows.forEach(function (r) { r.classList.toggle("is-on", r === row); });
			};
			var any = el("label.tm-lot.is-on", {}, [el("input", { type: "radio", name: "lot", checked: true }),
				el("span.grow", { text: "Any lot — the counter picks" })]);
			any.addEventListener("click", function () { choose(any, null); });
			rows.push(any);
			batches.forEach(function (b) {
				var row = el("label.tm-lot", {}, [el("input", { type: "radio", name: "lot" }),
					el("span.grow", { text: "Lot " + b.batch_no }),
					el("span.chip", { text: K.qty(b.available, "m") + " left" })]);
				row.addEventListener("click", function () { choose(row, b.batch_no); });
				rows.push(row);
			});
			lots = el("div.field", {}, [el("label", { text: "Dye lot — shades differ between lots" }),
				el("div.tm-lots", {}, rows)]);
		}

		var box = sheet({
			title: item.item_name,
			body: [
				head(item, K.money(item.rate) + " / m"),
				el("div.field", {}, [
					el("label", { text: "Metres" }),
					el("div.tm-metres", {}, [metres, el("span.unit", { text: "m" })]),
					presets,
					item.available !== undefined ? el("p.hint", { text: K.qty(item.available, "m")
						+ " on the shelf here." }) : null
				].filter(Boolean)),
				lots,
				editing ? null : el("div.field", {}, [el("label", { text: "Note for the counter" }), note])
			].filter(Boolean),
			foot: [total, el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }), go]
		});
		retotal();
		metres.focus();

		go.addEventListener("click", function () {
			var q = qty();
			if (!(q > 0)) return;
			if (item.available !== undefined && q > Number(item.available)) {
				K.toast("Only " + K.qty(item.available, "m") + " on the shelf here.", "bad");
			}
			if (editing) { box.close(); options.onSet(q); return; }
			go.disabled = true;
			add([{ item_code: item.item_code, qty: q, batch_no: lot, note: note.value, source: options.source || "Stock" }])
				.then(function () { box.close(); }).catch(function () { go.disabled = false; });
		});
	}

	function pieceSheet(item) {
		var count = 1;
		var shown = el("button.val", { type: "button", text: "1" });
		var note = el("input", { type: "text", maxlength: "140", placeholder: "Gift wrap · alteration…" });
		var go = el("button.btn.btn-primary.btn-lg", { type: "button", text: "Add 1 to basket" });
		function paint() { shown.textContent = count; go.textContent = "Add " + count + " to basket"; }

		var box = sheet({
			title: item.item_name,
			body: [
				head(item, K.money(item.rate)),
				el("div.field", {}, [el("label", { text: "How many" }), el("div.tm-step", {}, [
					el("button", { type: "button", onclick: function () { if (count > 1) { count -= 1; paint(); } } },
						[K.glyph("minus")]),
					shown,
					el("button", { type: "button", onclick: function () {
						if (count + 1 > item.available) { K.toast("Only " + K.qty(item.available) + " on the shelf.", "bad"); return; }
						count += 1; paint(); } }, [K.glyph("plus")])
				]), el("p.hint", { text: K.qty(item.available, item.stock_uom) + " on the shelf here." })]),
				el("div.field", {}, [el("label", { text: "Note for the counter" }), note])
			],
			foot: [el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }), go]
		});
		go.addEventListener("click", function () {
			go.disabled = true;
			add([{ item_code: item.item_code, qty: count, note: note.value, source: "Stock" }])
				.then(function () { box.close(); }).catch(function () { go.disabled = false; });
		});
	}

	function add(lines) {
		return A3.call("a3_tex.api.floor.add", { name: NAME, lines: lines }).then(function (data) {
			var before = (doc.items || []).map(function (l) { return l.name; });
			var fresh = data.items.filter(function (l) { return before.indexOf(l.name) < 0; })[0];
			freshLine = fresh ? fresh.name : null;
			set(data);
			TM.feedback(true);
			var n = lines.reduce(function (sum, l) { return sum + (Number(l.qty) || 0); }, 0);
			var said = fresh && fresh.by_metre ? K.qty(n, "m") + " of " + fresh.item_name
				: n + (n === 1 ? " piece" : " pieces");
			K.toast("Added " + said + ".", "ok");
		}).catch(function (error) { TM.fail(error); throw error; });
	}

	/* ---------------------------------------------------- the customer and status */
	function editSheet() {
		var name = el("input", { type: "text", value: doc.customer_name, autocapitalize: "words" });
		var phone = el("input.tm-phone", { type: "tel", inputmode: "numeric", value: doc.mobile_no, maxlength: "14" });
		var notes = el("textarea", { rows: 3, text: doc.notes || "" });
		notes.value = doc.notes || "";
		var box = K.modal({
			title: "Customer #" + doc.token,
			body: [
				el("div.field", {}, [el("label", { text: "Name" }), name]),
				el("div.field", {}, [el("label", { text: "Mobile number" }), phone]),
				el("div.field", {}, [el("label", { text: "Note for the counter" }), notes])
			],
			foot: [el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", { text: "Save", onclick: function (event) {
					event.currentTarget.disabled = true;
					A3.call("a3_tex.api.floor.update", { name: NAME, payload: {
						customer_name: name.value, mobile_no: phone.value, notes: notes.value } })
						.then(function (data) { box.close(); set(data); K.toast("Saved.", "ok"); })
						.catch(function (error) { event.target.disabled = false; TM.fail(error); });
				} })]
		});
	}

	function sendToCounter() {
		A3.call("a3_tex.api.floor.send_to_counter", { name: NAME }).then(function (r) {
			set(r.session);
			handoffSheet(r.handoff);
		}).catch(TM.fail);
	}

	function showHandoff() {
		A3.call("a3_tex.api.floor.handoff", { name: NAME }).then(handoffSheet).catch(TM.fail);
	}

	function handoffSheet(h) {
		var qr = el("div.qr");
		qr.innerHTML = h.qr_svg || "";            /* drawn by the server from the session's own name */
		var box = K.modal({
			title: "For the counter",
			body: [el("div.tm-handoff", {}, [
				el("p.say", { text: "Tell the customer: at the counter, say" }),
				el("div.big", { text: "#" + h.token }),
				el("div.who", { text: h.customer_name }),
				el("div.tm-codes", {}, [
					qr,
					h.barcode ? el("div.bar", {}, [el("img", { src: h.barcode, alt: "Barcode " + h.name }),
						el("div.cap", { text: h.name })]) : null
				].filter(Boolean)),
				el("p.hint", { text: "The cashier can also scan either code — the basket is already in their Floor list." })
			])],
			foot: [
				el("button.btn.btn-outline", { text: "Keep adding", onclick: function () { box.close(); } }),
				el("a.btn.btn-primary", { href: "/texmobile/home" }, [K.glyph("user"), "Next customer"])
			]
		});
	}

	function cancelSheet() {
		var reason = null;
		var note = el("textarea", { rows: 2, placeholder: "What exactly? “Wanted it in bottle green”…" });
		var chips = el("div.tm-chips", {}, (boot.cancel_reasons || []).map(function (word) {
			var chip = el("button.tm-chip", { type: "button", text: word });
			chip.addEventListener("click", function () {
				reason = word;
				K.$$(".tm-chip", chips).forEach(function (c) { c.classList.toggle("is-on", c === chip); });
			});
			return chip;
		}));
		var box = K.modal({
			title: "Didn't buy — why?",
			body: [el("p.hint", { text: "The reason is how the shop learns what to stock. The basket is kept, "
					+ "so if they come back it can be reopened." }),
				el("div.field", {}, [chips]), el("div.field", {}, [el("label", { text: "Note" }), note])],
			foot: [el("button.btn.btn-outline", { text: "Keep serving", onclick: function () { box.close(); } }),
				el("button.btn.btn-danger", { text: "Close — didn't buy", onclick: function (event) {
					if (!reason) { K.toast("Pick a reason first.", "bad"); return; }
					event.currentTarget.disabled = true;
					A3.call("a3_tex.api.floor.cancel", { name: NAME, reason: reason, note: note.value })
						.then(function (data) { box.close(); set(data); K.toast("Closed. Thanks for noting why.", "ok"); })
						.catch(function (error) { event.target.disabled = false; TM.fail(error); });
				} })]
		});
	}

	function reopen() {
		A3.call("a3_tex.api.floor.reopen", { name: NAME }).then(function (data) {
			set(data);
			K.toast("#" + data.token + " is back on the floor.", "ok");
		}).catch(TM.fail);
	}

	function remove() {
		TM.confirm({
			title: "Delete #" + doc.token + "?",
			text: "This removes " + doc.customer_name + "'s basket completely, as if it was never started. "
				+ "If they simply left, use “Didn't buy” instead — that keeps the reason.",
			ok: "Delete", cancel: "Keep it", danger: true
		}).then(function (yes) {
			if (!yes) return;
			A3.call("a3_tex.api.floor.delete", { name: NAME }).then(function () {
				TM.flash("Deleted #" + doc.token + ".");
				window.location.href = "/texmobile/home";
			}).catch(TM.fail);
		});
	}

	function menu() {
		var rows = [];
		function row(icon, label, fn, cls) {
			rows.push(el("button.btn.btn-outline.btn-block" + (cls || ""), { type: "button",
				onclick: function () { box.close(); fn(); } }, [K.glyph(icon), label]));
		}
		if (doc.can_edit) row("pencil", "Change name, number or note", editSheet);
		if (doc.items.length) row("qr", "Show token and QR for the counter", showHandoff);
		if (doc.items.length) row("whatsapp", "Send the list on WhatsApp", function () { TM.whatsapp(doc, boot.company); });
		if (doc.status === "Sent to Counter" && doc.can_reopen) row("undo", "Not going to the counter yet", reopen);
		if (doc.can_cancel) row("close", "Customer didn't buy", cancelSheet);
		if (doc.status === "Cancelled" && doc.can_reopen) row("undo", "They came back — reopen", reopen);
		if (doc.can_delete) row("trash", "Delete — started by mistake", remove, ".is-danger");
		row("refresh", "Refresh", reload);

		var box = K.modal({ title: "#" + doc.token + " · " + doc.customer_name, body: [el("div.tm-menu", {}, rows)] });
	}

	/* ---------------------------------------------------------------- wire */
	document.addEventListener("DOMContentLoaded", function () {
		start();
		TM.every(reload, 12000);

		K.$$("#modes button").forEach(function (b) {
			b.addEventListener("click", function () { setMode(b.dataset.mode); });
		});
		K.$$("#tabbar button").forEach(function (b) {
			b.addEventListener("click", function () { setPane(b.dataset.pane); });
		});

		$("#manual").addEventListener("submit", function (event) {
			event.preventDefault();
			var input = $("#manual-code");
			var code = input.value.trim();
			if (!code || !doc || !doc.can_edit) return;
			onCode(code).then(function (ok) { TM.feedback(ok); if (ok) input.value = ""; input.focus(); });
		});

		$("#stock-q").addEventListener("input", function () { loadStock(); });
		$("#stock-in").addEventListener("change", function () { loadStock(); });

		TM.onWedge(function (code) {
			if (doc && doc.can_edit && !document.querySelector(".modal-back")) {
				onCode(code).then(TM.feedback);
			}
		});
	});
})();
