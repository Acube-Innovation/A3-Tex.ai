/* A3-Tex.AI — /tex/settings. The shop's own rules, and its tills. */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var boot = null;
	var edited = {};

	function start() {
		A3.call("a3_tex.api.settings.get_settings").then(function (data) {
			boot = data;
			edited = {};
			draw();
		}).catch(K.fail);
	}

	function draw() {
		$("#sub").textContent = boot.can_edit
			? "How this shop works" : "How this shop works — a manager can change these";

		K.fill($("#main"), [shop()].concat(
			boot.groups.map(group)).concat([tills()]));

		K.fill($("#actions"), boot.can_edit ? [
			el("button.btn.btn-primary", { id: "save", text: "Save changes",
				disabled: true, onclick: save })
		] : []);
	}

	function shop() {
		var s = boot.shop;
		return el("section.panel", {}, [
			el("div.panel-head", {}, [el("h2", { text: s.branch || boot.branch })]),
			el("div.panel-body", {}, [
				el("div.tbl-wrap", {}, [el("table.tbl", {}, [el("tbody", {}, [
					row("Code", s.code), row("Company", s.company),
					row("Address", s.address), row("GSTIN", s.gstin),
					row("Phone", s.phone), row("Selling shelf", s.selling_shelf),
					row("Damaged shelf", s.damaged_shelf),
					row("Price list", s.price_list),
					row("Hours", s.opens && s.closes ? s.opens + " – " + s.closes : null)
				].filter(Boolean))])])
			])
		]);
	}

	function row(label, value) {
		if (!value) return null;
		return el("tr", {}, [
			el("td", {}, [el("strong", { text: label })]),
			el("td", { text: String(value) })
		]);
	}

	function group(spec) {
		return el("section.panel", {}, [
			el("div.panel-head", {}, [el("h2", { text: spec.label })]),
			el("div.panel-body", {}, [
				el("div.field-row", {}, spec.fields.map(field))
			])
		]);
	}

	function field(name) {
		var spec = boot.fields[name];
		if (!spec) return el("div");

		var input;
		if (spec.kind === "check") {
			input = el("input", { type: "checkbox", checked: !!spec.value });
			input.addEventListener("change", function () {
				mark(name, input.checked ? 1 : 0);
			});
		} else if (spec.options) {
			input = el("select", {}, spec.options.map(function (option) {
				return el("option", { value: option, text: option,
					selected: option === spec.value });
			}));
			input.addEventListener("change", function () { mark(name, input.value); });
		} else {
			input = el("input", { type: "number", step: spec.kind === "int" ? "1" : "0.01",
				value: spec.value === null ? "" : spec.value });
			input.addEventListener("input", function () { mark(name, input.value); });
		}
		input.disabled = !boot.can_edit;

		return el("div.field", {}, [
			el("label", { text: spec.label }),
			input,
			spec.help ? el("div.hint", { text: spec.help }) : null
		].filter(Boolean));
	}

	function mark(name, value) {
		edited[name] = value;
		var button = $("#save");
		if (button) button.disabled = false;
	}

	function save(event) {
		var button = event.currentTarget;
		button.disabled = true;
		A3.call("a3_tex.api.settings.save_settings", { payload: edited })
			.then(function (result) {
				K.toast(result.changed.length
					? result.changed.length + " setting(s) changed."
					: "Nothing changed.", "ok");
				start();
			}).catch(function (error) { button.disabled = false; K.fail(error); });
	}

	function tills() {
		return el("section.panel", {}, [
			el("div.panel-head", {}, [
				el("div", {}, [
					el("h2", { text: "Tills" }),
					el("div.sub", { text: "The counters in this shop, and who may stand "
						+ "at each." })
				]),
				boot.can_edit
					? el("button.btn.btn-primary.btn-sm", {
						type: "button", text: "+ Add a till", onclick: newCounter })
					: null
			].filter(Boolean)),
			el("div.panel-body.flush", {}, [el("div.tbl-wrap", {}, [
				el("table.tbl", {}, [
					el("thead", {}, [el("tr", {}, [
						el("th", { text: "Counter" }), el("th", { text: "Code" }),
						el("th", { text: "Shelf" }), el("th", { text: "Who may use it" }),
						el("th", { text: "State" }), el("th", {})
					])]),
					el("tbody", {}, boot.counters.map(function (counter) {
						return el("tr", {}, [
							el("td", {}, [el("span.mono", { text: counter.name })]),
							el("td", {}, [el("strong", { text: counter.code || "—" })]),
							el("td", { text: counter.warehouse }),
							el("td", { text: counter.users.length
								? counter.users.join(", ") : "anyone in this shop" }),
							el("td", {}, [
								counter.open_now
									? el("span.chip.chip-ok", { text: "open now" })
									: el("span.chip" + (counter.disabled ? ".chip-bad" : ""),
										{ text: counter.disabled ? "switched off" : "closed" })
							]),
							el("td", {}, [boot.can_edit
								? el("button.btn.btn-quiet.btn-sm", { text: "Edit",
									onclick: function () { editCounter(counter); } })
								: null].filter(Boolean))
						]);
					}))
				])
			])])
		]);
	}

	/* Adding a till asks only what a manager actually decides. The shelf, the
	 * price list, the company and the payment accounts come from the shop it
	 * belongs to — a manager should not have to know an account name to put
	 * another counter on their own floor. */
	function newCounter() {
		var code = el("input", { type: "text", maxlength: "6", autofocus: true,
			placeholder: "C3" });
		var ceiling = el("input", { type: "number", step: "100", min: "0", value: 40000 });
		var shelves = boot.shelves || [];
		var shelf = el("select", {}, shelves.map(function (name) {
			return el("option", { value: name, text: name,
				selected: name === (boot.shop || {}).selling_shelf });
		}));
		var list = el("div");
		var chosen = [];

		A3.call("a3_tex.api.settings.staff").then(function (people) {
			K.fill(list, people.map(function (person) {
				var box = el("input", { type: "checkbox" });
				box.addEventListener("change", function () {
					if (box.checked) chosen.push(person.user_id);
					else chosen.splice(chosen.indexOf(person.user_id), 1);
				});
				return el("div.field", {}, [
					el("label", { text: person.employee_name }), box]);
			}));
		}).catch(K.fail);

		var box = K.modal({
			title: "Add a till",
			body: [
				el("p.hint", { text: "It will sell from this shop's shelf, price at this "
					+ "shop's list, and take money the same ways the other tills do." }),
				el("div.field-row", {}, [
					el("div.field", {}, [
						el("label", { text: "Code" }), code,
						el("div.hint", { text: "What staff call it — C3." })
					]),
					el("div.field", {}, [
						el("label", { text: "Warn above cash of" }), ceiling])
				]),
				shelves.length > 1
					? el("div.field", {}, [el("label", { text: "Sells from" }), shelf])
					: null,
				el("div.field", {}, [el("label", { text: "Who may use it" }),
					el("div.hint", { text: "Nobody ticked means anyone in this shop." })]),
				list
			].filter(Boolean),
			foot: [
				el("button.btn.btn-outline", { text: "Cancel",
					onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Add the till",
					onclick: function (event) {
						var button = event.currentTarget;
						button.disabled = true;
						A3.call("a3_tex.api.settings.create_counter", {
							payload: {
								code: code.value,
								warehouse: shelves.length > 1 ? shelf.value : null,
								drawer_ceiling: Number(ceiling.value || 0),
								users: chosen
							}
						}).then(function (made) {
							box.close();
							K.toast(made.counter + " is ready. Open a shift on it from "
								+ "Counter.", "ok");
							start();
						}).catch(function (error) {
							button.disabled = false;
							K.fail(error);
						});
					}
				})
			]
		});
	}

	function editCounter(counter) {
		var code = el("input", { type: "text", value: counter.code || "", maxlength: "6" });
		var ceiling = el("input", { type: "number", step: "100", min: "0",
			value: counter.drawer_ceiling || 0 });
		var off = el("input", { type: "checkbox", checked: !!counter.disabled });
		var list = el("div");
		var chosen = counter.users.slice();

		A3.call("a3_tex.api.settings.staff").then(function (people) {
			K.fill(list, people.map(function (person) {
				var box = el("input", { type: "checkbox",
					checked: chosen.indexOf(person.user_id) >= 0 });
				box.addEventListener("change", function () {
					if (box.checked) chosen.push(person.user_id);
					else chosen.splice(chosen.indexOf(person.user_id), 1);
				});
				return el("div.field", {}, [
					el("label", { text: person.employee_name }), box]);
			}));
		});

		var box = K.modal({
			title: "Counter " + counter.name,
			body: [
				counter.open_now ? el("div.line-hint", {
					text: "A till is open on this counter. Close it before changing anything."
				}) : null,
				el("div.field-row", {}, [
					el("div.field", {}, [el("label", { text: "Code" }), code]),
					el("div.field", {}, [el("label", { text: "Warn above cash of" }), ceiling])
				]),
				el("div.field", {}, [el("label", { text: "Switched off" }), off]),
				el("div.field", {}, [el("label", { text: "Who may use it" }),
					el("div.hint", { text: "Nobody ticked means anyone in this shop." })]),
				list
			].filter(Boolean),
			foot: [
				el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }),
				el("button.btn.btn-primary", {
					text: "Save", disabled: counter.open_now,
					onclick: function (event) {
						event.currentTarget.disabled = true;
						A3.call("a3_tex.api.settings.save_counter", {
							payload: {
								counter: counter.name, code: code.value,
								disabled: off.checked ? 1 : 0,
								drawer_ceiling: Number(ceiling.value || 0),
								users: chosen
							}
						}).then(function () {
							box.close(); K.toast("Saved.", "ok"); start();
						}).catch(function (error) {
							event.currentTarget.disabled = false; K.fail(error);
						});
					}
				})
			]
		});
	}

	document.addEventListener("DOMContentLoaded", start);
})();
