/* A3-Tex.AI — the floor app's own runtime (/texmobile).
 *
 * Sits on top of a3_tex.js (the server call) and a3_kit.js (the DOM kit) and
 * adds what a tablet on the shop floor needs and a counter does not:
 *
 *   TM.Scanner   the camera as a barcode and QR reader. The browser's own
 *                BarcodeDetector where it has one (Chrome on Android); the
 *                vendored ZXing decoder everywhere else (iPads, desktop).
 *   TM.feedback  a beep and a buzz, because a salesperson is looking at the
 *                tag, not at the screen, when the scan lands.
 *   TM.fail      K.fail, plus: a session with no shop chosen goes to the picker.
 *   TM.every     polling that pauses while the tablet is asleep in a pocket.
 */
(function () {
	"use strict";

	var el = K.el, $ = K.$;
	var SHOP = "/texmobile/branch";
	var VERSION = (document.querySelector('link[href*="texmobile.css"]') || {}).href || "";
	VERSION = (VERSION.split("v=")[1] || "1");

	/* ------------------------------------------------------------- errors */
	function fail(error) {
		var type = error && error.payload && error.payload.exc_type;
		if (type === "ShopNotChosen") {
			K.toast("Choose the shop you are working in first.", "bad");
			setTimeout(function () { window.location.href = SHOP; }, 700);
			return;
		}
		K.fail(error);
	}

	/* -------------------------------------------------------- the floor's words */
	var STATUS = {
		"Open": { label: "On the floor", cls: "st-open" },
		"Sent to Counter": { label: "Sent to counter", cls: "st-sent" },
		"At Counter": { label: "At the counter", cls: "st-counter" },
		"Billed": { label: "Billed", cls: "st-billed" },
		"Cancelled": { label: "Didn't buy", cls: "st-lost" }
	};

	function statusChip(status) {
		var s = STATUS[status] || { label: status, cls: "" };
		return el("span.chip." + s.cls, { text: s.label });
	}

	function token(n) { return el("span.tm-token", { text: "#" + (n || "?") }); }

	/* "3 min ago", "just now" — never "just now ago". */
	function ago(value) {
		var said = K.since(value);
		return !said || said === "just now" ? (said || "") : said + " ago";
	}

	function initials(name) {
		var parts = String(name || "").split(/\s+/).filter(Boolean);
		return parts.slice(0, 2).map(function (p) { return p.charAt(0).toUpperCase(); }).join("") || "?";
	}

	/* The same colour chips the counter draws, so a bag matches either screen. */
	var colours = [];
	function setColours(list) { colours = list || []; }

	function inkOn(hex) {
		var n = parseInt(String(hex).slice(1), 16);
		var c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map(function (v) {
			v /= 255;
			return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
		});
		return (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) > 0.45 ? "#1c1c1c" : "#ffffff";
	}

	function marks(line) {
		var out = [];
		if (line.size) out.push(el("span.chip.chip-size", { text: line.size }));
		if (line.colour) {
			var found = colours.filter(function (c) { return c.value === line.colour; })[0];
			var chip = el("span.chip.chip-shade", { text: line.colour });
			if (found && found.swatch) {
				chip.style.background = found.swatch;
				chip.style.color = inkOn(found.swatch);
			}
			out.push(chip);
		}
		if (line.batch_no) out.push(el("span.chip", { text: "Lot " + line.batch_no }));
		return out;
	}

	function thumb(src, name) {
		if (src) return el("img.tm-thumb", { src: src, alt: "", loading: "lazy" });
		return el("div.tm-thumb", { text: initials(name) });
	}

	function mobile(number) {
		var d = String(number || "").replace(/\D/g, "");
		return d.length === 10 ? d.slice(0, 5) + " " + d.slice(5) : (number || "");
	}

	/* ------------------------------------------------------------ feedback */
	var audio = null;
	function tone(freq, length, volume) {
		try {
			audio = audio || new (window.AudioContext || window.webkitAudioContext)();
			var osc = audio.createOscillator();
			var gain = audio.createGain();
			var t = audio.currentTime;
			osc.type = "sine";
			osc.frequency.value = freq;
			gain.gain.setValueAtTime(0.0001, t);
			gain.gain.exponentialRampToValueAtTime(volume || 0.22, t + 0.01);
			gain.gain.exponentialRampToValueAtTime(0.0001, t + length);
			osc.connect(gain); gain.connect(audio.destination);
			osc.start(t); osc.stop(t + length + 0.02);
		} catch (e) { /* no sound on this device; the screen still says it */ }
	}

	function feedback(ok) {
		if (ok) tone(1760, 0.11); else { tone(220, 0.28, 0.3); }
		try { if (navigator.vibrate) navigator.vibrate(ok ? 35 : [90, 60, 90]); } catch (e) { /* fine */ }
	}

	/* ------------------------------------------------------------ polling */
	function every(fn, ms) {
		var timer = null;
		function tick() {
			if (document.visibilityState === "visible" && !document.querySelector(".modal-back")) fn();
			timer = setTimeout(tick, ms);
		}
		timer = setTimeout(tick, ms);
		document.addEventListener("visibilitychange", function () {
			if (document.visibilityState === "visible") fn();
		});
		return function stop() { clearTimeout(timer); };
	}

	/* A Bluetooth scanner paired with the tablet is a keyboard that types fast
	 * and ends with Enter. Typing into a box is left to the box. */
	function onWedge(handler) {
		var buffer = "", last = 0;
		document.addEventListener("keydown", function (event) {
			var target = event.target;
			if (target && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName)) return;
			var now = Date.now();
			if (now - last > 45) buffer = "";
			last = now;
			if (event.key === "Enter") {
				if (buffer.length >= 3) { event.preventDefault(); handler(buffer); }
				buffer = "";
				return;
			}
			if (event.key && event.key.length === 1) buffer += event.key;
		});
	}

	/* ------------------------------------------------------------ the camera */
	var WANTED = ["qr_code", "code_128", "code_39", "code_93", "ean_13", "ean_8", "upc_a", "upc_e",
	              "itf", "codabar", "data_matrix"];
	var zxingLoading = null;

	function loadZxing() {
		if (window.ZXing) return Promise.resolve(window.ZXing);
		if (zxingLoading) return zxingLoading;
		zxingLoading = new Promise(function (resolve, reject) {
			var script = document.createElement("script");
			script.src = "/assets/a3_tex/js/vendor/zxing.min.js?v=" + VERSION;
			script.onload = function () { resolve(window.ZXing); };
			script.onerror = function () { zxingLoading = null; reject(new Error("The barcode reader did not load.")); };
			document.head.appendChild(script);
		});
		return zxingLoading;
	}

	/* One `detect(source)` whichever engine is underneath; resolves to text or null. */
	function makeDetector() {
		if ("BarcodeDetector" in window && window.BarcodeDetector.getSupportedFormats) {
			return window.BarcodeDetector.getSupportedFormats().then(function (formats) {
				var use = WANTED.filter(function (f) { return formats.indexOf(f) >= 0; });
				if (!use.length) return zxingDetector();
				var detector = new window.BarcodeDetector({ formats: use });
				return {
					engine: "built-in",
					detect: function (source) {
						return detector.detect(source).then(function (found) {
							return found && found.length ? found[0].rawValue : null;
						}).catch(function () { return null; });
					}
				};
			}).catch(zxingDetector);
		}
		return zxingDetector();
	}

	function zxingDetector() {
		return loadZxing().then(function (Z) {
			var hints = new Map();
			var F = Z.BarcodeFormat;
			hints.set(Z.DecodeHintType.POSSIBLE_FORMATS, [F.QR_CODE, F.CODE_128, F.CODE_39, F.CODE_93,
				F.EAN_13, F.EAN_8, F.UPC_A, F.UPC_E, F.ITF, F.CODABAR, F.DATA_MATRIX]);
			hints.set(Z.DecodeHintType.TRY_HARDER, true);
			var reader = new Z.MultiFormatReader();
			reader.setHints(hints);
			var canvas = document.createElement("canvas");
			var ctx = canvas.getContext("2d", { willReadFrequently: true });

			return {
				engine: "zxing",
				detect: function (source) {
					var w = source.videoWidth || source.naturalWidth || source.width;
					var h = source.videoHeight || source.naturalHeight || source.height;
					if (!w || !h) return Promise.resolve(null);
					/* Big enough to read a hang tag across the frame, small enough
					 * to decode several times a second on a budget tablet. */
					var scale = Math.min(1, 1024 / Math.max(w, h));
					canvas.width = Math.round(w * scale);
					canvas.height = Math.round(h * scale);
					ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
					try {
						var luminance = new Z.HTMLCanvasElementLuminanceSource(canvas);
						var bitmap = new Z.BinaryBitmap(new Z.HybridBinarizer(luminance));
						return Promise.resolve(reader.decodeWithState(bitmap).getText());
					} catch (e) {
						return Promise.resolve(null);
					} finally {
						try { reader.reset(); } catch (e2) { /* nothing held */ }
					}
				}
			};
		});
	}

	function canUseCamera() {
		return !!(window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
	}

	/* Scanner(host, { onCode(code) -> Promise<bool>, continuous, auto, hint })
	 *
	 * `onCode` answers whether the code meant something, so the beep can say
	 * yes or no. The same code is ignored for a couple of seconds after it is
	 * read — a tag held still in front of the camera is one scan, not twenty. */
	function Scanner(host, options) {
		this.host = host;
		this.options = options || {};
		this.continuous = this.options.continuous !== false;
		this.running = false;
		this.busy = false;
		this.paused = false;
		this.stream = null;
		this.track = null;
		this.torch = false;
		this.devices = [];
		this.deviceIndex = -1;
		this.last = { code: null, at: 0 };
		this.wake = null;
		this.idle();

		var self = this;
		document.addEventListener("visibilitychange", function () {
			if (document.visibilityState === "hidden" && self.running) self.stop(true);
		});
		if (this.options.auto && canUseCamera()) {
			try { if (localStorage.getItem("tm_camera_on") === "1") this.start(); } catch (e) { /* fine */ }
		}
	}

	Scanner.prototype.idle = function (message) {
		var self = this;
		var parts = [K.glyph("barcode")];
		if (!canUseCamera()) {
			var file = el("input", { type: "file", accept: "image/*", capture: "environment" });
			file.addEventListener("change", function () { self.fromPhoto(file.files && file.files[0]); });
			parts.push(
				el("p", { text: message || "The live camera needs this page opened over https. "
					+ "Until then, take a photo of the tag and it will be read from that." }),
				el("label.btn.btn-accent.btn-lg", {}, [K.glyph("camera"), "Photograph a tag", file]),
				el("p.tm-fine", { text: "A Bluetooth scanner paired with the tablet works too." })
			);
		} else {
			parts.push(
				el("p", { text: message || this.options.hint
					|| "Point the camera at a hang tag — barcode or QR. Keep scanning; each tag goes in." }),
				el("button.btn.btn-accent.btn-lg", { type: "button", onclick: function () { self.start(); } },
					[K.glyph("camera"), "Start the camera"])
			);
		}
		K.fill(this.host, [el("div.tm-scan-idle", {}, parts)]);
	};

	Scanner.prototype.start = function () {
		var self = this;
		if (!canUseCamera()) { this.idle(); return Promise.resolve(); }
		if (this.running) return Promise.resolve();

		var video = el("video", { playsinline: true, muted: true, autoplay: true });
		video.muted = true;
		video.setAttribute("playsinline", "");
		this.video = video;
		this.frame = el("div.tm-scan-frame");
		this.state = el("div.tm-scan-state", { text: "Starting the camera…" });

		var constraints = { audio: false, video: { width: { ideal: 1280 }, height: { ideal: 720 } } };
		var device = this.devices[this.deviceIndex];
		if (device) constraints.video.deviceId = { exact: device.deviceId };
		else constraints.video.facingMode = { ideal: "environment" };

		return navigator.mediaDevices.getUserMedia(constraints).then(function (stream) {
			self.stream = stream;
			self.track = stream.getVideoTracks()[0];
			video.srcObject = stream;
			self.running = true;
			try { localStorage.setItem("tm_camera_on", "1"); } catch (e) { /* fine */ }
			self.drawLive();
			return video.play().catch(function () { /* autoplay is allowed muted */ });
		}).then(function () {
			return navigator.mediaDevices.enumerateDevices().then(function (all) {
				self.devices = all.filter(function (d) { return d.kind === "videoinput"; });
				self.drawTools();
			}).catch(function () { /* one camera it is */ });
		}).then(function () {
			return makeDetector();
		}).then(function (detector) {
			self.detector = detector;
			self.state.textContent = "Scanning…";
			self.keepAwake();
			self.loop();
		}).catch(function (error) {
			self.stop(true);
			var denied = error && (error.name === "NotAllowedError" || error.name === "SecurityError");
			self.idle(denied
				? "The camera was not allowed. Allow it in the browser's site settings, then try again."
				: (error && error.message) || "The camera could not start.");
		});
	};

	Scanner.prototype.drawLive = function () {
		this.tools = el("div.tm-scan-tools");
		K.fill(this.host, [this.video, this.frame, this.state, this.tools]);
		this.drawTools();
	};

	Scanner.prototype.drawTools = function () {
		if (!this.tools) return;
		var self = this;
		var caps = {};
		try { caps = (this.track && this.track.getCapabilities && this.track.getCapabilities()) || {}; } catch (e) { caps = {}; }

		K.fill(this.tools, [
			caps.torch ? el("button" + (this.torch ? ".is-on" : ""), {
				type: "button", onclick: function () { self.toggleTorch(); }
			}, [K.glyph("flash"), "Light"]) : null,
			this.devices.length > 1 ? el("button", {
				type: "button", onclick: function () { self.flip(); }
			}, [K.glyph("flip"), "Switch camera"]) : null,
			el("span.grow"),
			el("button", { type: "button", onclick: function () { self.stop(); } },
				[K.glyph("close"), "Stop"])
		].filter(Boolean));
	};

	Scanner.prototype.toggleTorch = function () {
		var self = this;
		if (!this.track) return;
		this.torch = !this.torch;
		this.track.applyConstraints({ advanced: [{ torch: this.torch }] }).catch(function () {
			self.torch = false;
		}).then(function () { self.drawTools(); });
	};

	Scanner.prototype.flip = function () {
		this.deviceIndex = (this.deviceIndex + 1) % Math.max(this.devices.length, 1);
		this.stop(true);
		this.start();
	};

	Scanner.prototype.keepAwake = function () {
		var self = this;
		try {
			if (navigator.wakeLock) navigator.wakeLock.request("screen").then(function (lock) { self.wake = lock; })
				.catch(function () { /* the screen may dim; scanning still works */ });
		} catch (e) { /* fine */ }
	};

	Scanner.prototype.loop = function () {
		var self = this;
		if (!this.running) return;
		if (this.busy || this.paused || !this.detector || this.video.readyState < 2) {
			setTimeout(function () { self.loop(); }, 160);
			return;
		}
		this.detector.detect(this.video).then(function (code) {
			if (code) self.found(String(code).trim());
		}).finally(function () {
			setTimeout(function () { self.loop(); }, 140);
		});
	};

	/* The same tag is read again only after it has left the frame. A timer alone
	 * is not enough: a salesperson holding a tag still for five seconds would get
	 * three of it. "Seen" keeps moving while the tag stays in view, so it takes a
	 * real move away and back — the way a counter scanner behaves. */
	var AWAY_MS = 1200;

	Scanner.prototype.found = function (code) {
		var self = this;
		var now = Date.now();
		if (!code) return;
		if (code === this.last.code && now - this.last.at < AWAY_MS) { this.last.at = now; return; }
		this.last = { code: code, at: now };
		this.busy = true;
		this.state.textContent = "Read " + code;

		Promise.resolve(this.options.onCode ? this.options.onCode(code) : true).then(function (ok) {
			self.flash(ok !== false);
			feedback(ok !== false);
		}).catch(function () {
			self.flash(false);
			feedback(false);
		}).finally(function () {
			setTimeout(function () {
				self.busy = false;
				self.last.at = Date.now();     /* the wait counts as "still in view" */
				if (self.state) self.state.textContent = "Scanning…";
				if (!self.continuous) self.stop();
			}, 650);
		});
	};

	Scanner.prototype.flash = function (ok) {
		var frame = this.frame;
		if (!frame) return;
		frame.classList.remove("is-hit", "is-miss");
		frame.classList.add(ok ? "is-hit" : "is-miss");
		setTimeout(function () { frame.classList.remove("is-hit", "is-miss"); }, 700);
	};

	/* Paused while a sheet is open. A tag still in view when it closes is the
	 * same tag, not a new scan. */
	Scanner.prototype.pause = function (on) {
		this.paused = !!on;
		if (!on) this.last.at = Date.now();
	};

	Scanner.prototype.stop = function (quiet) {
		this.running = false;
		if (this.stream) this.stream.getTracks().forEach(function (t) { t.stop(); });
		this.stream = null;
		this.track = null;
		this.tools = null;
		if (this.wake) { try { this.wake.release(); } catch (e) { /* fine */ } this.wake = null; }
		if (!quiet) { try { localStorage.setItem("tm_camera_on", "0"); } catch (e) { /* fine */ } }
		this.idle();
	};

	/* Without a live camera (plain http on the shop LAN): read a photograph. */
	Scanner.prototype.fromPhoto = function (file) {
		var self = this;
		if (!file) return;
		var img = new Image();
		img.onload = function () {
			makeDetector().then(function (detector) { return detector.detect(img); }).then(function (code) {
				if (!code) { feedback(false); K.toast("No barcode in that photo. Get closer and try again.", "bad"); return; }
				self.last = { code: null, at: 0 };
				Promise.resolve(self.options.onCode ? self.options.onCode(String(code).trim()) : true)
					.then(function (ok) { feedback(ok !== false); });
			}).catch(fail).finally(function () { URL.revokeObjectURL(img.src); });
		};
		img.src = URL.createObjectURL(file);
	};

	/* A scanner in a dialog, for one read: open a session from its QR, or look
	 * a tag up. Closes itself on the first code that means something. */
	function scanOnce(title, onCode) {
		var host = el("div.tm-scanner");
		var box = K.modal({
			title: title,
			wide: true,
			body: [host],
			onClose: function () { scanner.stop(true); }
		});
		var scanner = new Scanner(host, {
			continuous: false,
			onCode: function (code) {
				return Promise.resolve(onCode(code)).then(function (ok) {
					if (ok !== false) setTimeout(function () { box.close(); }, 300);
					return ok;
				});
			}
		});
		scanner.start();
		return box;
	}

	/* ------------------------------------------------------------- sharing */
	/* The basket on the customer's own phone — what they picked and roughly what
	 * it comes to. A wa.me link opens WhatsApp with the text ready; nothing is
	 * sent until the salesperson presses send. */
	function whatsapp(session, company) {
		var lines = (session.items || []).map(function (line, i) {
			var bits = [line.size, line.colour].filter(Boolean).join(", ");
			return (i + 1) + ". " + line.item_name + (bits ? " (" + bits + ")" : "") + " — "
				+ K.qty(line.qty, line.by_metre ? (line.uom || "m") : "") + " × " + K.money(line.rate);
		});
		var text = "Hello " + session.customer_name.split(" ")[0] + ", thank you for visiting "
			+ (company || "us") + ", " + session.branch + ".\n\nWhat you picked:\n" + lines.join("\n")
			+ "\n\nAbout " + K.money(session.estimated_total) + " before GST."
			+ "\nAt the counter, say token #" + session.token + ".\n— " + (session.salesperson_name || "");
		var number = String(session.mobile_no || "").replace(/\D/g, "");
		if (number.length === 10) number = "91" + number;
		window.open("https://wa.me/" + number + "?text=" + encodeURIComponent(text), "_blank", "noopener");
	}

	/* --------------------------------------------------------------- frame */
	function network() {
		var dot = $("#tm-net");
		var bar = null;
		function show() {
			var off = navigator.onLine === false;
			if (dot) { dot.classList.toggle("is-off", off); dot.title = off ? "Offline" : "Online"; }
			if (off && !bar) {
				bar = el("div.tm-offline", { text: "No connection — changes will not save until the Wi-Fi is back." });
				document.body.appendChild(bar);
			} else if (!off && bar) { bar.remove(); bar = null; }
		}
		window.addEventListener("online", show);
		window.addEventListener("offline", show);
		show();
	}

	/* A message that survives a page change — "Deleted #12" said on the next page. */
	function flash(message, kind) {
		try { sessionStorage.setItem("tm_flash", JSON.stringify({ m: message, k: kind || "ok" })); } catch (e) { /* fine */ }
	}
	function showFlash() {
		try {
			var raw = sessionStorage.getItem("tm_flash");
			if (!raw) return;
			sessionStorage.removeItem("tm_flash");
			var f = JSON.parse(raw);
			K.toast(f.m, f.k);
		} catch (e) { /* fine */ }
	}

	function confirm(options) {
		return new Promise(function (resolve) {
			var done = false;
			var box = K.modal({
				title: options.title,
				body: [el("p", { text: options.text })],
				onClose: function () { if (!done) resolve(false); },
				foot: [
					el("button.btn.btn-outline", { text: options.cancel || "Keep it",
						onclick: function () { box.close(); } }),
					el("button.btn" + (options.danger ? ".btn-danger" : ".btn-primary"), {
						text: options.ok || "Yes",
						onclick: function () { done = true; box.close(); resolve(true); }
					})
				]
			});
		});
	}

	document.addEventListener("DOMContentLoaded", function () {
		network();
		showFlash();
		if ("serviceWorker" in navigator && window.isSecureContext) {
			navigator.serviceWorker.register("/texmobile/sw.js", { scope: "/texmobile/" })
				.catch(function () { /* the app works without it */ });
		}
	});

	window.TM = {
		fail: fail, statusChip: statusChip, STATUS: STATUS, token: token, ago: ago, initials: initials,
		marks: marks, setColours: setColours, thumb: thumb, mobile: mobile,
		feedback: feedback, every: every, onWedge: onWedge,
		Scanner: Scanner, scanOnce: scanOnce, canUseCamera: canUseCamera,
		whatsapp: whatsapp, flash: flash, confirm: confirm
	};
})();
