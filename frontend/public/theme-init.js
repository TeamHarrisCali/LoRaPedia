// Apply the saved theme before first paint to avoid a flash. A separate file, so the page's security policy can forbid inline scripts.
try {
  var t = localStorage.getItem("lorapedia-theme") || "dark";
  if (t === "system") t = matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  document.documentElement.dataset.theme = t;
} catch (e) {}
