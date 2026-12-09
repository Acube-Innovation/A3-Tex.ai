/* A3-Tex.AI — /tex/returns.
 *
 * Find the bill, tick what is coming back, say why, and decide how the money
 * goes. An exchange adds a second half: what the customer is taking instead.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var state = { bill: null, picked: {}, swap: [], found: false };

	/* "Lately" is for when there is nothing else to do. The moment a search turns
	 * something up — and all the way through taking a bill back — it gets out of
	 * the way, so the counter is looking at one thing. It comes back when the
	 * work is done, re-read rather than redrawn, so the return just posted is
	 * sitting at the top of it. */
	function syncLately() {
		if (state.bill || state.found) { K.fill($("#recent"), []); return; }
		loadRecent();
	}

	/* --------------------------------------------------------------- find */
	var find = K.debounce(function (query) {
		if (query.trim().length < 3) {
			K.fill($("#results"), []);
			state.found = false;
			syncLately();
			return;
		}
		A3.call("a3_tex.api.returns.find_original", { query: query })
			.then(drawResults).catch(K.fail);
	}, 200);

	function drawResults(rows) {
		state.found = rows.length > 0;
		if (!rows.length) {
			K.fill($("#results"), [el("p.hint", { text: "No bill matches that." })]);
			syncLately();
			return;
		}
		K.fill($("#results"), [el("div.tbl-wrap", {}, [
			el("table.tbl", {}, [
				el("thead", {}, [el("tr", {}, [
					el("th", { text: "Bill" }), el("th", { text: "Customer" }),
					el("th", { text: "Date" }), el("th.num", { text: "Total" }), el("th", {})
				])]),
				el("tbody", {}, rows.map(function (row) {
					return el("tr.is-clickable", {
						onclick: function () { open(row.name); }
					}, [
						el("td", {}, [el("span.mono", { text: row.name })]),
						el("td", { text: row.customer_name }),
						el("td", { text: K.date(row.posting_date) }),
						el("td.num", { text: K.money(row.grand_total) }),
						el("td", {}, [el("span.chip.chip-info", { text: "Open" })])
					]);
				}))
			])
		])]);
		syncLately();
	}

	/* --------------------------------------------------------------- bill */
	function open(invoice) {
		return A3.call("a3_tex.api.returns.original", { invoice: invoice })
			.then(function (bill) {
				state.bill = bill;
				state.picked = {};
				state.swap = [];
				drawBill();
				syncLately();
			}).catch(function (error) {
				/* A bill that will not open must not leave a blank screen behind
				 * — say why, then put the counter back on something usable. */
				K.fail(error);
				reset();
			});
	}

	function drawBill() {
		var bill = state.bill;
		var window_ = bill.window;

		var rows = bill.lines.map(function (line) {
			var input = el("input", {
				type: "number", min: "0", step: line.kind === "Fabric" ? "0.01" : "1",
				max: String(line.returnable), value: "0",
				disabled: line.returnable <= 0 || line.no_return,
				onchange: function (event) {
					var qty = Number(event.target.value || 0);
					if (qty > 0) { state.picked[line.row] = { row: line.row, qty: qty, line: line }; }
					else { delete state.picked[line.row]; }
					drawFooter();
				}
			});

			var damaged = el("input", {
				type: "checkbox",
				onchange: function (event) {
					if (state.picked[line.row]) {
						state.picked[line.row].to_damaged = event.target.checked ? 1 : 0;
					}
				}
			});

			return el("tr", {}, [
				el("td", {}, [
					el("div", { text: line.item_name }),
					el("div.muted", { text: [line.size, line.colour].filter(Boolean).join(" · ") })
				]),
				el("td.num", { text: K.qty(line.original_qty, line.uom) }),
				el("td.num", { text: line.already_returned ? K.qty(line.already_returned) : "—" }),
				el("td.num", {}, [
					line.no_return
						? el("span.chip.chip-bad", { text: "cannot come back" })
						: el("span.chip" + (line.returnable > 0 ? "" : ".chip-bad"),
							{ text: K.qty(line.returnable) })
				]),
				el("td", {}, [input]),
				el("td", {}, [damaged])
			]);
		});

		K.fill($("#bill"), [el("section.panel", {}, [
			el("div.panel-head", {}, [
				el("div", {}, [
					el("h2", { text: bill.invoice + " · " + bill.customer_name }),
					el("div.sub", { text: K.date(bill.posting_date) + " · "
						+ window_.days_ago + " days ago · " + K.money(bill.grand_total) })
				]),
				el("div.bill-head-end", {}, [
					window_.within_return
						? el("span.chip.chip-ok", { text: "within the window" })
						: el("span.chip" + (window_.can_override ? ".chip-warn" : ".chip-bad"), {
							text: window_.can_override
								? "past the window — you can override"
								: "past the window"
						}),
					/* Backing out must be as easy as starting. Without this the only
					 * way off a bill is to refund something. */
					el("button.btn.btn-quiet.btn-sm", { text: "Close", onclick: reset })
				])
			]),
			el("div.panel-body.flush", {}, [
				el("div.tbl-wrap", {}, [
					el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Item" }), el("th.num", { text: "Bought" }),
							el("th.num", { text: "Back already" }), el("th.num", { text: "Can come back" }),
							el("th", { text: "Taking back" }), el("th", { text: "Damaged" })
						])]),
						el("tbody", {}, rows)
					])
				])
			]),
			el("div.panel-body", { id: "bill-foot" })
		])]);

		drawFooter();
	}

	function drawFooter() {
		var bill = state.bill;
		var picked = Object.values(state.picked);
		var value = picked.reduce(function (sum, row) {
			return sum + row.qty * row.line.rate;
		}, 0);

		var reason = el("select", { id: "reason" }, [el("option", { value: "", text: "Why?" })]
			.concat((bill.reasons || []).map(function (row) {
				return el("option", { value: row.name, text: row.reason });
			})));

		var remarks = el("input", { type: "text", id: "remarks",
			placeholder: "What happened (if it needs saying)" });

		var mode = el("select", { id: "mode" }, (bill.refund_modes || []).map(function (m) {
			return el("option", { value: m, text: m });
		}));

		K.fill($("#bill-foot"), [
			el("div.field-row-3", {}, [
				el("div.field", {}, [el("label", { text: "Reason" }), reason]),
				el("div.field", {}, [el("label", { text: "Note" }), remarks]),
				el("div.field", {}, [el("label", { text: "Money goes back as" }), mode])
			]),
			el("div.cart-total", {}, [
				el("span.lbl", { text: picked.length + " line(s) coming back, about" }),
				el("span.val", { text: K.money(value) })
			]),
			el("div.pay-modes", {}, [
				el("button.btn.btn-outline", {
					text: "Swap for something else",
					disabled: !picked.length,
					onclick: swapDialog
				}),
				el("button.btn.btn-primary", {
					text: "Take it back",
					disabled: !picked.length,
					onclick: submit
				})
			])
		]);
	}

	function basePayload() {
		return {
			invoice: state.bill.invoice,
			reason: $("#reason").value,
			remarks: $("#remarks").value,
			override: state.bill.window.within_return ? 0 : 1,
			lines: Object.values(state.picked).map(function (row) {
				return { row: row.row, qty: row.qty, to_damaged: row.to_damaged || 0 };
			})
		};
	}

	function submit(event) {
		var button = event.currentTarget;
		if (!$("#reason").value) { K.toast("Pick a reason first.", "bad"); return; }
		button.disabled = true;

		A3.call("a3_tex.api.returns.create_return", {
			payload: Object.assign(basePayload(), { refund_mode: $("#mode").value })
		}).then(function (result) {
			K.toast("Refunded " + K.money(result.refund) + " · " + result.invoice, "ok");
			window.open(result.print_url, "_blank");
			reset();
		}).catch(function (error) {
			button.disabled = false;
			K.fail(error);
		});
	}

	/* ------------------------------------------------------------- swap */
	function swapDialog() {
		if (!$("#reason").value) { K.toast("Pick a reason first.", "bad"); return; }

		var chosen = [];
		var list = el("div");
		var search = el("input", { type: "search", placeholder: "What are they taking instead?",
			autofocus: true });

		function redraw() {
			K.fill(list, chosen.length ? chosen.map(function (line, index) {
				return el("div.line", {}, [
					el("div.line-top", {}, [
						el("div.line-name", { text: line.item_name }),
						el("div.line-amt", { text: K.money(line.qty * line.rate) })
					]),
					el("div.line-ctl", {}, [
						el("input", {
							type: "number", value: line.qty, min: "0.01", step: "0.01",
							onchange: function (e) { line.qty = Number(e.target.value || 0); redraw(); }
						}),
						el("button.btn.btn-quiet.btn-sm.x", {
							text: "Remove",
							onclick: function () { chosen.splice(index, 1); redraw(); }
						})
					])
				]);
			}) : [el("p.hint", { text: "Nothing picked yet." })]);
		}

		var run = K.debounce(function () {
			A3.call("a3_tex.api.catalogue.search", { query: search.value, limit: 8 })
				.then(function (rows) {
					K.fill(results, rows.map(function (row) {
						return el("button.btn.btn-outline.btn-block", {
							text: row.item_name + " · " + K.money(row.rate),
							onclick: function () {
								if (row.has_variants) {
									K.toast("Pick a size from the Sales screen for this style.", "bad");
									return;
								}
								chosen.push({ item_code: row.item_code, item_name: row.item_name,
									qty: 1, rate: row.rate });
								redraw();
							}
						});
					}));
				}).catch(K.fail);
		}, 200);
		var results = el("div");
		search.addEventListener("input", run);

		var box = K.modal({
			title: "Swap for something else",
			wide: true,
			body: [
				el("div.field", {}, [el("label", { text: "Find" }), search]),
				results,
				el("div.field", {}, [el("label", { text: "Taking instead" })]),
				list
			],
			foot: [
				el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Do the swap",
					onclick: function (event) {
						if (!chosen.length) { K.toast("Pick what they are taking.", "bad"); return; }
						event.currentTarget.disabled = true;

						A3.call("a3_tex.api.returns.exchange", {
							payload: Object.assign(basePayload(), {
								new_items: chosen.map(function (line) {
									return { item_code: line.item_code, qty: line.qty,
										rate: line.rate };
								})
							})
						}).then(function (result) {
							box.close();
							K.toast(result.top_up
								? "Swapped · " + K.money(result.top_up) + " to pay"
								: (result.refund
									? "Swapped · " + K.money(result.refund) + " refunded"
									: "Straight swap, nothing owed"), "ok");
							window.open(result.print_url, "_blank");
							reset();
						}).catch(function (error) {
							event.currentTarget.disabled = false;
							K.fail(error);
						});
					}
				})
			]
		});
		redraw();
	}

	/* ------------------------------------------------------------ recent */
	function loadRecent() {
		A3.call("a3_tex.api.returns.recent_returns").then(function (rows) {
			if (!rows.length) { K.fill($("#recent"), []); return; }
			K.fill($("#recent"), [el("section.panel", {}, [
				el("div.panel-head", {}, [el("h2", { text: "Lately" })]),
				el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
					el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Refund" }), el("th", { text: "When" }),
							el("th", { text: "Against" }),
							el("th", { text: "Customer" }), el("th", { text: "Reason" }),
							el("th", { text: "As" }), el("th.num", { text: "Amount" })
						])]),
						el("tbody", {}, rows.map(function (row) {
							return el("tr.is-clickable", {
								onclick: function () { viewRefund(row.name); }
							}, [
								el("td", {}, [el("strong.mono", { text: row.name })]),
								el("td", { text: K.date(row.posting_date) }),
								el("td", {}, [el("span.mono.muted", { text: row.return_against })]),
								el("td", { text: row.customer_name }),
								el("td", { text: row.tex_return_reason || "—" }),
								el("td", { text: row.tex_refund_mode || "—" }),
								el("td.num", { text: K.money(Math.abs(row.grand_total)) })
							]);
						}))
					])
				])])
			])]);
		}).catch(K.fail);
	}

	/* What was taken back, looked at rather than travelled to. The counter is
	 * usually checking one fact — which lines came back, what the customer got,
	 * which slip to hand over again — and none of that is worth losing the
	 * screen for. Close puts them back on Lately exactly as it was. */
	function viewRefund(invoice) {
		A3.call("a3_tex.api.bills.bill", { invoice: invoice }).then(function (doc) {
			var swap = doc.exchanged_for;
			var box = K.modal({
				title: doc.name + " · " + (swap ? "Exchange" : "Refund"),
				wide: true,
				body: [
					el("div.bill-meta", {}, [
						el("span", { text: K.date(doc.date) + " " + (doc.time || "").slice(0, 5) }),
						el("span", { text: doc.customer_name }),
						doc.counter ? el("span", { text: "Counter " + doc.counter }) : null,
						doc.cashier ? el("span", { text: doc.cashier }) : null
					].filter(Boolean)),
					el("div.bill-facts", {}, [
						fact("Against", doc.return_against),
						fact("Reason", doc.reason),
						fact("Money back as", doc.refund_mode),
						swap ? fact("Swapped for", swap) : null
					].filter(Boolean)),
					el("div.tbl-wrap", {}, [el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Came back" }), el("th.num", { text: "Qty" }),
							el("th.num", { text: "Rate" }), el("th.num", { text: "Amount" })
						])]),
						el("tbody", {}, (doc.items || []).map(function (line) {
							var bits = [line.size, line.colour].filter(Boolean).join(" · ");
							return el("tr", {}, [
								el("td", {}, [
									el("div", { text: line.item_name }),
									bits ? el("div.line-meta", { text: bits }) : null
								].filter(Boolean)),
								el("td.num", { text: K.qty(Math.abs(line.qty), line.uom) }),
								el("td.num", { text: K.money(line.rate) }),
								el("td.num", { text: K.money(Math.abs(line.amount)) })
							]);
						}))
					])]),
					el("div.bill-sums", {}, [
						el("div.bill-sum.is-total", {}, [
							el("span", { text: swap ? "Value returned" : "Refunded" }),
							el("span.num", { text: K.money(Math.abs(doc.totals.grand)) })
						])
					])
				],
				foot: [
					/* The one thing a counter comes back to a refund for. */
					el("a.btn.btn-outline", { href: doc.print_url, target: "_blank",
						text: "Print again" }),
					swap ? el("a.btn.btn-outline", {
						href: "/api/method/frappe.utils.print_format.download_pdf?doctype="
							+ "Sales%20Invoice&name=" + encodeURIComponent(swap)
							+ "&format=Tex%20Exchange%20Slip%20(Thermal)&no_letterhead=1",
						target: "_blank", text: "Print the swap" }) : null,
					el("button.btn.btn-primary", { text: "Close",
						onclick: function () { box.close(); } })
				].filter(Boolean)
			});
		}).catch(K.fail);
	}

	function fact(label, value) {
		if (!value) return null;
		return el("div.fact", {}, [
			el("span.fact-lbl", { text: label }),
			el("span.fact-val", { text: value })
		]);
	}

	function reset() {
		state = { bill: null, picked: {}, swap: [], found: false };
		K.fill($("#bill"), []);
		K.fill($("#results"), []);
		$("#find").value = "";
		$("#find").focus();
		syncLately();
	}

	document.addEventListener("DOMContentLoaded", function () {
		$("#find").addEventListener("input", function (e) { find(e.target.value); });
		K.onScan(function (code) { $("#find").value = code; find(code); });

		/* Arriving from a bill: "Take something back" on the Bills screen links
		 * here with ?bill=, and the counter has already chosen which bill. Making
		 * them type its number again to find the thing they just had open is the
		 * kind of small tax that gets a screen called slow. Open it outright.
		 *
		 * The number still goes in the search box, so it is visible, and Close
		 * clears it like any other search. */
		var asked = new URLSearchParams(window.location.search).get("bill");
		if (asked) {
			$("#find").value = asked;
			open(asked);
			return;
		}
		syncLately();
	});
})();
