/* A3-Tex.AI — /tex/counter.
 *
 * Three things on one screen: the till this person has open (with its live
 * drawer), the shop's other tills, and the day book. The counted figures are
 * the only numbers this file ever sends; everything else is recomputed on the
 * server from the invoices.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var state = { boot: null, session: null };

	/* ------------------------------------------------------------ load */
	function load() {
		return A3.call("a3_tex.api.counter.bootstrap")
			.then(function (boot) {
				state.boot = boot;
				state.session = boot.session;
				return boot.session
					? A3.call("a3_tex.api.counter.session_totals").then(function (totals) {
						state.totals = totals;
					})
					: null;
			})
			.then(loadFloor)
			.then(render)
			.then(loadDayBook)
			.catch(K.fail);
	}

	/* What should be in every drawer on the floor. Supervisors only — the
	 * endpoint refuses anyone else, so this does not even ask for them. */
	function loadFloor() {
		if (!state.boot.can_force_close) return null;
		return A3.call("a3_tex.api.counter.floor")
			.then(function (floor) { state.floor = floor; })
			.catch(function () { state.floor = null; });
	}

	function render() {
		renderDrawer();
		renderCounters();

		if (!state.session && document.body.dataset.openNow === "1") {
			document.body.dataset.openNow = "0";
			openDialog();
		}
	}

	/* -------------------------------------------------------- the drawer */
	function renderDrawer() {
		var host = $("#drawer");

		if (!state.session) {
			K.fill(host, [el("section.panel", {}, [
				el("div.panel-body", {}, [
					el("div.empty", {}, [
						el("h3", { text: "No till open" }),
						el("p", { text: state.boot.can_open
							? "Pick a counter below and put in the cash you are starting with."
							: "Ask a cashier or your manager to open one." })
					])
				])
			])]);
			return;
		}

		var totals = state.totals || {};
		var modes = totals.modes || [];

		var tiles = el("section.ctiles", {}, [
			tile("Cash in the drawer", K.money(totals.expected_cash), "should be"),
			tile("Sold this shift", K.money(totals.net_total), totals.bill_count + " bills"),
			tile("Came back", K.money(totals.return_total), totals.return_count + " returns"),
			tile("Open since", K.time(state.session.opened_at), K.since(state.session.opened_at))
		]);

		var rows = modes.map(function (mode) {
			return el("tr", {}, [
				el("td", {}, [
					el("strong", { text: mode.mode_of_payment }),
					mode.is_cash ? el("span.chip.chip-ok", { text: "cash" }) : null
				].filter(Boolean)),
				el("td.num", { text: K.money(mode.opening_amount) }),
				el("td.num", { text: K.money(mode.sales_amount) }),
				el("td.num", { text: mode.refund_amount ? K.money(mode.refund_amount) : "—" }),
				el("td.num", { text: mode.change_given ? "−" + K.money(mode.change_given) : "—" }),
				el("td.num", {}, [el("strong", { text: K.money(mode.expected_amount) })])
			]);
		});

		var panel = el("section.panel", {}, [
			el("div.panel-head", {}, [
				el("div", {}, [
					el("h2", { text: state.session.code + " · " + state.session.cashier }),
					el("div.sub", { text: "Everything here is worked out from the bills, not typed." })
				]),
				el("div", {}, [
					el("button.btn.btn-primary", { text: "Count and close", onclick: closeDialog })
				])
			]),
			el("div.panel-body.flush", {}, [
				el("div.tbl-wrap", {}, [
					el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Mode" }),
							el("th.num", { text: "Float" }),
							el("th.num", { text: "Taken" }),
							el("th.num", { text: "Refunded" }),
							el("th.num", { text: "Change out" }),
							el("th.num", { text: "Should be" })
						])]),
						el("tbody", {}, rows)
					])
				])
			])
		]);

		K.fill(host, [tiles, panel]);
	}

	function tile(label, value, foot) {
		return el("div.ctile", {}, [
			el("div.label", { text: label }),
			el("div.value", { text: value }),
			foot ? el("div.foot", { text: foot }) : null
		].filter(Boolean));
	}

	/* ------------------------------------------------------- the tills */
	function renderCounters() {
		var floor = state.floor;
		var money = {};
		(floor ? floor.tills : []).forEach(function (t) { money[t.counter] = t; });

		var rows = (state.boot.counters || []).map(function (counter) {
			var actions = [];
			if (counter.is_open && counter.is_mine) {
				actions.push(el("button.btn.btn-primary.btn-sm",
					{ text: "Count and close", onclick: closeDialog }));
			} else if (counter.is_open && state.boot.can_force_close) {
				actions.push(el("button.btn.btn-outline.btn-sm", {
					text: "Close for them",
					onclick: function () { forceDialog(counter); }
				}));
			} else if (!counter.is_open && state.boot.can_open && !state.session) {
				actions.push(el("button.btn.btn-primary.btn-sm", {
					text: "Open this till",
					onclick: function () { openDialog(counter.counter); }
				}));
			}

			var till = money[counter.counter];

			return el("tr", {}, [
				el("td", {}, [el("strong", { text: counter.code })]),
				el("td", {}, [
					el("span.chip" + (counter.is_open ? ".chip-ok" : ""),
						{ text: counter.is_open ? "Open" : "Closed" })
				]),
				el("td", { text: counter.cashier_name || counter.cashier || "—" }),
				el("td", { text: counter.since ? K.time(counter.since) + " · " + K.since(counter.since) : "—" }),
				floor ? el("td.num", {}, [drawer(till)]) : null,
				floor ? el("td.num", { text: till && till.bills !== null
					? String(till.bills) : "—" }) : null,
				el("td", {}, actions)
			].filter(Boolean));
		});

		if (floor) {
			rows.push(el("tr.is-total", {}, [
				el("td", { colspan: 4 }, [el("strong", { text: floor.shop.open
					+ " till(s) open" })]),
				el("td.num", {}, [el("strong", { text: K.money(floor.shop.expected_cash) })]),
				el("td.num", {}, [el("strong", { text: String(floor.shop.bills) })]),
				el("td", {})
			]));
		}

		K.fill($("#counters"), [el("section.panel", {}, [
			el("div.panel-head", {}, [
				el("div", {}, [
					el("h2", { text: "Tills in this shop" }),
					floor ? el("div.sub", { text: "Cash figures are live — what the "
						+ "day-close will expect if the drawer were counted now." }) : null
				].filter(Boolean)),
				floor ? el("button.btn.btn-quiet.btn-sm", {
					type: "button", text: "Refresh",
					onclick: function () { loadFloor().then(renderCounters); }
				}) : null
			].filter(Boolean)),
			el("div.panel-body.flush", {}, [
				el("div.tbl-wrap", {}, [
					el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Counter" }), el("th", { text: "State" }),
							el("th", { text: "Cashier" }), el("th", { text: "Since" }),
							floor ? el("th.num", { text: "Cash should be" }) : null,
							floor ? el("th.num", { text: "Bills" }) : null,
							el("th", { text: "" })
						].filter(Boolean))]),
						el("tbody", {}, rows)
					])
				])
			])
		])]);
	}

	/* One till's cash, with the modes behind it on hover and a mark when the
	 * drawer is past the ceiling its counter was given. */
	function drawer(till) {
		if (!till || !till.is_open) return document.createTextNode("—");

		var detail = (till.modes || []).map(function (m) {
			return m.mode + " " + K.money(m.expected);
		}).join("  ·  ");

		var amount = el("span", { text: K.money(till.expected_cash),
			title: detail || "Nothing taken yet" });
		if (!till.over_ceiling) return amount;

		return el("span", {}, [
			amount,
			el("span.chip.chip-bad", { title: "Above this till's ceiling of "
				+ K.money(till.ceiling) + " — worth banking some of it.",
				text: "over" })
		]);
	}

	/* ----------------------------------------------------- opening a till */
	function openDialog(preselect) {
		var counters = (state.boot.counters || []).filter(function (c) {
			return !c.is_open && c.may_use;
		});
		if (!counters.length) {
			K.toast("Every till in this shop is already open.", "bad");
			return;
		}

		var pick = el("select", { id: "open-counter" }, counters.map(function (c) {
			return el("option", { value: c.counter, text: c.code,
				selected: preselect === c.counter });
		}));

		var floats = (state.boot.payment_modes || []).map(function (mode) {
			return el("div.field", {}, [
				el("label", { text: mode.mode }),
				el("input", { type: "number", step: "0.01", min: "0", value: "0",
					"data-mode": mode.mode, class: "open-float" })
			]);
		});

		var box = K.modal({
			title: "Open a till",
			body: [
				el("div.field", {}, [el("label", { text: "Counter" }), pick]),
				el("p.hint", { text: "Put in what is physically in the drawer now. "
					+ "The end-of-day count is measured against it." }),
				el("div.field-row", {}, floats)
			],
			foot: [
				el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", { text: "Open the till", onclick: submitOpen })
			]
		});

		function submitOpen(event) {
			var button = event.currentTarget;
			button.disabled = true;

			var opening = {};
			K.$$(".open-float", box.box).forEach(function (input) {
				opening[input.dataset.mode] = Number(input.value || 0);
			});

			A3.call("a3_tex.api.counter.open_session", {
				pos_profile: $("#open-counter", box.box).value,
				opening: opening
			}).then(function (result) {
				box.close();
				K.toast(result.code + " is open.", "ok");
				load();
			}).catch(function (error) {
				button.disabled = false;
				K.fail(error);
			});
		}
	}

	/* ----------------------------------------------------- closing a till */
	function closeDialog() {
		A3.call("a3_tex.api.counter.preview_close").then(function (preview) {
			if (preview.unfinished_bills.length) {
				K.toast("Bill " + preview.unfinished_bills[0]
					+ " is still a draft. Finish it before closing.", "bad");
				return;
			}
			countDialog(preview, null);
		}).catch(K.fail);
	}

	function forceDialog(counter) {
		A3.call("a3_tex.api.counter.preview_close", { opening_entry: counter.session })
			.then(function (preview) { countDialog(preview, counter); })
			.catch(K.fail);
	}

	function countDialog(preview, forCounter) {
		var totals = preview.totals;
		var expected = Number(totals.expected_cash || 0);
		var notes = [];

		/* The counted figure is the notes, added up — there is nowhere to type a
		 * total. A drawer is closed by counting it, and a figure typed straight
		 * in is a claim rather than a count. */
		function countedTotal() {
			return notes.reduce(function (sum, field) {
				return sum + Number(field.dataset.denomination) * Number(field.value || 0);
			}, 0);
		}

		function noteCount() {
			return notes.reduce(function (n, field) {
				return n + (Number(field.value || 0) > 0 ? 1 : 0);
			}, 0);
		}

		var countValue = el("div.value", {});
		var countFoot = el("div.foot", {});
		var gapLabel = el("div.label", {});
		var gapValue = el("div.value", {});
		var gapFoot = el("div.foot", {});
		var gapTile = el("div.ctile", {}, [gapLabel, gapValue, gapFoot]);

		var verdict = el("section.ctiles.drawer-count", { id: "verdict" }, [
			el("div.ctile.is-accent", {}, [
				el("div.label", { text: "Book says" }),
				el("div.value", { text: K.money(expected) }),
				el("div.foot", { text: "Float and takings, less refunds and change given" })
			]),
			el("div.ctile.is-ok", {}, [
				el("div.label", { text: "Cash counted" }), countValue, countFoot
			]),
			gapTile
		]);

		function recount() {
			var value = countedTotal();
			var kinds = noteCount();
			// Nothing counted is not a balanced drawer, even when the book says
			// nil: it is a till nobody has looked in. It reads red until the
			// notes have actually been counted.
			var nothing = value === 0;
			var variance = value - expected;
			var over = variance > 0.005, short = variance < -0.005;

			countValue.textContent = K.money(value);
			countFoot.textContent = nothing
				? "Count the notes below"
				: kinds + (kinds === 1 ? " denomination" : " denominations") + " counted";

			gapTile.className = "ctile "
				+ (nothing || short ? "is-bad" : over ? "is-warn" : "is-ok");
			gapLabel.textContent = nothing ? "Nothing counted"
				: short ? "Short by" : over ? "Over by" : "Balanced";
			gapValue.textContent = nothing ? K.money(0) : K.money(Math.abs(variance));
			gapFoot.textContent = nothing
				? "Count the drawer before closing it."
				: (Math.abs(variance) > preview.variance_cap
					? "Over the limit \u2014 a manager has to close this."
					: "Within what a cashier may close.");
		}

		/* A note count is optional unless the shop insists, but it is the only
		 * way a cashier can show their working. */
		var denomFields = (preview.denominations || []).map(function (value) {
			var input = el("input", { type: "number", min: "0", step: "1", value: "",
				"data-denomination": value, class: "denom",
				"aria-label": K.money(value, { bare: true }) + " notes" });
			input.addEventListener("input", recount);
			notes.push(input);
			return el("div.field", {}, [el("label", { text: K.money(value, { bare: true }) }), input]);
		});

		var reason = el("textarea", { id: "force-reason", rows: 2,
			placeholder: "Why are you closing somebody else's till?" });

		var box = K.modal({
			title: forCounter
				? ["Counter ", el("span.chip.chip-accent", { text: forCounter.code }),
				   " planned to be closed for ",
				   el("span.who-name", { text: forCounter.cashier_name
					|| forCounter.cashier })]
				: "Count the drawer",
			wide: true,
			body: [
				el("p.hint", { text: "Count the drawer note by note. The total below "
					+ "adds itself up as you go." }),
				verdict,
				el("div.field-row-3", {}, denomFields),
				forCounter ? el("div.field", {}, [el("label", { text: "Reason" }), reason]) : null
			].filter(Boolean),
			foot: [
				el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", { text: "Close the till", onclick: submitClose })
			]
		});

		recount();

		function submitClose(event) {
			var button = event.currentTarget;
			button.disabled = true;

			var denominations = notes.map(function (field) {
				return { denomination: Number(field.dataset.denomination),
					count: Number(field.value || 0) };
			}).filter(function (row) { return row.count > 0; });
			var cash = countedTotal();

			var call = forCounter
				? A3.call("a3_tex.api.counter.force_close", {
					opening_entry: forCounter.session,
					counted: { counted_cash: cash, denominations: denominations },
					reason: reason.value
				})
				: A3.call("a3_tex.api.counter.close_session", {
					payload: { counted_cash: cash, denominations: denominations }
				});

			call.then(function (result) {
				box.close();
				K.toast(result.variance
					? "Closed, out by " + K.money(Math.abs(result.variance)) + "."
					: "Closed and balanced.", result.variance ? "bad" : "ok");
				if (result.print_url) window.open(result.print_url, "_blank");
				load();
			}).catch(function (error) {
				button.disabled = false;
				K.fail(error);
			});
		}
	}

	/* ------------------------------------------------------- the day book */
	function loadDayBook() {
		return A3.call("a3_tex.api.counter.day_book").then(function (book) {
			if (!book.rows.length) {
				K.fill($("#daybook"), []);
				return;
			}

			var rows = book.rows.map(function (row) {
				var out = row.variance;
				return el("tr", {}, [
					el("td", {}, [el("strong", { text: row.code })]),
					el("td", { text: row.cashier }),
					el("td", { text: K.time(row.opened_at) + (row.closed_at ? " – " + K.time(row.closed_at) : " – open") }),
					el("td.num", { text: row.bills }),
					el("td.num", { text: K.money(row.net_total) }),
					el("td.num", { text: K.money(row.expected_cash) }),
					el("td.num", { text: row.counted_cash === null ? "—" : K.money(row.counted_cash) }),
					el("td.num", {}, [
						out === null ? document.createTextNode("—")
							: el("span.chip" + (Math.abs(out) < 0.005 ? ".chip-ok"
								: out < 0 ? ".chip-bad" : ".chip-warn"),
								{ text: Math.abs(out) < 0.005 ? "balanced" : K.money(out) })
					]),
					el("td", {}, [
						row.forced ? el("span.chip.chip-warn", { text: "forced" }) : null,
						row.closing ? el("a.btn.btn-quiet.btn-sm", {
							text: "Slip",
							href: "/api/method/frappe.utils.print_format.download_pdf?doctype="
								+ encodeURIComponent("Tex Counter Closing")
								+ "&name=" + encodeURIComponent(row.closing)
								+ "&format=" + encodeURIComponent("Tex Counter Closing Slip")
								+ "&no_letterhead=1",
							target: "_blank"
						}) : null
					].filter(Boolean))
				]);
			});

			K.fill($("#daybook"), [el("section.panel", {}, [
				el("div.panel-head", {}, [
					el("div", {}, [
						el("h2", { text: "Today" }),
						el("div.sub", { text: book.is_supervisor
							? "Every till in the shop" : "Your shifts" })
					]),
					el("div.chip.chip-info", { text: K.money(book.totals.net_total) + " net" })
				]),
				el("div.panel-body.flush", {}, [
					el("div.tbl-wrap", {}, [
						el("table.tbl", {}, [
							el("thead", {}, [el("tr", {}, [
								el("th", { text: "Counter" }), el("th", { text: "Cashier" }),
								el("th", { text: "Shift" }), el("th.num", { text: "Bills" }),
								el("th.num", { text: "Net" }), el("th.num", { text: "Should be" }),
								el("th.num", { text: "Counted" }), el("th.num", { text: "Out by" }),
								el("th", { text: "" })
							])]),
							el("tbody", {}, rows)
						])
					])
				])
			])]);
		}).catch(K.fail);
	}

	document.addEventListener("DOMContentLoaded", function () {
		load();
		var refresh = $("#refresh");
		if (refresh) refresh.addEventListener("click", load);
		/* The drawer is a live figure; a stale one is worse than none. */
		setInterval(function () { if (state.session) load(); }, 60000);
	});
})();
