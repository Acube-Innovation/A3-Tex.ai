/* A3-Tex.AI — /tex/reports.
 *
 * The register, grouped the way a shop thinks, each report shown by what it
 * answers rather than by its name.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var register = null;

	function start() {
		A3.call("a3_tex.api.reports.catalogue").then(function (data) {
			register = data;
			drawList();
		}).catch(K.fail);
	}

	function drawList() {
		var count = register.groups.reduce(function (sum, g) {
			return sum + g.reports.length; }, 0);
		$("#sub").textContent = count + " report(s) you can open";
		$("#title").firstChild.textContent = "Reports ";

		K.fill($("#main"), register.groups.map(function (group) {
			return el("section.panel", {}, [
				el("div.panel-head", {}, [el("h2", { text: group.label })]),
				el("div.panel-body", {}, [
					el("div.tiles", {}, group.reports.map(function (report) {
						return el("button.tile", {
							type: "button",
							onclick: function () { open(report.name); }
						}, [
							el("div.t-name", { text: report.name }),
							el("div.t-meta", { text: report.answers }),
							el("div.t-foot", {}, [
								el("span.chip" + (report.favourite ? ".chip-info" : ""),
									{ text: report.favourite ? "★ pinned" : "Open" })
							])
						]);
					}))
				])
			]);
		}));

		K.fill($("#actions"), []);
	}

	function open(name) {
		A3.call("a3_tex.api.reports.definition", { name: name }).then(function (def) {
			drawReport(def, {});
		}).catch(K.fail);
	}

	function drawReport(def, filters) {
		$("#title").firstChild.textContent = def.name + " ";
		$("#sub").textContent = def.answers;

		var inputs = {};
		var fields = def.filters.map(function (spec) {
			var input;
			if (spec.fieldtype === "Date") {
				input = el("input", { type: "date", value: filters[spec.fieldname] || "" });
			} else {
				input = el("input", { type: "text",
					placeholder: spec.options ? "Any " + spec.options.toLowerCase() : "",
					value: filters[spec.fieldname] || "" });
			}
			inputs[spec.fieldname] = input;
			return el("div.field", {}, [
				el("label", { text: spec.label || spec.fieldname }), input
			]);
		});

		K.fill($("#main"), [
			el("section.panel", {}, [
				el("div.panel-body", {}, [
					el("div.field-row-3", {}, fields),
					el("div.pay-modes", {}, [
						el("button.btn.btn-outline", { text: "Back to reports",
							onclick: drawList }),
						el("button.btn.btn-primary", { text: "Run it", onclick: runIt })
					])
				])
			]),
			el("div", { id: "result" })
		]);

		K.fill($("#actions"), [
			el("button.btn.btn-quiet.btn-sm", { text: "Pin", onclick: function () {
				A3.call("a3_tex.api.reports.toggle_favourite", { name: def.name })
					.then(function () { K.toast("Updated.", "ok"); start(); })
					.catch(K.fail);
			} })
		]);

		function runIt(event) {
			var button = event.currentTarget;
			button.disabled = true;

			var chosen = {};
			Object.keys(inputs).forEach(function (key) {
				if (inputs[key].value) chosen[key] = inputs[key].value;
			});

			A3.call("a3_tex.api.reports.run", { name: def.name, filters: chosen })
				.then(function (result) {
					button.disabled = false;
					drawResult(def, result);
				})
				.catch(function (error) { button.disabled = false; K.fail(error); });
		}
	}

	function drawResult(def, result) {
		if (!result.rows.length) {
			K.fill($("#result"), [el("section.panel", {}, [el("div.panel-body", {}, [
				el("div.empty", {}, [
					el("h3", { text: "Nothing to show" }),
					el("p", { text: "No rows for those dates." })
				])
			])])]);
			return;
		}

		var columns = result.columns.map(function (column) {
			return typeof column === "string"
				? { label: column, fieldname: column, fieldtype: "Data" }
				: column;
		});

		var head = el("tr", {}, columns.map(function (column) {
			return el("th" + (isNumeric(column) ? ".num" : ""), { text: column.label });
		}));

		var body = result.rows.map(function (row) {
			return el("tr", {}, columns.map(function (column) {
				var value = Array.isArray(row) ? row[columns.indexOf(column)]
					: row[column.fieldname];
				return el("td" + (isNumeric(column) ? ".num" : ""), { text: format(column, value) });
			}));
		});

		K.fill($("#result"), [el("section.panel", {}, [
			el("div.panel-head", {}, [
				el("h2", { text: result.rows.length + " row(s)" }),
				el("button.btn.btn-outline.btn-sm", { text: "Download",
					onclick: function () { download(def, columns, result.rows); } })
			]),
			el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
				el("table.tbl", {}, [el("thead", {}, [head]), el("tbody", {}, body)])
			])])
		])]);
	}

	function isNumeric(column) {
		return ["Currency", "Float", "Int", "Percent"].indexOf(column.fieldtype) >= 0;
	}

	function format(column, value) {
		if (value === null || value === undefined || value === "") return "";
		if (column.fieldtype === "Currency") return K.money(value);
		if (column.fieldtype === "Percent") return K.pct(value);
		if (column.fieldtype === "Float") return K.qty(value);
		if (column.fieldtype === "Date") return K.date(value);
		if (column.fieldtype === "Datetime") return K.date(value) + " " + K.time(value);
		if (column.fieldtype === "Check") return value ? "yes" : "";
		return String(value);
	}

	function download(def, columns, rows) {
		var lines = [columns.map(function (c) { return c.label; })];
		rows.forEach(function (row) {
			lines.push(columns.map(function (column) {
				var value = Array.isArray(row) ? row[columns.indexOf(column)]
					: row[column.fieldname];
				return value === null || value === undefined ? "" : value;
			}));
		});

		var csv = lines.map(function (line) {
			return line.map(function (cell) {
				var text = String(cell);
				return /[",\n]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
			}).join(",");
		}).join("\n");

		var link = document.createElement("a");
		link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
		link.download = def.name.replace(/\s+/g, "-").toLowerCase() + ".csv";
		link.click();
		URL.revokeObjectURL(link.href);
	}

	document.addEventListener("DOMContentLoaded", start);
})();
