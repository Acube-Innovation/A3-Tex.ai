/* A3-Tex.AI — /tex/purchase_returns. Sending goods back to a supplier.
 *
 * The shape is chosen for you and said out loud before you commit: whether the
 * goods just go back, or the bill is reduced too, or both.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var state = { source: null, picked: {} };
	var history = { supplier: "", reason: "", page: 1 };

	function start() {
		$("#sub").textContent = "Find the supplier's bill or receipt";
		draw();
		load();
	}

	function draw() {
		K.fill($("#main"), [
			el("section.panel", {}, [
				el("div.panel-body", {}, [
					el("input", { type: "search", id: "find", autofocus: true,
						placeholder: "Supplier document number, or leave blank for recent…",
						oninput: K.debounce(function (e) { find(e.target.value); }, 200) }),
					el("div", { id: "found" })
				])
			]),
			el("div", { id: "picker" }),
			el("div", { id: "history" })
		]);
		find("");
	}

	function find(query) {
		A3.call("a3_tex.api.purchase_return.searchable_purchases", { query: query })
			.then(function (rows) {
				K.fill($("#found"), [el("div.tbl-wrap", {}, [
					el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Document" }), el("th", { text: "Kind" }),
							el("th", { text: "Supplier" }), el("th", { text: "Their bill" }),
							el("th", { text: "Date" }), el("th.num", { text: "Value" })
						])]),
						el("tbody", {}, rows.length ? rows.map(function (row) {
							return el("tr.is-clickable", {
								onclick: function () { open(row.doctype, row.name); }
							}, [
								el("td", {}, [el("span.mono", { text: row.name })]),
								el("td", { text: row.doctype === "Purchase Receipt"
									? "Receipt" : "Bill" }),
								el("td", { text: row.supplier_name }),
								el("td", { text: row.bill_no || "—" }),
								el("td", { text: K.date(row.posting_date) }),
								el("td.num", { text: K.money(row.grand_total) })
							]);
						}) : [el("tr", {}, [el("td", { colspan: 6 }, [
							el("div.empty", {}, [el("p", { text: "Nothing to send back." })])
						])])])
					])
				])]);
			}).catch(K.fail);
	}

	function open(doctype, name) {
		A3.call("a3_tex.api.purchase_return.returnable_lines",
			{ doctype: doctype, name: name }).then(function (source) {
			state.source = source;
			state.picked = {};
			drawPicker();
		}).catch(K.fail);
	}

	function drawPicker() {
		var source = state.source;

		var rows = source.lines.map(function (line) {
			return el("tr", {}, [
				el("td", {}, [
					el("div", { text: line.item_name }),
					el("div.muted", { text: [line.size, line.colour]
						.filter(Boolean).join(" · ") })
				]),
				el("td.num", { text: K.qty(line.original_qty, line.uom) }),
				el("td.num", { text: line.already_returned
					? K.qty(line.already_returned) : "—" }),
				el("td.num", {}, [el("span.chip" + (line.returnable > 0 ? "" : ".chip-bad"),
					{ text: K.qty(line.returnable) })]),
				el("td", {}, [el("input", {
					type: "number", min: "0", step: "0.01", value: "0",
					max: String(line.returnable), disabled: line.returnable <= 0,
					onchange: function (e) {
						var qty = Number(e.target.value || 0);
						if (qty > 0) state.picked[line.row] = { row: line.row, qty: qty };
						else delete state.picked[line.row];
						drawFooter();
					}
				})])
			]);
		});

		K.fill($("#picker"), [el("section.panel", {}, [
			el("div.panel-head", {}, [
				el("div", {}, [
					el("h2", { text: source.name + " · " + source.supplier_name }),
					el("div.sub", { text: K.date(source.posting_date)
						+ (source.bill_no ? " · their bill " + source.bill_no : "") })
				]),
				el("span.chip.chip-info", { text: source.shapes.shape.replace(/_/g, " ") })
			]),
			el("div.panel-body", {}, [
				el("div.line-hint", { text: source.shapes.explains }),
				!source.window.takes_returns
					? el("div.line-hint", { text: "This supplier is not marked as taking "
						+ "returns. Check before sending anything." })
					: (source.window.limited && !source.window.within
						? el("div.line-hint", { text: "Their window was "
							+ K.date(source.window.return_by) + " — "
							+ source.window.days_ago + " days ago." })
						: null)
			].filter(Boolean)),
			el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
				el("table.tbl", {}, [
					el("thead", {}, [el("tr", {}, [
						el("th", { text: "Item" }), el("th.num", { text: "Bought" }),
						el("th.num", { text: "Gone already" }),
						el("th.num", { text: "Can go back" }), el("th", { text: "Sending" })
					])]),
					el("tbody", {}, rows)
				])
			])]),
			el("div.panel-body", { id: "picker-foot" })
		])]);

		drawFooter();
	}

	function drawFooter() {
		var reason = el("select", { id: "reason" },
			[el("option", { value: "", text: "Why is it going back?" })]);
		A3.call("a3_tex.api.purchase_return.reasons").then(function (rows) {
			rows.forEach(function (r) {
				reason.appendChild(el("option", { value: r, text: r }));
			});
		});

		var remarks = el("input", { type: "text", id: "remarks",
			placeholder: "What happened — the supplier will ask" });
		var rate = el("input", { type: "number", id: "rate", step: "0.01",
			placeholder: "Difference per piece" });

		reason.addEventListener("change", function () {
			rate.parentElement.style.display =
				reason.value === "Rate Difference" ? "" : "none";
		});

		var picked = Object.keys(state.picked).length;

		K.fill($("#picker-foot"), [
			el("div.field-row-3", {}, [
				el("div.field", {}, [el("label", { text: "Reason" }), reason]),
				el("div.field", {}, [el("label", { text: "Note" }), remarks]),
				el("div.field", { style: "display:none" }, [
					el("label", { text: "Rate difference" }), rate])
			]),
			el("div.pay-modes", {}, [
				el("button.btn.btn-outline", { text: "Start again", onclick: draw }),
				el("button.btn.btn-primary", {
					text: "Send it back", disabled: !picked, onclick: submit
				})
			])
		]);
	}

	function submit(event) {
		var button = event.currentTarget;
		if (!$("#reason").value) { K.toast("Pick a reason first.", "bad"); return; }
		button.disabled = true;

		var isRate = $("#reason").value === "Rate Difference";
		var lines = Object.values(state.picked).map(function (row) {
			return isRate
				? { row: row.row, qty: row.qty, rate: Number($("#rate").value || 0) }
				: { row: row.row, qty: row.qty };
		});

		A3.call("a3_tex.api.purchase_return.save_return", {
			payload: {
				against_doctype: state.source.doctype, against: state.source.name,
				reason: $("#reason").value, remarks: $("#remarks").value, lines: lines
			}
		}).then(function (draft) {
			return A3.call("a3_tex.api.purchase_return.submit_return", { name: draft.name });
		}).then(function (result) {
			K.toast("Sent back · " + [result.return_receipt, result.debit_note]
				.filter(Boolean).join(" and "), "ok");
			if (result.print_url) window.open(result.print_url, "_blank");
			start();
		}).catch(function (error) {
			button.disabled = false;
			K.fail(error);
		});
	}

	function load(page) {
		history.page = page || history.page || 1;
		A3.call("a3_tex.api.purchase_return.list_returns", history).then(function (data) {
			if (!data.rows.length && !history.reason && !history.supplier) {
				K.fill($("#history"), []); return;
			}
			K.fill($("#history"), [el("section.panel", {}, [
				el("div.panel-head", {}, [
					el("div", {}, [
						el("h2", { text: "Sent back lately" }),
						el("div.sub", { text: data.total + " in all" })
					]),
					el("select", { id: "reason-filter",
						onchange: function (e) { history.reason = e.target.value; load(1); }
					}, [el("option", { value: "", text: "Every reason" })])
				]),
				el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
					el("table.tbl", {}, [
						el("thead", {}, [el("tr", {}, [
							el("th", { text: "Record" }), el("th", { text: "Supplier" }),
							el("th", { text: "Against" }), el("th", { text: "Reason" }),
							el("th.num", { text: "Value" }), el("th", { text: "Raised" })
						])]),
						el("tbody", {}, data.rows.map(function (row) {
							return el("tr", {}, [
								el("td", {}, [el("span.mono", { text: row.name })]),
								el("td", { text: row.supplier_name }),
								el("td", {}, [el("span.mono.muted", { text: row.return_against })]),
								el("td", { text: row.reason }),
								el("td.num", { text: K.money(row.grand_total) }),
								el("td", { text: [row.return_receipt, row.debit_note]
									.filter(Boolean).join(" · ") || "—" })
							]);
						}))
					])
				])]),
				K.pager(data, load)
			].filter(Boolean))]);

			fillReasons();
		}).catch(K.fail);
	}

	function fillReasons() {
		var picker = $("#reason-filter");
		if (!picker) return;
		A3.call("a3_tex.api.purchase_return.reasons").then(function (rows) {
			rows.forEach(function (reason) {
				picker.appendChild(el("option", { value: reason, text: reason,
					selected: reason === history.reason }));
			});
		}).catch(function () { /* the filter is a convenience, not the page */ });
	}

	document.addEventListener("DOMContentLoaded", start);
})();
