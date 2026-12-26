// Before the first paint, so a dark window does not flash white.
(function () {
  var chosen = null
  try { chosen = localStorage.getItem("bluefold-theme") } catch { /* no storage, no choice */ }
  var dark = chosen ? chosen === "dark" : matchMedia("(prefers-color-scheme: dark)").matches
  document.documentElement.classList.toggle("dark", dark)
})()
