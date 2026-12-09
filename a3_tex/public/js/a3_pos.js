/* A3-Tex.AI — /tex/sales.
 *
 * The counter. Search returns *styles*, never their sizes; picking one opens the
 * size x colour grid, and a cell is the SKU. Cloth is measured to two decimals,
 * garments are counted whole. The money can arrive in more than one form.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$, glyph = K.glyph;
	var boot = null;
	var cart = { items: [], customer: null, customer_name: null, customer_mobile: null,
	             discount_percent: 0, discount_amount: 0, held_bill: null, invoice: null,
	             sales_session: null, floor: null };

	/* ---------------------------------------------------------------- boot */
	function start() {
		A3.call("a3_tex.api.pos.bootstrap").then(function (data) {
			boot = data;
			$("#till-chip").textContent = (data.counter_code || "—") + " · " + data.branch;
			$("#held-count").textContent = data.held_count || 0;
			paintFloorCount(data.floor_count || 0);
			search("");
			drawCart();
		}).catch(K.fail);
	}

	/* The Recall badge, re-counted. Boot sets it once; holding, discarding and
	 * emptying a recalled cart all move it, and a badge that still counts a bill
	 * nobody can recall is worse than no badge. */
	function holdCount() {
		A3.call("a3_tex.api.pos.held_bills").then(function (rows) {
			$("#held-count").textContent = (rows || []).length;
		}).catch(function () { /* the badge is a convenience, not the record */ });
	}

	/* -------------------------------------------------------------- search */
	var search = K.debounce(function (query) {
		A3.call("a3_tex.api.catalogue.search", {
			query: query, kind: $("#kind").value, limit: 48
		}).then(drawTiles).catch(K.fail);
	}, 180);

	function drawTiles(rows) {
		if (!rows.length) {
			K.fill($("#tiles"), [el("div.empty", {}, [
				el("h3", { text: "Nothing found" }),
				el("p", { text: "Try the style number, or a colour." })
			])]);
			return;
		}

		var withPhotos = boot.show_images;

		K.fill($("#tiles"), rows.map(function (row) {
			var out = !row.available;
			// The photo sits on top, the way a shopping list shows the thing
			// before it names it. Only when the shop has asked for photos and
			// this item actually has one — a grid of grey boxes reads worse than
			// a grid of names.
			var photo = withPhotos && row.image
				? el("img.t-photo", { src: row.image, alt: "", loading: "lazy" })
				: null;

			/* With photos on, every tile can take one — the shop is looking at
			 * the gap while it works, which is when somebody will actually fill
			 * it. Its own button, so tapping it never rings the item up. */
			var camera = withPhotos && boot.can_edit_items
				? el("button.t-cam", {
					type: "button",
					title: row.image ? "Replace the photo" : "Add a photo",
					"aria-label": (row.image ? "Replace" : "Add") + " a photo for "
						+ row.item_name,
					onclick: function (event) {
						event.stopPropagation();
						photoDialog(row);
					}
				}, [glyph("camera") || document.createTextNode("\ud83d\udcf7")])
				: null;

			return el("button.tile" + (out ? " is-out" : "")
					+ (photo ? " has-photo" : ""), {
				type: "button",
				onclick: function () { pick(row); }
			}, [
				camera,
				photo,
				el("div.t-name", { text: row.item_name }),
				el("div.t-meta", {}, [
					row.item_group
						? el("span.t-cat", { text: row.item_group })
						: null,
					[row.tex_style_code, row.brand].filter(Boolean).join(" \u00b7 ")
				].filter(Boolean)),
				el("div.t-foot", {}, [
					el("span.t-rate", { text: K.money(row.rate) }),
					el("span.chip" + (out ? ".chip-bad" : ""), {
						text: row.has_variants
							? K.qty(row.available) + " in stock"
							: K.qty(row.available, row.stock_uom)
					})
				])
			].filter(Boolean));
		}));
	}

	/* A style opens its grid; a plain item goes straight on the bill. */
	function pick(row) {
		if (row.has_variants) { openGrid(row.item_code); return; }
		A3.call("a3_tex.api.pos.item_detail", { item_code: row.item_code })
			.then(addItem).catch(K.fail);
	}

	/* ----------------------------------------------------------- the photo */
	function photoDialog(row) {
		var file = el("input", { type: "file", accept: "image/jpeg,image/png,image/webp" });
		var preview = el("div.photo-preview", {}, [
			row.image
				? el("img", { src: row.image, alt: "" })
				: el("p.hint", { text: "No photo on this one yet." })
		]);
		var picked = null;

		file.addEventListener("change", function () {
			var chosen = file.files && file.files[0];
			if (!chosen) return;
			var reader = new FileReader();
			reader.onload = function () {
				picked = { name: chosen.name, content: String(reader.result) };
				K.fill(preview, [el("img", { src: picked.content, alt: "" })]);
			};
			reader.readAsDataURL(chosen);
		});

		function send(payload, said) {
			A3.call("a3_tex.api.catalogue.set_item_image", payload).then(function (result) {
				row.image = result.image;
				box.close();
				K.toast(said, "ok");
				search($("#search").value);
			}).catch(K.fail);
		}

		var box = K.modal({
			title: [el("span.chip.chip-accent", { text: "Photo" }), " ", row.item_name],
			body: [
				el("p.hint", { text: "A photo of the garment as it hangs. Under 2 MB, "
					+ "JPG, PNG or WEBP." }),
				preview,
				el("div.field", {}, [el("label", { text: "Choose a photo" }), file])
			],
			foot: [
				row.image
					? el("button.btn.btn-quiet", {
						text: "Take it off",
						onclick: function () {
							send({ item_code: row.item_code }, "Photo removed.");
						}
					})
					: null,
				el("button.btn.btn-outline", { text: "Cancel",
					onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Save the photo",
					onclick: function (event) {
						if (!picked) { K.toast("Choose a photo first.", "bad"); return; }
						event.currentTarget.disabled = true;
						send({ item_code: row.item_code, filename: picked.name,
							content: picked.content }, "Photo saved.");
					}
				})
			].filter(Boolean)
		});
	}

	/* ------------------------------------------------------------ the grid */
	function openGrid(template) {
		A3.call("a3_tex.api.catalogue.variant_grid", { template: template })
			.then(function (grid) {
				var sizes = grid.sizes.length ? grid.sizes : [""];
				var colours = grid.colours.length ? grid.colours : [""];

				/* Only the rows and columns this style actually has. */
				var used = Object.keys(grid.cells);
				sizes = sizes.filter(function (s) {
					return used.some(function (k) { return k.split("|")[0] === s; });
				});
				colours = colours.filter(function (c) {
					return used.some(function (k) { return k.split("|")[1] === c; });
				});

				var head = el("tr", {}, [el("th.axis", { text: "Colour" })].concat(
					sizes.map(function (s) { return el("th", { text: s || "—" }); })));

				var body = colours.map(function (colour) {
					return el("tr", {}, [el("td.axis", { text: colour || "—" })].concat(
						sizes.map(function (size) {
							var cell = grid.cells[size + "|" + colour];
							if (!cell) {
								return el("td", {}, [el("button.cell", {
									type: "button", disabled: true
								}, [el("div.c-new", { text: "—" })])]);
							}
							var out = !cell.available;
							return el("td", {}, [el("button.cell" + (out ? " is-out" : ""), {
								type: "button",
								title: cell.item_code,
								onclick: function () {
									box.close();
									A3.call("a3_tex.api.pos.item_detail",
										{ item_code: cell.item_code })
										.then(addItem).catch(K.fail);
								}
							}, [
								el("div.c-qty", { text: K.qty(cell.available) }),
								el("div.c-new", { text: K.money(cell.rate, { bare: true }) })
							])]);
						})));
				});

				var box = K.modal({
					title: grid.template.item_name,
					wide: true,
					body: [
						el("p.hint", { text: "Pick the size and colour. The number in each "
							+ "box is what is on the shelf." }),
						el("div.grid-wrap", {}, [
							el("table.run", {}, [el("thead", {}, [head]), el("tbody", {}, body)])
						])
					]
				});
			}).catch(K.fail);
	}

	/* The size and the shade a line is, as chips rather than as "S · Black" run
	 * together. A cashier checking a bag against a bill is matching two things,
	 * and two things should look like two things. */
	function swatchOf(colour) {
		var found = ((boot.masters || {}).colours || []).filter(function (row) {
			return row.value === colour;
		})[0];
		return (found && found.swatch) || null;
	}

	/* Black type on a pale shade, white on a dark one. Relative luminance, so
	 * "Cream" and "Bottle Green" both read. */
	function inkOn(hex) {
		var n = parseInt(String(hex).slice(1), 16);
		var channel = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map(function (v) {
			v /= 255;
			return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
		});
		var luminance = 0.2126 * channel[0] + 0.7152 * channel[1] + 0.0722 * channel[2];
		return luminance > 0.45 ? "#1c1c1c" : "#ffffff";
	}

	function marks(line) {
		var out = [];
		if (line.size) out.push(el("span.chip.chip-size", { text: line.size }));
		if (line.colour) {
			var hex = swatchOf(line.colour);
			var chip = el("span.chip.chip-shade", { text: line.colour });
			if (hex) {
				chip.style.background = hex;
				chip.style.color = inkOn(hex);
			}
			out.push(chip);
		}
		return out;
	}

	/* -------------------------------------------------------------- the cart */
	function addItem(item) {
		if (!item) { K.toast("Nothing found for that.", "bad"); return; }
		if (item.kind === "style") { openGrid(item.template); return; }

		var byMetre = item.tex_sold_by === "Metre";
		var existing = cart.items.find(function (line) {
			return line.item_code === item.item_code && !byMetre;
		});

		if (existing) {
			existing.qty += 1;
		} else {
			cart.items.push({
				item_code: item.item_code,
				item_name: item.item_name,
				qty: byMetre ? 1 : 1,
				rate: Number(item.rate || 0),
				uom: item.stock_uom,
				size: item.tex_size,
				colour: item.tex_colour,
				by_metre: byMetre,
				no_return: !!item.tex_no_return,
				slab_hint: item.slab_hint,
				available: item.available
			});
		}

		drawCart();
		if (byMetre) focusLast();
		$("#search").value = "";
		$("#search").focus();
	}

	function focusLast() {
		var inputs = K.$$(".line-qty");
		if (inputs.length) { var last = inputs[inputs.length - 1]; last.focus(); last.select(); }
	}

	function picked() {
		return cart.items.filter(function (line) { return line.picked; });
	}

	/* Take lines off the bill. Nothing has been billed yet — the cart is still in
	 * the browser — so this is only ever undoing a scan, and an extra dialog in
	 * front of it would cost more than the mistake does. Clearing the *whole*
	 * bill does ask, because that is somebody's whole customer. */
	/* A bill that empties out takes its parked copies with it.
	 *
	 * Two of them, parked for different reasons. Opening the payment drawer saves
	 * a *draft invoice* so the number is held; a draft left behind refuses the
	 * day-close, and the cashier meets it hours later with no idea what it was.
	 * Recalling a *held bill* deliberately leaves the hold standing — if this
	 * browser dies mid-recall the cart is still parked — but once the cashier has
	 * emptied the cart on purpose, the hold is a customer who has gone home, and
	 * it should not be waiting in Recall for somebody to put back on a screen.
	 *
	 * Neither has posted anything, so neither undoes anything in the books. */
	function dropParkedIfEmpty() {
		if (cart.items.length) return;

		if (cart.invoice) {
			var draft = cart.invoice;
			cart.invoice = null;
			A3.call("a3_tex.api.pos.discard_draft", { invoice: draft }).catch(function () {
				cart.invoice = draft;   /* leave it be; the close will name it */
			});
		}

		if (cart.sales_session) releaseFloor();

		if (cart.held_bill) {
			var hold = cart.held_bill;
			cart.held_bill = null;
			A3.call("a3_tex.api.pos.discard_hold", { held_bill: hold })
				.then(function () { holdCount(); })
				.catch(function () { cart.held_bill = hold; });
		}
	}

	function removeLines(lines) {
		if (!lines.length) return;
		cart.items = cart.items.filter(function (line) {
			return lines.indexOf(line) < 0;
		});
		// Money off a bill that no longer exists would reappear on the next one.
		if (!cart.items.length) { cart.discount_percent = 0; cart.discount_amount = 0; }
		dropParkedIfEmpty();
		drawCart();
		K.toast(lines.length === 1
			? lines[0].item_name + " taken off the bill"
			: lines.length + " lines taken off the bill", "ok");
	}

	function clearBill() {
		var box = K.modal({
			title: "Clear the whole bill?",
			body: [el("p", { text: cart.items.length
				+ " line(s) will come off. Nothing has been billed, so nothing is undone "
				+ "in the books — but the customer's basket starts again." })],
			foot: [
				el("button.btn.btn-outline", { text: "Keep it",
					onclick: function () { box.close(); } }),
				el("button.btn.btn-danger", {
					text: "Clear the bill",
					onclick: function () {
						box.close();
						cart.items = [];
						cart.discount_percent = 0;
						cart.discount_amount = 0;
						dropParkedIfEmpty();
						drawCart();
						$("#search").focus();
					}
				})
			]
		});
	}

	function drawCart() {
		var host = $("#lines");

		if (!cart.items.length) {
			K.fill(host, [el("div.empty", {}, [el("p", { text: "Nothing on the bill yet." })])]);
			refreshTotals();
			return;
		}

		var chosen = picked();
		var bar = chosen.length ? el("div.cart-picked", {}, [
			el("span", { text: chosen.length + " selected" }),
			el("div", {}, [
				el("button.btn.btn-quiet.btn-sm", {
					text: "Clear selection",
					onclick: function () {
						cart.items.forEach(function (line) { line.picked = false; });
						drawCart();
					}
				}),
				el("button.btn.btn-danger.btn-sm", {
					text: "Remove " + chosen.length,
					onclick: function () { removeLines(chosen); }
				})
			])
		]) : null;

		K.fill(host, [bar].filter(Boolean).concat(cart.items.map(function (line) {
			var meta = marks(line);

			/* The line's own money, so a quantity typed with the cursor still in
			 * the box shows its answer immediately. Redrawing the cart on every
			 * keystroke would take the focus away mid-number; only removing a
			 * line, which changes what is on the bill, redraws it. */
			var amt = el("div.line-amt", { text: K.money(line.qty * line.rate) });

			/* "Only 3 on the shelf" has to keep up with the box being typed in,
			 * or it says nothing at the moment it matters. */
			var short = el("div.line-hint", {});

			function retotal() {
				amt.textContent = K.money(line.qty * line.rate);
				var over = line.available !== undefined && line.qty > line.available;
				short.hidden = !over;
				if (over) {
					short.textContent = "Only " + K.qty(line.available, line.uom)
						+ " on the shelf.";
				}
				drawFoot();
				scheduleTotals();
			}

			var qty = el("input.line-qty", {
				type: "number", value: line.qty,
				step: line.by_metre ? "0.01" : "1",
				min: line.by_metre ? "0.01" : "1",
				"aria-label": "Quantity of " + line.item_name,
				oninput: function (event) {
					line.qty = Number(event.target.value || 0);
					retotal();
				},
				onchange: function (event) {
					/* Zero is how a counter says "take it off". Only on leaving
					 * the box, or a half-typed "0.5" would delete the line. */
					if (Number(event.target.value || 0) <= 0) { removeLines([line]); }
				}
			});

			var rate = el("input.line-rate", {
				type: "number", value: line.rate, step: "0.01", min: "0",
				"aria-label": "Rate for " + line.item_name,
				oninput: function (event) {
					line.rate = Number(event.target.value || 0);
					retotal();
				}
			});

			short.hidden = !(line.available !== undefined && line.qty > line.available);
			if (!short.hidden) {
				short.textContent = "Only " + K.qty(line.available, line.uom)
					+ " on the shelf.";
			}

			var tick = el("input.line-pick", {
				type: "checkbox", checked: !!line.picked,
				"aria-label": "Select " + line.item_name,
				onchange: function (event) {
					line.picked = event.target.checked;
					drawCart();
				}
			});

			return el("div.line" + (line.picked ? " is-picked" : ""), {}, [
				el("div.line-top", {}, [
					tick,
					el("div", {}, [
						el("div.line-name", { text: line.item_name }),
						meta.length ? el("div.line-marks", {}, meta) : null
					].filter(Boolean)),
					amt,
					el("button.line-x", {
						type: "button", text: "×",
						title: "Take " + line.item_name + " off the bill",
						"aria-label": "Take " + line.item_name + " off the bill",
						onclick: function () { removeLines([line]); }
					})
				]),
				el("div.line-ctl", {}, [
					qty,
					el("span.line-meta", { text: line.by_metre ? (line.uom || "m") + " ×" : "×" }),
					rate
				]),
				line.slab_hint ? el("div.line-hint", { text: line.slab_hint }) : null,
				line.note ? el("div.line-hint", { text: "Note from the floor: " + line.note }) : null,
				short
			].filter(Boolean));
		})));

		drawFoot();
		scheduleTotals();
	}

	/* ------------------------------------------------------------- totals */
	/* The counter cannot add this bill up on its own.
	 *
	 * Apparel changes GST slab at a thousand rupees a piece, so the rate is a
	 * property of each line and not of the shop; and a bill discount is
	 * inclusive of that tax, so the split between taxable and tax moves whenever
	 * a quantity does. A second tax engine in the browser would drift from the
	 * one that posts. So the figures are asked for, and until they land the last
	 * set stays on screen rather than flashing to zero. */
	var ZERO = { pieces: 0, before_gst: 0, discount: 0, gst: 0, after_gst: 0 };
	var sums = ZERO;
	var sumsError = null;
	var sumsSeq = 0;

	var scheduleTotals = K.debounce(function () { refreshTotals(); }, 280);

	function refreshTotals() {
		if (!cart.items.length) {
			sums = ZERO; sumsError = null; sumsSeq++; drawFoot();
			return;
		}

		var seq = ++sumsSeq;
		A3.call("a3_tex.api.pos.totals", { payload: payload() }).then(function (data) {
			if (seq !== sumsSeq) return;      /* a later edit has already answered */
			sums = data; sumsError = null; drawFoot();
		}).catch(function (error) {
			if (seq !== sumsSeq) return;
			/* Said under the totals, not thrown as a toast: this fires on every
			 * edit, and a stack of toasts buries the one thing to fix. */
			sumsError = error.message; drawFoot();
		});
	}

	function sumRow(label, value, cls) {
		return el("div.cart-sub" + (cls ? "." + cls : ""), {}, [
			el("span", { text: label }), el("span", { text: value })
		]);
	}

	function drawFoot() {
		var live = !!cart.items.length;

		var clear = el("button.btn.btn-danger.btn-ico", {
			type: "button", title: "Clear the bill", "aria-label": "Clear the bill",
			disabled: !live, onclick: clearBill
		}, [glyph("trash") || document.createTextNode("Clear")]);

		K.fill($("#foot"), [
			sumRow(K.qty(sums.pieces) + " piece(s) before GST", K.money(sums.before_gst)),
			sumRow("Discount",
				sums.discount ? "\u2212" + K.money(sums.discount) : K.money(0),
				sums.discount ? "is-off" : null),
			sumRow("GST Amount", K.money(sums.gst)),
			el("div.cart-total", {}, [
				el("span.lbl", { text: "After GST" }),
				el("span.val", { text: K.money(sums.after_gst) })
			]),
			sumsError ? el("div.line-hint", { text: sumsError }) : null,
			el("div.cart-actions", {}, [
				clear,
				el("button.btn.btn-outline", {
					type: "button", text: "Discount", disabled: !live, onclick: discountDialog
				}),
				el("button.btn.btn-primary", {
					type: "button", text: "Take payment", disabled: !live, onclick: payDialog
				})
			])
		].filter(Boolean));
	}

	/* ------------------------------------------------------------ customer */
	function customerDialog() {
		var search = el("input", { type: "search", placeholder: "Mobile number or name",
			autofocus: true });
		var results = el("div.stack");

		var run = K.debounce(function () {
			var query = search.value.trim();
			if (query.length < 2) { K.fill(results, []); return; }
			A3.call("a3_tex.api.customer.search", { query: query }).then(function (rows) {
				K.fill(results, rows.length ? rows.map(function (row) {
					return el("button.btn.btn-outline.btn-block", {
						text: row.customer_name + (row.mobile_no ? " · " + row.mobile_no : ""),
						onclick: function () {
							cart.customer = row.name;
							cart.customer_name = row.customer_name;
							cart.customer_mobile = row.mobile_no || null;
							drawCustomer();
							box.close();
						}
					});
				}) : [el("p.hint", { text: "Nobody by that name or number yet." })]);
			}).catch(K.fail);
		}, 200);
		search.addEventListener("input", run);

		var name = el("input", { type: "text", placeholder: "Name" });
		var mobile = el("input", { type: "tel", placeholder: "Mobile" });

		var box = K.modal({
			title: "Who is buying?",
			body: [
				el("div.field", {}, [el("label", { text: "Find" }), search]),
				results,
				el("div.field", {}, [el("label", { text: "Or add somebody new" })]),
				el("div.field-row", {}, [
					el("div.field", {}, [name]),
					el("div.field", {}, [mobile])
				])
			],
			foot: [
				el("button.btn.btn-quiet", {
					text: "Walk-in",
					onclick: function () {
						cart.customer = null; cart.customer_name = null;
						cart.customer_mobile = null;
						drawCustomer(); box.close();
					}
				}),
				el("button.btn.btn-primary", {
					text: "Save",
					onclick: function () {
						A3.call("a3_tex.api.customer.save", {
							payload: { customer_name: name.value, mobile_no: mobile.value }
						}).then(function (person) {
							cart.customer = person.name;
							cart.customer_name = person.customer_name;
							cart.customer_mobile = person.mobile_no || null;
							drawCustomer();
							box.close();
						}).catch(K.fail);
					}
				})
			]
		});
	}

	/* Two initials off a name, the way the topbar does it. A face on the bill
	 * tells a cashier at a glance that this one is going to somebody named,
	 * which is the difference between a walk-in and a customer with an account. */
	function initials(name) {
		var parts = String(name || "").split(/\s+/).filter(Boolean);
		return parts.slice(0, 2).map(function (part) {
			return part.charAt(0).toUpperCase();
		}).join("") || "?";
	}

	function drawCustomer() {
		var host = $("#customer");
		host.classList.toggle("is-named", !!cart.customer);

		if (!cart.customer) {
			K.fill(host, [el("button.btn.btn-accent.btn-block", {
				type: "button",
				text: "Walk-in Customer - Tap to Add / Find",
				onclick: customerDialog
			}), floorTag()].filter(Boolean));
			return;
		}

		K.fill(host, [el("div.party", {}, [
			el("span.party-face", { text: initials(cart.customer_name) }),
			el("div.party-id", {}, [
				el("div.nm", { text: cart.customer_name }),
				el("div.mo", { text: cart.customer_mobile || "No number on file" })
			]),
			el("button.party-edit", {
				type: "button",
				title: "Change who is buying",
				"aria-label": "Change who is buying",
				onclick: customerDialog
			}, [glyph("pencil") || document.createTextNode("Change")])
		]), floorTag()].filter(Boolean));
	}

	/* Whose floor customer this bill is — the salesperson it will be credited to. */
	function floorTag() {
		if (!cart.sales_session || !cart.floor) return null;
		return el("div.party-floor", {}, [
			el("span.chip", { text: "Floor #" + cart.floor.token }),
			el("span", { text: "served by " + (cart.floor.salesperson_name || "the floor") }),
			cart.floor.notes ? el("span", { text: "\u00b7 " + cart.floor.notes.replace(/\n/g, " \u00b7 ") }) : null
		].filter(Boolean));
	}

	/* ------------------------------------------------------------ discount */
	function discountDialog() {
		/* What the bill would be with nothing off — the figure a percentage is a
		 * percentage *of*, and the one an amount has to be measured against to
		 * know whether this cashier may give it. Both come off the GST-inclusive
		 * total, because that is the number the customer is told. */
		var full = Number(sums.after_gst || 0) + Number(sums.discount || 0);

		var percent = el("input", { type: "number", min: "0", max: "100", step: "0.5",
			value: cart.discount_percent || "", autofocus: true });
		var amount = el("input", { type: "number", min: "0", step: "0.01",
			value: cart.discount_amount || "" });
		var note = el("p.hint", {});

		function off() {
			var pc = Number(percent.value || 0);
			return pc ? full * pc / 100 : Number(amount.value || 0);
		}

		function share() { return full ? off() / full * 100 : 0; }

		function retell() {
			var given = off();
			if (!given) {
				note.textContent = boot.can_discount_beyond
					? "You can go past " + boot.max_discount + "%."
					: "Above " + boot.max_discount + "% a manager has to approve it.";
				note.className = "hint";
				return;
			}
			if (!boot.can_discount_beyond && share() - boot.max_discount > 0.005) {
				note.textContent = K.money(given) + " is " + share().toFixed(1)
					+ "% of this bill, and you can give " + boot.max_discount
					+ "% on your own. Ask your manager, or keep it at "
					+ K.money(full * boot.max_discount / 100) + ".";
				note.className = "line-hint";
				return;
			}
			note.textContent = K.money(full) + " becomes " + K.money(full - given)
				+ " \u2014 " + K.money(given) + " off, GST included.";
			note.className = "hint";
		}

		/* One or the other. A bill cannot come off twice, and a cashier who types
		 * in the second box means to replace what is in the first. */
		percent.addEventListener("input", function () {
			if (percent.value) amount.value = "";
			retell();
		});
		amount.addEventListener("input", function () {
			if (amount.value) percent.value = "";
			retell();
		});
		retell();

		var box = K.modal({
			title: "Discount",
			body: [
				el("p.hint", { text: "Give it either way — the bill falls by the same "
					+ "amount the customer is told, GST and all." }),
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
						cart.discount_percent = 0;
						cart.discount_amount = 0;
						refreshTotals();
						box.close();
					}
				}),
				el("button.btn.btn-outline", { text: "Cancel",
					onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Apply",
					onclick: function () {
						if (!boot.can_discount_beyond && share() - boot.max_discount > 0.005) {
							retell();
							return;                /* the note already says why */
						}
						cart.discount_percent = Number(percent.value || 0);
						cart.discount_amount = Number(amount.value || 0);
						refreshTotals();
						box.close();
					}
				})
			]
		});
	}

	/* ------------------------------------------------------------- payment */
	function payDialog() {
		/* The true total needs GST, and only the server knows the slab — so the
		 * bill is drafted first and the drawer shows what is really owed. */
		A3.call("a3_tex.api.pos.save_draft", { payload: payload() })
			.then(function (draft) {
				cart.invoice = draft.invoice;
				return A3.call("a3_tex.api.pos.load_invoice", { invoice: draft.invoice })
					.then(function () { return draft; });
			})
			.then(function (draft) {
				tenderDialog(Number(draft.rounded_total || draft.grand_total || 0));
			})
			.catch(K.fail);
	}

	/* Which glyph stands for a mode. ERPNext lets a shop name its modes anything
	 * ("GPay", "Paytm Wallet", "HDFC Card"), so match on what the name contains
	 * and fall back to a neutral mark rather than guessing wrong. */
	function modeIcon(mode, isCash) {
		var name = (mode || "").toLowerCase();
		if (isCash || name.indexOf("cash") >= 0) return "cash";
		if (name.indexOf("upi") >= 0 || name.indexOf("gpay") >= 0
			|| name.indexOf("phonepe") >= 0 || name.indexOf("qr") >= 0) return "upi";
		if (name.indexOf("wallet") >= 0 || name.indexOf("paytm") >= 0) return "wallet";
		if (name.indexOf("emi") >= 0 || name.indexOf("instal") >= 0) return "emi";
		if (name.indexOf("card") >= 0 || name.indexOf("credit") >= 0
			|| name.indexOf("debit") >= 0) return "card";
		return "other";
	}

	/* Taking the money.
	 *
	 * A bill is very often settled in more than one way — ₹1,000 from the purse
	 * and the rest by UPI is an ordinary afternoon. So a mode is not a choice
	 * between alternatives: tapping one *adds* it, pre-filled with whatever is
	 * still owed, and tapping a second splits the bill between them. One tap is
	 * still the whole bill in cash, which is the common case.
	 *
	 * Cash is what the customer handed over, so it may exceed the bill and the
	 * difference comes back as change. Card and UPI cannot — there is no change
	 * from a card — and the server refuses that, so the drawer says so first.
	 */
	function tenderDialog(total) {
		var taken = [];                       /* {mode, isCash, amount, row, input} */
		var strip = el("div.due-strip", {}, []);
		var sheet = el("div.tender-list", {}, []);
		var modes = boot.payment_modes || [];

		function paid() {
			return taken.reduce(function (sum, t) { return sum + Number(t.input.value || 0); }, 0);
		}

		function nonCash() {
			return taken.reduce(function (sum, t) {
				return t.isCash ? sum : sum + Number(t.input.value || 0);
			}, 0);
		}

		function outstanding() { return total - paid(); }

		function retotal() {
			var left = outstanding();
			var over = nonCash() - total;
			var state, label, amount;

			if (over > 0.005) {
				/* Not merely unpaid — actually impossible. Say which way to fix it. */
				state = "is-bad";
				label = "Card and UPI come to more than the bill";
				amount = K.money(over) + " too much";
			} else if (left > 0.005) {
				state = "is-short"; label = "Still to pay"; amount = K.money(left);
			} else if (left < -0.005) {
				state = "is-change"; label = "Change to give"; amount = K.money(-left);
			} else {
				state = "is-settled"; label = "Paid in full"; amount = K.money(total);
			}

			strip.className = "due-strip " + state;
			K.fill(strip, [
				el("span.due-lbl", { text: label }),
				el("span.due-val", { text: amount })
			]);

			tiles.forEach(function (tile) {
				tile.classList.toggle("is-on", taken.some(function (t) { return t.mode === tile.dataset.mode; }));
			});
			done.disabled = over > 0.005 || left > 0.005 || !taken.length;
		}

		function drop(entry) {
			taken = taken.filter(function (t) { return t !== entry; });
			entry.row.remove();
			retotal();
		}

		function addMode(mode) {
			var already = taken.filter(function (t) { return t.mode === mode.mode; })[0];
			if (already) { already.input.focus(); already.input.select(); return; }

			/* Pre-fill with what is still owed: one tap settles the bill. */
			var owed = Math.max(outstanding(), 0);
			var input = el("input.tender-amt", {
				type: "number", step: "0.01", min: "0",
				value: owed > 0.005 ? owed.toFixed(2) : "",
				"aria-label": mode.mode + " amount"
			});
			input.addEventListener("input", retotal);

			var entry = { mode: mode.mode, isCash: !!mode.is_cash, input: input };
			var mark = glyph(modeIcon(mode.mode, mode.is_cash));
			entry.row = el("div.tender-row", {}, [
				el("span.tender-mode", {}, [
					mark, el("span", { text: mode.mode })
				].filter(Boolean)),
				el("span.rupee", { text: "\u20b9" }),
				input,
				el("button.tender-x", {
					type: "button", text: "\u00d7",
					title: "Take " + mode.mode + " off this payment",
					"aria-label": "Take " + mode.mode + " off this payment",
					onclick: function () { drop(entry); }
				})
			]);

			taken.push(entry);
			sheet.appendChild(entry.row);
			retotal();
			input.focus();
			input.select();
		}

		var tiles = modes.map(function (mode) {
			var mark = glyph(modeIcon(mode.mode, mode.is_cash));
			var tile = el("button.pay-tile", {
				type: "button", "data-mode": mode.mode,
				onclick: function () { addMode(mode); }
			}, [mark, el("span", { text: mode.mode })].filter(Boolean));
			tile.dataset.mode = mode.mode;
			return tile;
		});

		var done = el("button.btn.btn-primary.btn-lg", { text: "Done", onclick: submit });

		var box = K.modal({
			title: "Take payment",
			body: [
				el("div.cart-total.bill-line", {}, [
					el("span.lbl", { text: "Bill" }),
					el("span.val", { text: K.money(total) })
				]),
				el("p.hint", { text: "Tap how the customer is paying. Tap a second one to "
					+ "split the bill \u2014 \u20b91,000 cash and the rest by UPI. Cash is what "
					+ "they handed over; the change works itself out." }),
				el("div.pay-tiles", {}, tiles),
				sheet,
				strip
			],
			foot: [
				el("button.btn.btn-outline", { text: "Back", onclick: function () { box.close(); } }),
				done
			]
		});

		/* Open on the counter's default — usually Cash, usually the whole bill. */
		var first = modes.filter(function (m) { return m.default; })[0];
		if (first) addMode(first); else retotal();

		function submit(event) {
			var button = event.currentTarget;
			button.disabled = true;

			var tenders = taken.map(function (t) {
				return { mode: t.mode, amount: Number(t.input.value || 0) };
			}).filter(function (t) { return t.amount > 0; });

			A3.call("a3_tex.api.pos.checkout", {
				payload: Object.assign(payload(), { tenders: tenders })
			}).then(function (result) {
				box.close();
				K.toast("Bill " + result.invoice + (result.change
					? " \u00b7 change " + K.money(result.change) : ""), "ok");
				window.open(result.print_url, "_blank");
				reset();
			}).catch(function (error) {
				button.disabled = false;
				K.fail(error);
			});
		}
	}

	function payload() {
		return {
			customer: cart.customer,
			items: cart.items.map(function (line) {
				var row = { item_code: line.item_code, qty: line.qty, rate: line.rate,
					uom: line.uom };
				if (line.batch_no) row.batch_no = line.batch_no;
				return row;
			}),
			discount_percent: cart.discount_percent,
			discount_amount: cart.discount_amount,
			mobile_no: cart.customer_mobile,
			held_bill: cart.held_bill,
			invoice: cart.invoice,
			sales_session: cart.sales_session,
			floor: cart.floor
		};
	}

	function reset() {
		cart = { items: [], customer: null, customer_name: null, customer_mobile: null,
		         discount_percent: 0, discount_amount: 0, held_bill: null, invoice: null,
		         sales_session: null, floor: null };
		drawCustomer();
		drawCart();
		start();
		$("#search").focus();
	}

	/* ------------------------------------------------------- from the floor */
	/* A salesperson on a tablet built the basket; the customer is at the till.
	 * Picking them here puts every line on this bill exactly as a cashier would
	 * have rung it up, and the rest — totals, GST, payment — is the counter's
	 * ordinary path. The bill credits the salesperson who served them. */
	function paintFloorCount(n) {
		var chip = $("#floor-count");
		chip.textContent = n;
		chip.classList.toggle("chip-accent", n > 0);
	}

	function floorCount() {
		A3.call("a3_tex.api.pos.floor_sessions").then(function (rows) {
			paintFloorCount((rows || []).filter(function (r) { return !r.at_my_till; }).length);
		}).catch(function () { /* the badge is a convenience, not the record */ });
	}

	var FLOOR_STATUS = {
		"Sent to Counter": ["Walking to the till", "st-sent", "is-sent"],
		"Open": ["Still on the floor", "st-open", ""],
		"At Counter": ["At a till", "st-counter", "is-counter"]
	};

	function floorDialog() {
		A3.call("a3_tex.api.pos.floor_sessions").then(function (rows) {
			var find = el("input", { type: "search", placeholder: "Token, name or mobile",
				autocomplete: "off" });
			var list = el("div.floor-list");

			function draw() {
				var q = find.value.trim().toLowerCase().replace(/^#/, "");
				var shown = rows.filter(function (r) {
					return !q || String(r.token) === q || (r.customer_name || "").toLowerCase().indexOf(q) >= 0
						|| String(r.mobile_no || "").indexOf(q) >= 0;
				});
				if (!shown.length) {
					K.fill(list, [el("div.empty", {}, [el("p", { text: rows.length
						? "Nobody matches that." : "Nobody has been sent from the floor yet." })])]);
					return;
				}
				K.fill(list, shown.map(function (row) {
					var st = FLOOR_STATUS[row.status] || [row.status, "", ""];
					var where = row.status === "At Counter"
						? (row.at_my_till ? "On this till" : (row.picked_by_name || "A cashier") + " · "
							+ (row.counter_code || "another till"))
						: K.since(row.sent_at || row.opened_at) + " ago";
					return el("div.floor-row." + (st[2] || "is-open"), {}, [
						el("span.tok", { text: "#" + row.token }),
						el("div", {}, [
							el("div.nm", { text: row.customer_name }),
							el("div.sub", { text: (row.mobile_no || "") + " · with "
								+ (row.salesperson_name || "—") }),
							el("div.floor-st", {}, [el("span.chip." + st[1], { text: st[0] }),
								el("span.sub", { text: where })])
						]),
						el("div.amt", {}, [K.money(row.estimated_total),
							el("small", { text: row.item_count + " line(s)" })]),
						el("button.btn.btn-primary.btn-sm", {
							type: "button",
							text: row.at_my_till ? "Back on bill" : "Bill this",
							disabled: !row.item_count,
							onclick: function () { box.close(); takeFloor(row.name); }
						})
					]);
				}));
			}

			find.addEventListener("input", draw);
			var box = K.modal({
				title: [el("span.chip.chip-accent", { text: "Floor" }), " Customers sent from the floor"],
				wide: true,
				body: [
					el("p.hint", { text: "Baskets the salespeople built on their tablets. Pick one and its "
						+ "lines, quantities and prices land on this bill — or scan the QR the customer shows." }),
					el("div.floor-tools", {}, [find]),
					list
				]
			});
			draw();
			paintFloorCount(rows.filter(function (r) { return !r.at_my_till; }).length);
			find.focus();
		}).catch(K.fail);
	}

	function takeFloor(name) {
		if (cart.items.length && cart.sales_session !== name) {
			K.toast("Finish or hold the bill on screen first, then pick the floor customer.", "bad");
			return;
		}
		A3.call("a3_tex.api.pos.take_floor_session", { sales_session: name }).then(function (data) {
			cart.items = (data.items || []).map(function (line) {
				return Object.assign({}, line, { picked: false, by_metre: !!line.by_metre });
			});
			cart.customer = data.customer || null;
			cart.customer_name = data.customer_name || null;
			cart.customer_mobile = data.mobile_no || null;
			cart.sales_session = data.sales_session;
			cart.floor = { token: data.token, salesperson_name: data.salesperson_name, notes: data.notes };
			cart.discount_percent = 0;
			cart.discount_amount = 0;
			drawCustomer();
			drawCart();
			floorCount();
			K.toast("Floor #" + data.token + " · " + data.customer_name + " — "
				+ cart.items.length + " line(s) on the bill.", "ok");
		}).catch(K.fail);
	}

	function releaseFloor() {
		var name = cart.sales_session;
		cart.sales_session = null;
		cart.floor = null;
		drawCustomer();
		A3.call("a3_tex.api.pos.release_floor_session", { sales_session: name })
			.then(floorCount).catch(function () { /* it will show as at a till; re-pick to clear */ });
	}

	/* ------------------------------------------------------------- holding */
	function holdCart() {
		if (!cart.items.length) { K.toast("There is nothing to hold.", "bad"); return; }
		A3.call("a3_tex.api.pos.hold", { payload: payload() }).then(function (held) {
			K.toast("Held " + held.lines + " line(s).", "ok");
			reset();
			holdCount();
		}).catch(K.fail);
	}

	function recallDialog() {
		A3.call("a3_tex.api.pos.held_bills").then(function (rows) {
			var box = K.modal({
				title: "Held bills",
				body: rows.length ? rows.map(function (row) {
					return el("div.line", {}, [
						el("div.line-top", {}, [
							el("div", {}, [
								el("div.line-name", { text: row.customer_name || "Walk-in" }),
								el("div.line-meta", {
									text: row.item_count + " line(s) · " + K.since(row.held_at)
										+ (row.note ? " · " + row.note : "")
								})
							]),
							el("div.line-amt", { text: K.money(row.estimated_total) })
						]),
						el("div.line-ctl", {}, [
							el("button.btn.btn-primary.btn-sm", {
								text: "Bring it back",
								onclick: function () {
									A3.call("a3_tex.api.pos.recall", { held_bill: row.name })
										.then(function (data) {
											cart.items = (data.items || []).map(function (line) {
												return Object.assign({ by_metre: false }, line,
													{ picked: false });
											});
											cart.customer = data.customer || null;
											cart.customer_name = data.customer_name || null;
											cart.customer_mobile = data.mobile_no || null;
											cart.discount_percent = data.discount_percent || 0;
											cart.discount_amount = data.discount_amount || 0;
											cart.held_bill = data.held_bill;
											cart.sales_session = data.sales_session || null;
											cart.floor = data.floor || null;
											drawCustomer();
											drawCart();
											box.close();
										}).catch(K.fail);
								}
							}),
							el("button.btn.btn-quiet.btn-sm.x", {
								text: "Discard",
								onclick: function () {
									A3.call("a3_tex.api.pos.discard_hold", { held_bill: row.name })
										.then(function () { holdCount(); box.close(); recallDialog(); })
										.catch(K.fail);
								}
							})
						])
					]);
				}) : [el("div.empty", {}, [el("p", { text: "Nothing is being held." })])]
			});
		}).catch(K.fail);
	}

	/* ---------------------------------------------------------------- wire */
	document.addEventListener("DOMContentLoaded", function () {
		start();
		drawCustomer();

		$("#search").addEventListener("input", function (event) {
			search(event.target.value);
		});
		$("#kind").addEventListener("change", function () { search($("#search").value); });
		$("#hold").addEventListener("click", holdCart);
		$("#recall").addEventListener("click", recallDialog);

		/* `drawCustomer` owns everything inside `#customer` and has already run,
		 * so the button the template ships is gone by now; reaching for it here
		 * threw, and took the scanner below it down with it. It needs no wiring
		 * — the one it is replaced by carries its own handler. */

		/* A scanner is a keyboard that types fast and ends with Enter. */
		K.onScan(function (code) {
			if (/^TEX-SS-/i.test(code)) { takeFloor(code.toUpperCase()); return; }
			A3.call("a3_tex.api.pos.scan", { code: code }).then(addItem).catch(K.fail);
		});

		$("#floor").addEventListener("click", floorDialog);
		setInterval(function () {
			if (document.visibilityState === "visible") floorCount();
		}, 25000);
	});
})();
