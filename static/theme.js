/* Sets light/dark before the page paints (no flash). Order: ?theme=dark|light in the URL (kept for this tab) > the user's own toggle > light. The device setting is NOT used: the old AI Boardroom was always light and the page should not turn dark just because the browser is. */
(function () {
  var t = null;
  try {
    var m = /[?&]theme=(dark|light)(?:&|#|$)/.exec(location.search);
    if (m) { t = m[1]; sessionStorage.setItem("ar_theme_forced", t); } else { t = sessionStorage.getItem("ar_theme_forced"); }
  } catch (e) { /* storage blocked */ }
  if (t !== "dark" && t !== "light") { try { t = localStorage.getItem("ar_theme"); } catch (e) { t = null; } }
  if (t !== "dark" && t !== "light") t = "light";
  document.documentElement.setAttribute("data-theme", t);
})();
