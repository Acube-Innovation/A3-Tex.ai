/* A3-Tex.AI — /tex/customers. Who has been in, and what they bought. */
(function () {
	"use strict";

	var el = K.el, $ = K.$;

	var term = "";        /* what is typed in the left-hand search */
	var chosen = null;    /* the customer whose detail is on the right */

	var listPage = 1;     /* which page of people is showing */

	var LIST_PAGE = 10;   /* people down the left */
	var BILL_PAGE = 8;    /* their bills on the right */

	/* A face if the shop has one, otherwise the initial. A round letter is not
	 * decoration: at a counter the eye finds a row by its shape before it reads
	 * the name, and every row looking identical is what makes a list slow. */
	function face(row) {
		if (row.image) {
			return el("img.face", { src: row.image, alt: "", loading: "lazy" });
		}
		var name = (row.customer_name || "?").trim();
		return el("span.face.face-letter", { text: name.charAt(0).toUpperCase() });
	}

	function start() {
		$("#sub").textContent = "Everyone who has been in";
		K.fill($("#main"), [
			el("div.cust-split", {}, [
				el("aside.cust-list", {}, [
					el("div.cust-search", {}, [
						el("input", { type: "search", autofocus: true,
							placeholder: "Name or mobile number\u2026",
							oninput: K.debounce(function (e) {
								term = e.target.value;
								loadList(1);
							}, 200) })
					]),
					el("div", { id: "people" })
				]),
				el("section.cust-detail", { id: "detail" }, [])
			])
		]);
		K.fill($("#actions"), [
			el("button.btn.btn-primary.btn-new", { text: "+ New customer",
				onclick: function () { editor(null); } })
		]);
		loadList(1);
		blankDetail();
	}

	function blankDetail() {
		K.fill($("#detail"), [el("div.empty.cust-blank", {}, [
			el("p", { text: "Pick somebody on the left to see what they have bought." })
		])]);
	}

	/* ------------------------------------------------------------ the people */
	function loadList(page) {
		listPage = page || 1;
		A3.call("a3_tex.api.customer.list_customers",
			{ query: term, page: listPage, page_size: LIST_PAGE })
			.then(function (data) {
				var rows = data.rows || [];
				K.fill($("#people"), [
					el("div.people", {}, rows.length ? rows.map(function (row) {
						return el("button.person" + (chosen === row.name ? " is-on" : ""), {
							type: "button",
							onclick: function () { open(row.name); }
						}, [
							face(row),
							el("span.person-who", {}, [
								el("span.person-name", { text: row.customer_name }),
								el("span.person-num", { text: row.mobile_no || "No number" })
							])
						]);
					}) : [el("div.empty", {}, [el("p", { text: term
						? "Nobody by that name or number."
						: "No customers yet. The first sale can add one." })])]),
					K.pager(data, loadList)
				].filter(Boolean));
			}).catch(K.fail);
	}

	/* ------------------------------------------------------------ one person */
	function open(customer) {
		chosen = customer;
		loadList(listPage);
		A3.call("a3_tex.api.customer.profile", { customer: customer })
			.then(function (row) {
				K.fill($("#detail"), [
					el("div.cust-head", {}, [
						face(row),
						el("div", {}, [
							el("h2", { text: row.customer_name }),
							el("div.cust-sub", { text: (row.mobile_no || "No number")
								+ (row.customer_group ? " \u00b7 " + row.customer_group : "") })
						]),
						el("button.btn.btn-outline.btn-sm", { text: "Edit",
							onclick: function () { editor(row); } })
					]),
					el("div.cust-cards", {}, [
						el("div.ctile", {}, [
							el("div.label", { text: "Shop visits" }),
							el("div.value", { text: String(row.visits || 0) }),
							el("div.foot", { text: "bills rung up" })
						]),
						el("div.ctile", {}, [
							el("div.label", { text: "Spent with us" }),
							el("div.value", { text: K.money(row.spent || 0) }),
							el("div.foot", { text: "after anything returned" })
						])
					]),
					el("div", { id: "lately" })
				]);
				loadBills(1);
			}).catch(K.fail);
	}

	function loadBills(page) {
		A3.call("a3_tex.api.customer.customer_bills",
			{ customer: chosen, page: page || 1, page_size: BILL_PAGE })
			.then(function (data) {
				var rows = data.rows || [];
				K.fill($("#lately"), [el("section.panel", {}, [
					el("div.panel-head", {}, [
						el("h3", { text: "Lately" }),
						el("span.panel-note", { text: data.total + " bill(s)" })
					]),
					el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
						el("table.tbl", {}, [
							el("thead", {}, [el("tr", {}, [
								el("th", { text: "Bill" }), el("th", { text: "When" }),
								el("th", {}), el("th.num", { text: "Amount" })
							])]),
							el("tbody", {}, rows.length ? rows.map(function (row) {
								return el("tr.is-clickable", {
									onclick: function () { viewBill(row.name); }
								}, [
									el("td", {}, [el("strong", { text: row.name })]),
									el("td", { text: row.posting_date }),
									el("td", {}, [el("span.chip"
										+ (row.is_return ? ".chip-warn" : ".chip-ok"),
										{ text: row.kind })]),
									el("td.num", { text: K.money(row.grand_total) })
								]);
							}) : [el("tr", {}, [el("td", { colspan: 4 }, [
								el("div.empty", {}, [
									el("p", { text: "Nothing bought here yet." })])
							])])])
						])
					])]),
					K.pager(data, loadBills)
				].filter(Boolean))]);
			}).catch(K.fail);
	}

	/* A look at the bill, not a trip to it. The counter is in the middle of
	 * something on this screen; sending them to /tex/bills loses their place in
	 * the list and their search. Closing puts them back exactly where they were. */
	function viewBill(invoice) {
		A3.call("a3_tex.api.bills.bill", { invoice: invoice }).then(function (doc) {
			var box = K.modal({
				title: doc.name + (doc.is_return ? " \u00b7 Return" : ""),
				wide: true,
				body: [
					el("div.bill-meta", {}, [
						el("span", { text: doc.date + " " + (doc.time || "").slice(0, 5) }),
						doc.counter ? el("span", { text: "Counter " + doc.counter }) : null,
						doc.cashier ? el("span", { text: doc.cashier }) : null
					].filter(Boolean)),
					el("div.tbl-wrap", {}, [el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Item" }), el("th.num", { text: "Qty" }),
							el("th.num", { text: "Rate" }), el("th.num", { text: "Amount" })
						])]),
						el("tbody", {}, (doc.items || []).map(function (line) {
							var bits = [line.size, line.colour].filter(Boolean).join(" \u00b7 ");
							return el("tr", {}, [
								el("td", {}, [
									el("div", { text: line.item_name }),
									bits ? el("div.line-meta", { text: bits }) : null
								].filter(Boolean)),
								el("td.num", { text: line.qty + " " + (line.uom || "") }),
								el("td.num", { text: K.money(line.rate) }),
								el("td.num", { text: K.money(line.amount) })
							]);
						}))
					])]),
					el("div.bill-sums", {}, [
						sum("Net", doc.totals.net),
						doc.totals.discount ? sum("Discount", -doc.totals.discount) : null,
						sum("Tax", doc.totals.tax),
						sum("Total", doc.totals.grand, true),
						doc.totals.owed ? sum("Still owed", doc.totals.owed) : null
					].filter(Boolean)),
					(doc.payments || []).length ? el("div.bill-pays", {},
						doc.payments.map(function (pay) {
							return el("span.chip", { text: pay.mode + " " + K.money(pay.amount) });
						})) : null
				].filter(Boolean),
				foot: [
					el("a.btn.btn-outline", { href: doc.print_url, target: "_blank",
						text: "Print" }),
					el("button.btn.btn-primary", { text: "Close",
						onclick: function () { box.close(); } })
				]
			});
		}).catch(K.fail);
	}

	function sum(label, value, strong) {
		return el("div.bill-sum" + (strong ? ".is-total" : ""), {}, [
			el("span", { text: label }),
			el("span.num", { text: K.money(value) })
		]);
	}

	function editor(existing) {
		var name = el("input", { type: "text", value: existing ? existing.customer_name : "" });
		var mobile = el("input", { type: "tel", maxlength: "10",
			value: existing && existing.mobile_no || "" });

		var box = K.modal({
			title: existing ? "Edit customer" : "New customer",
			body: [
				el("div.field", {}, [el("label", { text: "Name" }), name]),
				el("div.field", {}, [el("label", { text: "Mobile" }), mobile,
					el("div.hint", { text: "Ten digits. This is how the counter finds them." })])
			],
			foot: [
				el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Save",
					onclick: function () {
						A3.call("a3_tex.api.customer.save", {
							payload: {
								customer: existing ? existing.name : null,
								customer_name: name.value, mobile_no: mobile.value
							}
						}).then(function (row) {
							box.close();
							K.toast("Saved.", "ok");
							/* Stay where they were: rebuild the list, then put the
							 * same person back on the right. */
							loadList(listPage);
							open(chosen || (row && row.name));
						}).catch(K.fail);
					}
				})
			]
		});
	}

	document.addEventListener("DOMContentLoaded", start);
})();
