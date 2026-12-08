// Apply the saved theme and the host's last brand before the first paint (no flash of other colors).
// Same keys as src/lib/theme.tsx and src/lib/brand.tsx. A file, not an inline script in index.html, so the content
// security policy can stay `script-src 'self'` (deploy/nginx/security-headers.inc.template); loaded as a classic
// script in <head>, so it runs before the page is drawn.
try {
  const theme = localStorage.getItem("theme");
  if (theme === "light" || theme === "dark") document.documentElement.setAttribute("data-theme", theme);
  const brand = JSON.parse(localStorage.getItem("brand") || "null");
  if (brand) {
    for (const [prop, value] of Object.entries(brand.palette || {}))
      if (prop.startsWith("--brand-")) document.documentElement.style.setProperty(prop, value);
    const topbar = (brand.palette || {})["--brand-topbar-bg"];
    if (topbar) document.querySelector('meta[name="theme-color"]')?.setAttribute("content", topbar);
    if (brand.name) document.title = brand.name;
  }
} catch {}
