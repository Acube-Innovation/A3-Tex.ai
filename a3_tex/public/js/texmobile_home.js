/* A3-Tex.AI — /texmobile/home. The floor: today's customers, and a new one.
 *
 * "New customer" is the whole job in one button: a mobile number (a returning
 * customer is recognised from it), a name, and straight into their basket.
 * Everything else here is for finding somebody you started earlier.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var boot = null;
	var state = { view: "active", mine: 1, query: "", day: "", page: 1 };

	/* ---------------------------------------------------------------- boot */
	function start() {
		A3.call("a3_tex.api.floor.bootstrap").then(function (data) {
			boot = data;
			TM.setColours(data.masters.colours);
			refresh();
		}).catch(TM.fail);
	}

	function refresh() { today(); list(); }

	function clock() {
		var now = new Date();
		$("#clock").textContent = (boot ? boot.branch + " · " : "")
			+ now.toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })
			+ " · " + now.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: true });
	}

	/* ------------------------------------------------------------- figures */
	function today() {
		A3.call("a3_tex.api.floor.today").then(function (data) {
			var mine = data.mine;
			K.fill($("#kpis"), [
				tile("My customers today", mine.served,
					mine.open ? mine.open + " still with you" : "Nobody waiting on you"),
				tile("Billed", mine.billed, mine.lost ? mine.lost + " didn't buy" : "None lost today",
					mine.billed ? "is-ok" : null),
				tile("Conversion", mine.conversion + "%", "Shop: " + data.shop.conversion + "%",
					mine.conversion >= data.shop.conversion && mine.served ? "is-ok" : null),
				tile("Sold today", K.money(mine.value, { decimals: 0 }),
					"Shop: " + K.money(data.shop.value, { decimals: 0 }), "is-accent"),
				tile("On the floor now", data.waiting, "Whole shop, not yet billed",
					data.waiting ? "is-warn" : null)
			]);
			drawBoard(data.board);
		}).catch(TM.fail);
	}

	function tile(label, value, foot, cls) {
		return el("div.ctile" + (cls ? "." + cls : ""), {}, [
			el("div.label", { text: label }),
			el("div.value", { text: String(value) }),
			foot ? el("div.foot", { text: foot }) : null
		].filter(Boolean));
	}

	function drawBoard(rows) {
		if (!rows.length) {
			K.fill($("#board"), [el("div.empty", {}, [
				el("p", { text: "Nobody has served a customer yet today. Be the first." })])]);
			return;
		}
		K.fill($("#board"), rows.map(function (row, i) {
			return el("div.row" + (row.is_me ? ".is-me" : ""), {}, [
				el("span.rank", { text: String(i + 1) }),
				el("div", {}, [
					el("div.nm", { text: row.name + (row.is_me ? " (you)" : "") }),
					el("div.sub", { text: row.served + " served · " + row.billed + " billed · "
						+ row.conversion + "%" })
				]),
				el("div.val", {}, [K.money(row.value, { decimals: 0 }),
					el("small", { text: row.open ? row.open + " on the floor" : "" })])
			]);
		}));
	}

	/* ---------------------------------------------------------------- list */
	function list() {
		A3.call("a3_tex.api.floor.list_sessions", state).then(function (data) {
			if (state.view === "active") $("#n-active").textContent = data.total;
			drawCards(data);
		}).catch(TM.fail);
	}

	var EMPTY = {
		active: ["Nobody on the floor right now", "Tap New customer when someone walks in."],
		billed: ["Nothing billed yet", "Billed customers appear here once the counter rings them up."],
		lost: ["Nobody left without buying", "When a customer leaves, close their session with the reason."],
		all: ["No customers found", "Try another name, number or day."]
	};

	function drawCards(data) {
		var host = $("#cards");
		if (!data.rows.length) {
			var words = state.query ? ["No match for “" + state.query + "”", "Try the mobile number or the token."]
				: EMPTY[state.view];
			K.fill(host, [el("div.empty", {}, [el("h3", { text: words[0] }), el("p", { text: words[1] })])]);
			K.clear($("#pager"));
			return;
		}

		K.fill(host, data.rows.map(card));
		var pager = K.pager(data, function (page) { state.page = page; list(); });
		K.fill($("#pager"), pager ? [pager] : []);
	}

	var CLS = { "Sent to Counter": "is-sent", "At Counter": "is-counter", "Billed": "is-billed",
	            "Cancelled": "is-lost" };

	function card(row) {
		var foot;
		if (row.status === "Billed") {
			foot = [el("span", { text: row.sales_invoice || "Billed" }),
				el("span.amt", { text: K.money(row.billed_amount) })];
		} else if (row.status === "Cancelled") {
			foot = [el("span", { text: row.cancel_reason || "Didn't buy" }),
				el("span", { text: row.item_count + " shown" })];
		} else {
			foot = [el("span", { text: row.item_count
					? K.qty(row.item_count) + (row.item_count === 1 ? " item picked" : " items picked")
					: "Nothing picked yet" }),
				el("span.amt", { text: K.money(row.estimated_total) })];
		}

		var who = null;
		if (row.status === "At Counter") {
			who = el("div.tm-card-who", {}, [K.glyph("bag"),
				(row.picked_by_name || "Cashier") + " has them at " + (row.counter_code || "the counter")]);
		} else if (!row.is_mine) {
			who = el("div.tm-card-who", {}, [K.glyph("user"), "with " + (row.salesperson_name || "—")]);
		}

		return el("a.tm-card." + (CLS[row.status] || "is-open"), {
			href: "/texmobile/session?name=" + encodeURIComponent(row.name)
		}, [
			el("div.tm-card-top", {}, [TM.token(row.token), TM.statusChip(row.status),
				el("span.since", { text: TM.ago(row.opened_at) })]),
			el("div.tm-card-name", { text: row.customer_name }),
			el("div.tm-card-mo", { text: TM.mobile(row.mobile_no) + (row.returning ? " · returning" : "") }),
			who,
			el("div.tm-card-foot", {}, foot)
		].filter(Boolean));
	}

	/* -------------------------------------------------------- new customer */
	var LOOKING_FOR = ["Saree", "Churidar", "Kurta", "Shirt", "Shirting", "Suiting", "Dhoti",
	                   "Kids", "Bridal", "Home linen"];

	function newCustomer() {
		var phone = el("input.tm-phone", { type: "tel", inputmode: "numeric", autocomplete: "off",
			maxlength: "14", placeholder: "98470 12345" });
		var name = el("input", { type: "text", autocomplete: "off", autocapitalize: "words",
			placeholder: "Customer's name" });
		var notes = el("textarea", { rows: 2, placeholder: "Anything the counter should know (optional)" });
		var known = el("div");
		var picked = [];
		var asked = "";

		var chips = el("div.tm-chips", {}, LOOKING_FOR.map(function (word) {
			var chip = el("button.tm-chip", { type: "button", text: word });
			chip.addEventListener("click", function () {
				var at = picked.indexOf(word);
				if (at >= 0) picked.splice(at, 1); else picked.push(word);
				chip.classList.toggle("is-on", at < 0);
			});
			return chip;
		}));

		function digits() { return phone.value.replace(/\D/g, "").slice(-10); }

		var lookup = K.debounce(function () {
			var number = digits();
			if (number.length < 10) { K.clear(known); asked = ""; return; }
			if (number === asked) return;
			asked = number;
			A3.call("a3_tex.api.floor.recognise", { mobile_no: number }).then(function (who) {
				if (!who) { K.fill(known, []); return; }
				if (who.customer) {
					if (!name.value.trim()) name.value = who.customer_name;
					var bits = [];
					bits.push(who.visits ? who.visits + (who.visits === 1 ? " visit" : " visits") + " here" : "No bills here yet");
					if (who.spent) bits.push(K.money(who.spent, { decimals: 0 }) + " spent");
					if (who.last_visit) bits.push("last on " + K.date(who.last_visit));
					K.fill(known, [el("div.tm-known", {}, [K.glyph("star"), el("div", {}, [
						el("strong", { text: "Welcome back, " + who.customer_name }),
						el("p", { text: bits.join(" · ") }),
						who.last_items && who.last_items.length
							? el("p", { text: "Last bought: " + who.last_items.join(", ") }) : null
					].filter(Boolean))])]);
				} else {
					K.fill(known, [el("div.tm-known.is-floor", {}, [K.glyph("clock"), el("div", {}, [
						el("strong", { text: "Seen on the floor before" }),
						el("p", { text: who.floor_visits + " earlier visit(s), nothing bought yet." })
					])])]);
				}
			}).catch(function () { /* recognition is a courtesy, not a gate */ });
		}, 250);
		phone.addEventListener("input", lookup);

		var go = el("button.btn.btn-primary.btn-lg", { type: "button", text: "Start picking" });

		function submit(anyway) {
			var payload = {
				customer_name: name.value,
				mobile_no: digits(),
				notes: [picked.length ? "Looking for: " + picked.join(", ") : "", notes.value.trim()]
					.filter(Boolean).join("\n"),
				anyway: anyway ? 1 : 0
			};
			go.disabled = true;
			A3.call("a3_tex.api.floor.start", { payload: payload }).then(function (result) {
				if (result.existing) {
					go.disabled = false;
					offerExisting(result.existing, function () { submit(true); });
					return;
				}
				window.location.href = "/texmobile/session?name=" + encodeURIComponent(result.session.name);
			}).catch(function (error) { go.disabled = false; TM.fail(error); });
		}
		go.addEventListener("click", function () { submit(false); });
		[phone, name].forEach(function (input) {
			input.addEventListener("keydown", function (event) {
				if (event.key === "Enter") { event.preventDefault(); (input === phone ? name : go).focus(); }
			});
		});

		var box = K.modal({
			title: "New customer",
			body: [
				el("div.field", {}, [el("label", { text: "Mobile number" }), phone]),
				known,
				el("div.field", {}, [el("label", { text: "Name" }), name]),
				el("div.field", {}, [el("label", { text: "Looking for" }), chips]),
				el("div.field", {}, [el("label", { text: "Note" }), notes])
			],
			foot: [el("button.btn.btn-outline", { text: "Cancel", onclick: function () { box.close(); } }), go]
		});
		phone.focus();
	}

	function offerExisting(row, anyway) {
		var box = K.modal({
			title: "Already on the floor",
			body: [
				el("p", { text: "This number already has a basket open — #" + row.token + " with "
					+ (row.salesperson_name || "another salesperson") + ", " + row.item_count
					+ " line(s), started " + TM.ago(row.opened_at) + "." }),
				el("div.tm-choice", {}, [
					el("a.btn.btn-primary.btn-lg", { href: "/texmobile/session?name=" + encodeURIComponent(row.name) },
						[K.glyph("next"), "Carry on with #" + row.token]),
					el("button.btn.btn-outline.btn-lg", { type: "button",
						onclick: function () { box.close(); anyway(); } },
						[K.glyph("plus"), "Start a separate basket anyway"])
				])
			]
		});
	}

	/* ---------------------------------------------------------------- scan */
	/* One scan from here: a customer's QR opens their basket; a tag opens the
	 * price check on it. */
	function scanAny() {
		TM.scanOnce("Scan a tag or a customer's QR", function (code) {
			return A3.call("a3_tex.api.floor.lookup", { code: code }).then(function (found) {
				if (!found) { K.toast("Nothing in this shop for " + code + ".", "bad"); return false; }
				if (found.kind === "session") {
					window.location.href = "/texmobile/session?name=" + encodeURIComponent(found.name);
				} else {
					window.location.href = "/texmobile/lookup?code=" + encodeURIComponent(code);
				}
				return true;
			}).catch(function (error) { TM.fail(error); return false; });
		});
	}

	/* ---------------------------------------------------------------- wire */
	document.addEventListener("DOMContentLoaded", function () {
		start();
		clock();
		setInterval(clock, 30000);
		TM.every(refresh, 30000);

		$("#new-customer").addEventListener("click", newCustomer);
		$("#scan-any").addEventListener("click", scanAny);

		K.$$("#views button").forEach(function (button) {
			button.addEventListener("click", function () {
				K.$$("#views button").forEach(function (b) { b.classList.toggle("is-on", b === button); });
				state.view = button.dataset.view;
				state.page = 1;
				var dated = state.view !== "active";
				$("#day").hidden = !dated;
				if (dated && !$("#day").value) $("#day").value = new Date().toISOString().slice(0, 10);
				state.day = dated ? $("#day").value : "";
				list();
			});
		});

		K.$$("#scope button").forEach(function (button) {
			button.addEventListener("click", function () {
				K.$$("#scope button").forEach(function (b) { b.classList.toggle("is-on", b === button); });
				state.mine = Number(button.dataset.mine);
				state.page = 1;
				list();
			});
		});

		$("#find").addEventListener("input", K.debounce(function (event) {
			state.query = event.target.value.trim();
			state.page = 1;
			list();
		}, 250));

		$("#day").addEventListener("change", function (event) {
			state.day = event.target.value;
			state.page = 1;
			list();
		});

		/* A Bluetooth scanner works from here too: a QR opens the basket. */
		TM.onWedge(function (code) {
			A3.call("a3_tex.api.floor.lookup", { code: code }).then(function (found) {
				if (found && found.kind === "session") {
					window.location.href = "/texmobile/session?name=" + encodeURIComponent(found.name);
				} else if (found) {
					window.location.href = "/texmobile/lookup?code=" + encodeURIComponent(code);
				} else { TM.feedback(false); K.toast("Nothing in this shop for " + code + ".", "bad"); }
			}).catch(TM.fail);
		});
	});
})();
