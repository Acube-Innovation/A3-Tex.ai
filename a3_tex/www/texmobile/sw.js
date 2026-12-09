/* A3-Tex.AI floor app: the service worker.
 *
 * Served from /texmobile/ so its scope is the floor app and nothing else.
 * It does two small things and no more. The app's own stylesheets, scripts,
 * fonts and icons come from the cache while a fresh copy is fetched behind
 * them, so a tablet on shop Wi-Fi opens at once. A page that cannot be
 * reached gets a plain "you are offline" card instead of the browser's dinosaur.
 * API calls are never cached: a basket is only ever what the server says it is.
 */
var CACHE = "a3-tex-floor-v1";
var OFFLINE = "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
	+ "<title>Offline</title><body style='font-family:system-ui,sans-serif;background:#eef1f6;"
	+ "display:grid;place-items:center;min-height:100vh;margin:0;color:#0f172a'>"
	+ "<div style='background:#fff;padding:32px;border-radius:14px;max-width:420px;text-align:center;"
	+ "box-shadow:0 8px 30px rgba(15,23,42,.12)'><h1 style='font-size:20px;margin:0 0 8px'>"
	+ "The tablet is offline</h1><p style='color:#64748b;margin:0 0 18px'>Nothing is lost — every "
	+ "basket is kept on the server. Check the shop Wi-Fi and try again.</p>"
	+ "<button onclick='location.reload()' style='background:#f8a619;border:0;border-radius:10px;"
	+ "padding:12px 20px;font-weight:700;font-size:15px'>Try again</button></div>";

self.addEventListener("install", function () { self.skipWaiting(); });

self.addEventListener("activate", function (event) {
	event.waitUntil(caches.keys().then(function (keys) {
		return Promise.all(keys.filter(function (key) {
			return key.indexOf("a3-tex-floor-") === 0 && key !== CACHE;
		}).map(function (key) { return caches.delete(key); }));
	}).then(function () { return self.clients.claim(); }));
});

self.addEventListener("fetch", function (event) {
	var request = event.request;
	if (request.method !== "GET") return;
	var url = new URL(request.url);
	if (url.origin !== self.location.origin) return;

	if (url.pathname.indexOf("/assets/a3_tex/") === 0) {
		event.respondWith(caches.open(CACHE).then(function (cache) {
			return cache.match(request).then(function (hit) {
				var fresh = fetch(request).then(function (response) {
					if (response.ok) cache.put(request, response.clone());
					return response;
				}).catch(function () { return hit; });
				return hit || fresh;
			});
		}));
		return;
	}

	if (request.mode === "navigate" && url.pathname.indexOf("/texmobile") === 0) {
		event.respondWith(fetch(request).catch(function () {
			return new Response(OFFLINE, { headers: { "Content-Type": "text/html; charset=utf-8" } });
		}));
	}
});
