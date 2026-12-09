/* A3-Tex.AI — /texmobile/branch. Which shop are you in today?
 *
 * The shops were drawn by the page from `api/floor.shops`; this only sends the
 * tap back to `choose_branch`, which checks it, and moves on.
 */
(function () {
	"use strict";

	function greet() {
		var h = new Date().getHours();
		var word = h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
		var node = document.querySelector("[data-greet]");
		if (node) node.textContent = word + ", " + node.dataset.greet;
	}

	document.addEventListener("DOMContentLoaded", function () {
		greet();
		K.$$(".tm-shop").forEach(function (button) {
			button.addEventListener("click", function () {
				K.$$(".tm-shop").forEach(function (b) { b.classList.add("is-busy"); });
				A3.call("a3_tex.api.floor.choose_branch", { branch: button.dataset.branch })
					.then(function (result) { window.location.href = result.next || "/texmobile/home"; })
					.catch(function (error) {
						K.$$(".tm-shop").forEach(function (b) { b.classList.remove("is-busy"); });
						TM.fail(error);
					});
			});
		});
	});
})();
