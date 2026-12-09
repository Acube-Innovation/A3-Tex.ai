/* A3-Tex.AI — /tex/suppliers. Who the shop buys from, and where the account
 * stands with each of them.
 *
 * The same two-panel shape as the customers screen: suppliers down the left,
 * one supplier's account on the right — total billed, paid and pending, then
 * every bill, with a spreadsheet to download and each document a click away.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$, glyph = K.glyph;

	var term = "";          /* the left-hand search */
	var chosen = null;      /* the supplier on the right */
	var listPage = 1;

	var LIST_PAGE = 10;     /* suppliers down the left */
	var BILL_PAGE = 8;      /* their bills on the right */

	function face(row) {
		var name = (row.supplier_name || "?").trim();
		return el("span.face.face-letter", { text: name.charAt(0).toUpperCase() });
	}

	function start() {
		$("#sub").textContent = "Everyone the shop buys from";
		K.fill($("#main"), [
			el("div.cust-split", {}, [
				el("aside.cust-list", {}, [
					el("div.cust-search", {}, [
						el("input", { type: "search", autofocus: true,
							placeholder: "Name or GSTIN…",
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
			el("button.btn.btn-primary.btn-new", { text: "+ New supplier",
				onclick: function () { editor(null); } })
		]);
		loadList(1);
		blankDetail();
	}

	function blankDetail() {
		K.fill($("#detail"), [el("div.empty.cust-blank", {}, [
			el("p", { text: "Pick a supplier on the left to see the account and its bills." })
		])]);
	}

	/* ------------------------------------------------------- the suppliers */
	function loadList(page) {
		listPage = page || 1;
		A3.call("a3_tex.api.suppliers.list_suppliers",
			{ query: term, page: listPage, page_size: LIST_PAGE })
			.then(function (data) {
				var rows = data.rows || [];
				K.fill($("#people"), [
					el("div.people", {}, rows.length ? rows.map(function (row) {
						return el("button.person" + (chosen === row.name ? " is-on" : ""), {
							type: "button", onclick: function () { open(row.name); }
						}, [
							face(row),
							el("span.person-who", {}, [
								el("span.person-name", { text: row.supplier_name }),
								el("span.person-num", { text: row.pending
									? K.money(row.pending) + " pending"
									: (row.category || "No dues") })
							])
						]);
					}) : [el("div.empty", {}, [el("p", { text: term
						? "Nobody by that name or GSTIN."
						: "No suppliers yet. Add the first mill." })])]),
					K.pager(data, loadList)
				].filter(Boolean));
			}).catch(K.fail);
	}

	/* ------------------------------------------------------- one supplier */
	function open(supplier) {
		chosen = supplier;
		loadList(listPage);
		A3.call("a3_tex.api.suppliers.profile", { supplier: supplier })
			.then(function (row) {
				return A3.call("a3_tex.api.suppliers.summary", { supplier: supplier })
					.then(function (sum) { render(row, sum); });
			}).catch(K.fail);
	}

	function render(row, sum) {
		K.fill($("#detail"), [
			el("div.cust-head", {}, [
				face(row),
				el("div", {}, [
					el("h2", { text: row.supplier_name }),
					el("div.cust-sub", { text: [row.category, row.gstin,
						row.credit_days ? row.credit_days + " days credit" : null]
						.filter(Boolean).join(" · ") || "No terms on file" })
				]),
				el("button.btn.btn-outline.btn-sm", { text: "Edit",
					onclick: function () { editor(row); } })
			]),
			el("div.sup-cards", {}, [
				card("Total billed", K.money(sum.total), "bills rung up", null),
				card("Paid", K.money(sum.paid), "settled with them", "is-ok"),
				card("Pending", K.money(sum.pending),
					sum.pending ? "still owed" : "nothing owed",
					sum.pending ? "is-due" : null)
			]),
			el("div", { id: "lately" })
		]);
		loadBills(1);
	}

	function card(label, value, foot, cls) {
		return el("div.ctile" + (cls ? "." + cls : ""), {}, [
			el("div.label", { text: label }),
			el("div.value", { text: value }),
			el("div.foot", { text: foot })
		]);
	}

	function loadBills(page) {
		A3.call("a3_tex.api.suppliers.supplier_bills",
			{ supplier: chosen, page: page || 1, page_size: BILL_PAGE })
			.then(function (data) {
				var rows = data.rows || [];
				K.fill($("#lately"), [el("section.panel", {}, [
					el("div.panel-head", {}, [
						el("h3", { text: "Bills" }),
						el("div.pg-tools", {}, [
							el("span.panel-note", { text: data.total + " document(s)" }),
							data.total ? el("a.btn.btn-outline.btn-sm", {
								href: "/api/method/a3_tex.api.suppliers.export_bills?supplier="
									+ encodeURIComponent(chosen),
								title: "Download all of them as a spreadsheet"
							}, [glyph("download"), document.createTextNode(" Excel")]) : null
						].filter(Boolean))
					]),
					el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
						el("table.tbl", {}, [
							el("thead", {}, [el("tr", {}, [
								el("th", { text: "Document" }), el("th", { text: "Their bill" }),
								el("th", { text: "When" }), el("th", {}),
								el("th.num", { text: "Amount" }), el("th.num", { text: "Pending" })
							])]),
							el("tbody", {}, rows.length ? rows.map(function (row) {
								return el("tr.is-clickable", {
									onclick: function () { viewDoc(row.name); }
								}, [
									el("td", {}, [el("strong.mono", { text: row.name })]),
									el("td", { text: row.bill_no || "—" }),
									el("td", { text: K.date(row.posting_date) }),
									el("td", {}, [el("span.chip"
										+ (row.is_return ? ".chip-warn" : ".chip-ok"),
										{ text: row.kind })]),
									el("td.num", { text: K.money(row.grand_total) }),
									el("td.num", { text: row.outstanding_amount
										? K.money(row.outstanding_amount) : "—" })
								]);
							}) : [el("tr", {}, [el("td", { colspan: 6 }, [
								el("div.empty", {}, [
									el("p", { text: "No bills from them at this shop yet." })])
							])])])
						])
					])]),
					K.pager(data, loadBills)
				].filter(Boolean))]);
			}).catch(K.fail);
	}

	/* A look at the document, not a trip to it — the account stays on screen. */
	function viewDoc(invoice) {
		A3.call("a3_tex.api.purchase.open_purchase",
			{ doctype: "Purchase Invoice", name: invoice }).then(function (doc) {
			var box = K.modal({
				title: doc.name + (doc.bill_no ? " · their " + doc.bill_no : ""),
				wide: true,
				body: [
					el("div.bill-meta", {}, [
						el("span", { text: K.date(doc.date) }),
						el("span", { text: doc.supplier_name }),
						doc.status ? el("span", { text: doc.status }) : null
					].filter(Boolean)),
					el("div.tbl-wrap", {}, [el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Item" }), el("th.num", { text: "Qty" }),
							el("th.num", { text: "Rate" }), el("th.num", { text: "Amount" })
						])]),
						el("tbody", {}, (doc.items || []).map(function (line) {
							var bits = [line.size, line.colour].filter(Boolean).join(" · ");
							return el("tr", {}, [
								el("td", {}, [
									el("div", { text: line.item_name }),
									bits ? el("div.line-meta", { text: bits }) : null
								].filter(Boolean)),
								el("td.num", { text: K.qty(line.qty, line.uom) }),
								el("td.num", { text: K.money(line.rate) }),
								el("td.num", { text: K.money(line.amount) })
							]);
						}))
					])]),
					el("div.bill-sums", {}, [
						sumRow("Net", doc.totals.net),
						doc.totals.tax ? sumRow("Tax", doc.totals.tax) : null,
						sumRow("Total", doc.totals.grand, true)
					].filter(Boolean))
				],
				foot: [
					el("button.btn.btn-outline", {
						text: "Print",
						/* print_url hands back the real PDF address; open that,
						 * not the endpoint, which only answers with the address. */
						onclick: function () {
							A3.call("a3_tex.api.purchase.print_url", {
								doctype: "Purchase Invoice", name: invoice, kind: "grn"
							}).then(function (url) { window.open(url, "_blank"); })
							.catch(K.fail);
						}
					}),
					el("button.btn.btn-primary", { text: "Close",
						onclick: function () { box.close(); } })
				]
			});
		}).catch(K.fail);
	}

	function sumRow(label, value, strong) {
		return el("div.bill-sum" + (strong ? ".is-total" : ""), {}, [
			el("span", { text: label }), el("span.num", { text: K.money(value) })
		]);
	}

	/* ------------------------------------------------------------ editor */
	function editor(existing) {
		var name = el("input", { type: "text", value: existing ? existing.supplier_name : "" });
		var gstin = el("input", { type: "text", value: existing && existing.gstin || "",
			maxlength: "15", style: "text-transform:uppercase" });
		var credit = el("input", { type: "number", min: "0",
			value: existing ? existing.credit_days || 0 : 0 });
		var category = el("select");

		A3.call("a3_tex.api.suppliers.categories").then(function (rows) {
			K.fill(category, rows.map(function (c) {
				return el("option", { value: c, text: c,
					selected: existing && existing.category === c });
			}));
		});

		var box = K.modal({
			title: existing ? "Edit supplier" : "New supplier",
			body: [
				el("div.field", {}, [el("label", { text: "Name" }), name]),
				el("div.field-row", {}, [
					el("div.field", {}, [el("label", { text: "Kind" }), category]),
					el("div.field", {}, [el("label", { text: "Credit days" }), credit])
				]),
				el("div.field", {}, [el("label", { text: "GSTIN" }), gstin,
					el("div.hint", { text: "15 characters, starting with the state code." })])
			],
			foot: [
				el("button.btn.btn-outline", { text: "Cancel",
					onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Save",
					onclick: function () {
						A3.call("a3_tex.api.suppliers.save", {
							payload: {
								supplier: existing ? existing.name : null,
								supplier_name: name.value,
								category: category.value,
								credit_days: Number(credit.value || 0),
								gstin: gstin.value.toUpperCase()
							}
						}).then(function (saved) {
							box.close();
							K.toast("Saved.", "ok");
							loadList(listPage);
							open(chosen || (saved && saved.name)
								|| (existing && existing.name));
						}).catch(K.fail);
					}
				})
			]
		});
	}

	document.addEventListener("DOMContentLoaded", start);
})();
