const A = (window.A = {
  async api(url, opts = {}) {
    const o = { headers: { 'Content-Type': 'application/json', 'X-CSRFToken': window.CSRF }, credentials: 'same-origin', ...opts };
    if (o.body && typeof o.body !== 'string') o.body = JSON.stringify(o.body);
    const r = await fetch(url, o);
    let data = null;
    try { data = await r.json(); } catch (e) { /* non-JSON */ }
    if (!r.ok) throw new Error((data && data.error) || `HTTP ${r.status}`);
    return data;
  },
  inr(n, d = 2) {
    if (n == null || isNaN(n)) return '—';
    return '₹' + Number(n).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d });
  },
  num(n, d = 2) { return n == null || isNaN(n) ? '—' : Number(n).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d }); },
  pct(n, d = 2, sign = true) { return n == null || isNaN(n) ? '—' : (sign && n > 0 ? '+' : '') + Number(n).toFixed(d) + '%'; },
  cls(n) { return n == null ? '' : n >= 0 ? 'up' : 'down'; },
  esc(s) { return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); },
  $(sel, root = document) { return root.querySelector(sel); },
  $$(sel, root = document) { return Array.from(root.querySelectorAll(sel)); },
  html(el, h) { if (typeof el === 'string') el = A.$(el); if (el) el.innerHTML = h; return el; },
  label(name) { return String(name).replace(/_/g, ' '); },
  debounce(fn, ms = 300) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; },
  chartDefaults() {
    if (!window.Chart) return;
    Chart.defaults.color = '#7A8699';
    Chart.defaults.borderColor = '#1C2333';
    Chart.defaults.font.family = "'Inter', sans-serif";
    Chart.defaults.font.size = 11;
  },
});
