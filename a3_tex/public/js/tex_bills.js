/* A3-Tex.AI — /tex/bills. Looking a bill out, reprinting it, taking what is owed.
 *
 * Also where the stock ledger's drill-through lands: ?bill=SINV-… opens it.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var filters = { query: "", kind: "", on: "", page: 1 };

	function start() {
		drawShell();
		tiles();
		load(1);
		var wanted = new URLSearchParams(window.location.search).get("bill");
		if (wanted) open(wanted);
	}

	function drawShell() {
		$("#sub").textContent = "Every bill this counter has rung up";

		K.fill($("#main"), [
			el("section.ctiles", { id: "tiles" }),
			el("section.panel", {}, [
				el("div.panel-body", {}, [
					el("div.pos-search", {}, [
						el("input", { type: "search",
							placeholder: "Bill number, customer name or mobile…",
							oninput: K.debounce(function (e) {
								filters.query = e.target.value; load(1);
							}, 200) }),
						el("input", { type: "date", title: "One day only",
							onchange: function (e) {
								filters.on = e.target.value; tiles(); load(1);
							} }),
						el("select", {
							onchange: function (e) { filters.kind = e.target.value; load(1); }
						}, [
							el("option", { value: "", text: "Everything" }),
							el("option", { value: "sale", text: "Sales" }),
							el("option", { value: "return", text: "Refunds" }),
							el("option", { value: "unpaid", text: "Not paid in full" })
						])
					])
				])
			]),
			el("div", { id: "list" })
		]);
	}

	/* The tiles are one day's takings — today, or the day the counter picked. */
	function tiles() {
		A3.call("a3_tex.api.bills.summary", filters.on ? { on: filters.on } : {})
			.then(function (day) {
				var when = filters.on ? "on " + K.date(day.day) : "today";
				K.fill($("#tiles"), [
					tile("Sold " + when, K.money(day.sold)),
					tile("Came back", K.money(Math.abs(day.back)), null,
						day.back ? "warn" : null),
					tile("Bills " + when, String(day.bills || 0)),
					tile("Still owed", K.money(day.owed), null, day.owed ? "bad" : null)
				]);
			}).catch(K.fail);
	}

	/* 20:18, not "08:18 pm". A day's bills are read as a sequence, and a
	 * 24-hour clock sorts by eye without the reader decoding am/pm. */
	function hhmm(value) {
		if (!value) return "";
		var text = String(value);
		return text.length >= 5 ? text.slice(0, 5) : text;
	}

	function tile(label, value, foot, tone) {
		return el("div.ctile" + (tone ? " is-" + tone : ""), {}, [
			el("div.label", { text: label }), el("div.value", { text: value }),
			foot ? el("div.foot", { text: foot }) : null
		].filter(Boolean));
	}

	function load(page) {
		filters.page = page || filters.page || 1;
		A3.call("a3_tex.api.bills.list_bills", filters).then(function (data) {
			var rows = data.rows.map(function (row) {
				return el("tr.is-clickable", { onclick: function () { open(row.name); } }, [
					// The bill and when it was rung up are one fact, so they sit in
					// one cell — number first, then the day and the minute under it.
					el("td", {}, [
						el("div", {}, [el("span.mono", { text: row.name })]),
						el("div.sub-line", {}, [
							K.date(row.posting_date),
							el("span.time-pill", { text: hhmm(row.posting_time) })
						])
					]),
					el("td", {}, [el("div.chip-line", {}, [
						el("span.chip" + (row.is_return ? ".chip-warn" : ""),
							{ text: row.kind })])]),
					el("td", {}, [
						el("div", { text: row.customer_name || "Walk-in" }),
						el("div.sub-line", { text: row.mobile_no || "No number" })
					]),
					// Who served it, and which till they stood at — one line, because
					// together they are one answer to "who do I ask about this?"
					el("td.nowrap-cell", {}, [
						el("span", { text: row.cashier_name || "—" }),
						row.counter_code
							? el("span.chip.chip-accent.till-chip",
								{ text: row.counter_code })
							: null
					].filter(Boolean)),
					el("td.num", { text: K.qty(row.total_qty) }),
					el("td.num", { text: K.money(Math.abs(row.grand_total)) }),
					el("td.num", {}, [row.owed > 0.005
						? el("span.chip.chip-bad", { text: K.money(row.owed) })
						: document.createTextNode("—")])
				]);
			});

			K.fill($("#list"), [el("section.panel", {}, [
				el("div.panel-head", {}, [el("h2", { text: data.total + " bill(s)" })]),
				el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
					el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Bill" }), el("th", { text: "Kind" }),
							el("th", { text: "Customer" }), el("th", { text: "Served by" }),
							el("th.num", { text: "Pieces" }),
							el("th.num", { text: "Total" }), el("th.num", { text: "Owed" })
						])]),
						el("tbody", {}, rows.length ? rows : [
							el("tr", {}, [el("td", { colspan: 7 }, [
								el("div.empty", {}, [el("p", { text: "Nothing here." })])])])
						])
					])
				])]),
				K.pager(data, load)
			].filter(Boolean))]);
		}).catch(K.fail);
	}

	function open(invoice) {
		A3.call("a3_tex.api.bills.bill", { invoice: invoice }).then(function (doc) {
			var lines = doc.items.map(function (row) {
				return el("tr", {}, [
					el("td", {}, [
						el("div", { text: row.item_name }),
						el("div.muted", { text: [row.size, row.colour]
							.filter(Boolean).join(" · ") })
					]),
					el("td.num", { text: K.qty(row.qty, row.uom) }),
					el("td.num", { text: K.money(row.rate) }),
					el("td.num", { text: K.money(Math.abs(row.amount)) })
				]);
			});

			var money = [
				["Net", doc.totals.net],
				doc.totals.discount ? ["Discount", -doc.totals.discount] : null
			].filter(Boolean).concat(doc.taxes.map(function (band) {
				return ["GST " + band.rate + "% on " + K.money(band.taxable), band.total];
			})).concat([["Total", doc.totals.grand]]);

			var foot = [
				el("a.btn.btn-outline", { href: doc.print_url, target: "_blank",
					text: "Print again" })
			];
			if (doc.totals.owed > 0.005) {
				foot.push(el("button.btn.btn-primary", { text: "Take payment",
					onclick: function () { box.close(); collect(doc); } }));
			}
			if (doc.can_return) {
				foot.push(el("a.btn.btn-outline", {
					href: "/tex/returns?bill=" + encodeURIComponent(doc.name),
					text: "Take something back" }));
			}

			var box = K.modal({
				title: doc.name + " · " + doc.customer_name,
				wide: true,
				body: [
					el("p.hint", { text: K.date(doc.date) + " " + K.time(doc.time)
						+ (doc.cashier ? " · served by " + doc.cashier : "")
						+ (doc.return_against ? " · against " + doc.return_against : "") }),
					el("div.tbl-wrap", {}, [el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Item" }), el("th.num", { text: "Qty" }),
							el("th.num", { text: "Rate" }), el("th.num", { text: "Amount" })
						])]),
						el("tbody", {}, lines)
					])]),
					el("table.tbl", {}, [el("tbody", {}, money.map(function (pair) {
						return el("tr", {}, [
							el("td", { text: pair[0] }),
							el("td.num", { text: K.money(Math.abs(pair[1])) })
						]);
					}))]),
					doc.payments.length ? el("div", {}, [
						el("h3", { text: "Paid with" }),
						el("table.tbl", {}, [el("tbody", {}, doc.payments.map(function (pay) {
							return el("tr", {}, [
								el("td", { text: pay.mode }),
								el("td.num", { text: K.money(Math.abs(pay.amount)) })
							]);
						}))])
					]) : null,
					doc.totals.owed > 0.005
						? el("div.line-hint", { text: K.money(doc.totals.owed) + " still owed." })
						: null
				].filter(Boolean),
				foot: foot
			});
		}).catch(K.fail);
	}

	function collect(doc) {
		var amount = el("input", { type: "number", step: "0.01", min: "0",
			value: doc.totals.owed.toFixed(2), autofocus: true });
		var box = K.modal({
			title: "Take payment · " + doc.name,
			body: [
				el("p.hint", { text: K.money(doc.totals.owed) + " is owed on this bill." }),
				el("div.field", {}, [el("label", { text: "Taking" }), amount])
			],
			foot: [
				el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Take it",
					onclick: function (event) {
						event.currentTarget.disabled = true;
						A3.call("a3_tex.api.bills.collect", {
							invoice: doc.name, amount: Number(amount.value || 0)
						}).then(function (result) {
							box.close();
							K.toast("Took " + K.money(result.collected)
								+ (result.still_owed ? " · " + K.money(result.still_owed)
									+ " still owed" : " · paid in full"), "ok");
							tiles();
							load();
						}).catch(function (error) {
							event.currentTarget.disabled = false;
							K.fail(error);
						});
					}
				})
			]
		});
	}

	document.addEventListener("DOMContentLoaded", start);
})();
