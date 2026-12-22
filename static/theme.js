/* Sets light/dark before the page paints (no flash). Order: ?theme=dark|light in the URL (kept for this tab) > the user's own toggle > the device setting. */
(function () {
  var t = null;
  try {
    var m = /[?&]theme=(dark|light)(?:&|#|$)/.exec(location.search);
    if (m) { t = m[1]; sessionStorage.setItem("ar_theme_forced", t); } else { t = sessionStorage.getItem("ar_theme_forced"); }
  } catch (e) { /* storage blocked */ }
  if (t !== "dark" && t !== "light") { try { t = localStorage.getItem("ar_theme"); } catch (e) { t = null; } }
  if (t !== "dark" && t !== "light") t = (window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", t);
})();
