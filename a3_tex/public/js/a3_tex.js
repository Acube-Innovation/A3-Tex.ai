/* A3-Tex.AI — the one thing every page needs: a way to call the server.
 *
 * The shop pages are standalone documents. There is no `frappe` global, no
 * jQuery and no desk bundle, so this is the whole client runtime: a fetch
 * wrapper that carries the CSRF token and turns a Frappe exception into
 * something the person at the counter can act on.
 */
(function () {
	"use strict";

	var CSRF = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";

	/* Frappe names its exceptions after its own internals. The counter needs to
	 * know what to do next, not which class was raised. Anything not listed
	 * here falls through to the server's own message, which our endpoints write
	 * in plain English (rule 6). */
	var CLASS_MESSAGES = {
		PermissionError: "You are not allowed to do that. Ask your shop manager.",
		AuthenticationError: "Your session has ended. Sign in again.",
		SessionExpired: "Your session has ended. Sign in again.",
		CSRFTokenError: "This page has been open a while. Reload it and try again.",
		DoesNotExistError: "That record is gone — someone may have removed it.",
		TimestampMismatchError: "Somebody else changed this while you had it open. Reload and try again.",
		DuplicateEntryError: "That already exists.",
		LinkExistsError: "Something else is using this, so it cannot be removed.",
		MandatoryError: "Something needed is missing. Check the highlighted boxes.",
		ValidationError: null,
		LinkValidationError: null
	};

	function messageFrom(payload, status) {
		var text = "";

		/* Frappe puts the readable part in _server_messages as JSON-in-JSON. */
		try {
			var server = JSON.parse(payload._server_messages || "[]");
			if (server.length) {
				var first = JSON.parse(server[0]);
				text = strip(first.message || first);
			}
		} catch (e) { /* not a server message; fall through */ }

		if (!text && payload.exception) {
			var name = String(payload.exception).split(":")[0].split(".").pop();
			if (CLASS_MESSAGES[name]) return CLASS_MESSAGES[name];
			var rest = String(payload.exception).split(":").slice(1).join(":").trim();
			text = strip(rest);
		}

		if (!text && payload.message && typeof payload.message === "string") {
			text = strip(payload.message);
		}

		if (!text && status === 403) return CLASS_MESSAGES.PermissionError;
		if (!text && status === 417) return "That did not work. Check what you typed.";
		if (!text && status >= 500) return "The server had a problem. Try again in a moment.";
		return text || "Something went wrong. Try again.";
	}

	function strip(html) {
		var div = document.createElement("div");
		div.innerHTML = String(html == null ? "" : html);
		return (div.textContent || "").trim();
	}

	function call(method, args) {
		return fetch("/api/method/" + method, {
			method: "POST",
			credentials: "same-origin",
			headers: {
				"Content-Type": "application/json",
				"X-Frappe-CSRF-Token": CSRF,
				"Accept": "application/json"
			},
			body: JSON.stringify(args || {})
		}).then(function (response) {
			return response.text().then(function (body) {
				var payload;
				try { payload = JSON.parse(body); } catch (e) { payload = {}; }

				if (!response.ok) {
					var error = new Error(messageFrom(payload, response.status));
					error.status = response.status;
					error.payload = payload;
					if (response.status === 401 || response.status === 403) {
						error.signedOut = /sign in again/i.test(error.message);
					}
					throw error;
				}
				return payload.message;
			});
		});
	}

	/* A GET, for the handful of reads worth caching in the browser's own cache. */
	function get(method, args) {
		var query = new URLSearchParams(args || {}).toString();
		return fetch("/api/method/" + method + (query ? "?" + query : ""), {
			credentials: "same-origin",
			headers: { "Accept": "application/json", "X-Frappe-CSRF-Token": CSRF }
		}).then(function (response) {
			return response.json().then(function (payload) {
				if (!response.ok) throw new Error(messageFrom(payload, response.status));
				return payload.message;
			});
		});
	}

	window.A3 = {
		call: call,
		get: get,
		csrf: CSRF,
		strip: strip
	};
})();
