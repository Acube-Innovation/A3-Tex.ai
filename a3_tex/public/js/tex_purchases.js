/* A3-Tex.AI — /tex/purchases. Orders, receipts and bills in one list.
 *
 * Three doctypes merged into one page, so the search box has to work across all
 * of them: the document's own number, the supplier's name, and the supplier's
 * bill number — which is the one a buyer usually has in their hand.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var filters = { stage: "", query: "", supplier: "", page: 1 };

	function load(page) {
		filters.page = page || filters.page || 1;
		A3.call("a3_tex.api.purchase.list_purchases", filters)
			.then(draw).catch(K.fail);
	}

	function reload() { load(1); }

	function draw(data) {
		$("#sub").textContent = data.total + " purchase(s)";

		var rows = data.rows.map(function (row) {
			var tone = row.docstatus === 0 ? ".chip-warn"
				: (row.kind === "Return" ? ".chip-bad" : ".chip-ok");
			return el("tr.is-clickable", {
				onclick: function () { open(row); }
			}, [
				// The document and the day the shop entered it.
				el("td", {}, [
					el("div", {}, [el("span.mono", { text: row.name })]),
					el("div.sub-line", { text: K.date(row.doc_date) })
				]),
				// What it is, and how it is being paid for.
				el("td", {}, [
					el("div.chip-line", {}, [el("span.chip" + tone, { text: row.kind })]),
					el("div.sub-line", { text: row.terms || "Cash" })
				]),
				el("td", {}, [
					el("div", { text: row.supplier_name }),
					el("div.sub-line", { text: row.mobile_no || "No number" })
				]),
				// Their own paperwork: its number, and its own date — which is
				// not the day the shop entered it.
				el("td", {}, [
					el("div", { text: row.bill_no || "—" }),
					el("div.sub-line", { text: row.bill_date
						? K.date(row.bill_date) : "—" })
				]),
				el("td.num", { text: K.qty(row.total_qty) }),
				el("td.num", { text: K.money(row.grand_total) }),
				el("td", {}, [el("span.chip", { text: row.status })])
			]);
		});

		K.fill($("#main"), [
			el("section.panel", {}, [
				el("div.panel-body", {}, [
					el("div.pos-search", {}, [
						el("input", {
							type: "search", value: filters.query,
							placeholder: "Document number, supplier, or their bill number…",
							oninput: K.debounce(function (e) {
								filters.query = e.target.value; reload();
							}, 200)
						}),
						el("select", {
							onchange: function (e) { filters.stage = e.target.value; reload(); }
						}, [el("option", { value: "", text: "Everything" })].concat(
							[["Purchase Order", "Orders"],
							 ["Purchase Receipt", "Receipts"],
							 ["Purchase Invoice", "Bills"]].map(function (pair) {
								return el("option", { value: pair[0], text: pair[1],
									selected: pair[0] === filters.stage });
							}))),
						el("select", { id: "supplier-filter" },
							[el("option", { value: "", text: "Every supplier" })])
					])
				])
			]),
			el("section.panel", {}, [
				el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
					el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Document" }), el("th", { text: "Kind" }),
							el("th", { text: "Supplier" }), el("th", { text: "Their bill" }),
							el("th.num", { text: "Pieces" }),
							el("th.num", { text: "Value" }), el("th", { text: "Status" })
						])]),
						el("tbody", {}, rows.length ? rows : [
							el("tr", {}, [el("td", { colspan: 7 }, [
								el("div.empty", {}, [
									el("p", { text: filters.query
										? "Nothing matches that."
										: "Nothing bought yet." })
								])
							])])
						])
					])
				])]),
				K.pager(data, load)
			].filter(Boolean))
		]);

		K.fill($("#actions"), [
			el("a.btn.btn-primary.btn-new", { href: "/tex/purchase", text: "+ New purchase" })
		]);

		fillSuppliers();
	}

	/* The supplier list is only worth fetching once; the filter keeps its value
	 * across reloads so a buyer can page through one mill's deliveries. */
	function fillSuppliers() {
		var picker = $("#supplier-filter");
		if (!picker) return;

		A3.call("a3_tex.api.suppliers.search", { query: "", limit: 100 })
			.then(function (rows) {
				rows.forEach(function (row) {
					picker.appendChild(el("option", {
						value: row.name, text: row.supplier_name,
						selected: row.name === filters.supplier
					}));
				});
				picker.addEventListener("change", function (e) {
					filters.supplier = e.target.value;
					reload();
				});
			}).catch(function () { /* the filter is a convenience, not the page */ });
	}

	function open(row) {
		A3.call("a3_tex.api.purchase.open_purchase",
			{ doctype: row.doctype, name: row.name }).then(function (doc) {
			var next = doc.next;
			K.modal({
				title: doc.name + " · " + doc.supplier_name,
				wide: true,
				body: [
					el("p.hint", { text: doc.status + " · " + K.date(doc.date)
						+ (doc.bill_no ? " · their bill " + doc.bill_no : "") }),
					el("div.tbl-wrap", {}, [el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Item" }), el("th", { text: "Size / Colour" }),
							el("th.num", { text: "Qty" }), el("th.num", { text: "Rate" }),
							el("th.num", { text: "Sells at" }), el("th.num", { text: "Amount" })
						])]),
						el("tbody", {}, doc.items.map(function (line) {
							return el("tr", {}, [
								el("td", { text: line.item_name }),
								el("td", { text: [line.size, line.colour].filter(Boolean).join(" / ") }),
								el("td.num", { text: K.qty(line.qty, line.uom) }),
								el("td.num", { text: K.money(line.rate) }),
								el("td.num", { text: line.selling_rate ? K.money(line.selling_rate) : "—" }),
								el("td.num", { text: K.money(line.amount) })
							]);
						}))
					])])
				],
				foot: [
					el("a.btn.btn-outline", {
						href: "/api/method/frappe.utils.print_format.download_pdf?doctype="
							+ encodeURIComponent(doc.doctype) + "&name=" + encodeURIComponent(doc.name)
							+ "&format=" + encodeURIComponent(
								doc.doctype === "Purchase Order" ? "Tex Purchase Order"
								: doc.doctype === "Purchase Receipt" ? "Tex Goods Receipt Note"
								: "Tex Purchase Receipt (Bill)")
							+ "&no_letterhead=1",
						target: "_blank", text: "Print"
					}),
					next ? el("button.btn.btn-primary", {
						text: next.label,
						onclick: function () { advance(doc, next); }
					}) : null
				].filter(Boolean)
			});
		}).catch(K.fail);
	}

	function advance(doc, next) {
		var call = next.action === "receive"
			? A3.call("a3_tex.api.purchase.make_receipt_from_order",
				{ purchase_order: doc.name })
			: A3.call("a3_tex.api.purchase.make_invoice_from_receipt",
				{ purchase_receipt: doc.name });

		call.then(function (made) {
			K.toast("Made " + made.name, "ok");
			reload();
		}).catch(K.fail);
	}

	document.addEventListener("DOMContentLoaded", function () { load(1); });
})();
