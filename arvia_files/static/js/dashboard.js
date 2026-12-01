(() => {
  const app = A.$('#app');
  let symbol = app.dataset.symbol;
  let horizon = 20, range = '6M', chart = null;
  A.chartDefaults();

  async function loadWatchlist(method = 'GET', body) {
    const d = await A.api('/api/watchlist', { method, body });
    A.$('#wl-count').textContent = d.items.length;
    A.html('#watchlist', d.items.map((w) => `
      <div class="watch-item ${w.symbol === symbol ? 'active' : ''}" data-s="${w.symbol}">
        <div class="watch-left"><span class="watch-symbol mono">${w.symbol}</span><span class="watch-name">${A.esc(w.name)}</span></div>
        <div class="watch-right"><span class="watch-price mono">${A.num(w.price)}</span>
          <span class="watch-change ${w.direction} mono">${A.pct(w.changePct)}</span>
          <button class="watch-remove" data-rm="${w.symbol}" title="Remove" style="display:none">×</button></div>
      </div>`).join(''));
    A.$$('#watchlist .watch-item').forEach((el) => {
      el.onclick = (e) => { if (e.target.dataset.rm) return; select(el.dataset.s); };
      el.onmouseenter = () => { A.$('.watch-remove', el).style.display = 'inline'; };
      el.onmouseleave = () => { A.$('.watch-remove', el).style.display = 'none'; };
    });
    A.$$('#watchlist [data-rm]').forEach((b) => (b.onclick = (e) => { e.stopPropagation(); loadWatchlist('DELETE', { symbol: b.dataset.rm }); }));
    A.html('#pilot', d.pilot.map((s) => `<button class="model-pill" data-s="${s}">${s}</button>`).join(''));
    A.$$('#pilot [data-s]').forEach((b) => (b.onclick = () => select(b.dataset.s)));
  }

  const dd = A.$('#search-dropdown');
  A.$('#search-input').addEventListener('input', A.debounce(async (e) => {
    const q = e.target.value.trim();
    if (!q) { dd.style.display = 'none'; return; }
    const r = await A.api('/api/market/search?q=' + encodeURIComponent(q));
    dd.style.display = 'block';
    dd.innerHTML = r.results.length ? r.results.map((x) => `
      <div class="search-result" data-s="${x.symbol}"><div class="search-result-left">
        <div class="search-result-symbol"><span class="mono">${x.symbol}</span><span class="search-result-exchange">${x.sector}</span></div>
        <div class="search-result-name">${A.esc(x.name)}</div></div>
        <div class="search-result-right"><span class="search-result-badge add">+ Add</span></div></div>`).join('')
      : '<div class="search-status">Not in the coverage universe</div>';
    A.$$('.search-result', dd).forEach((el) => (el.onclick = async () => {
      dd.style.display = 'none'; A.$('#search-input').value = '';
      await loadWatchlist('POST', { symbol: el.dataset.s }); select(el.dataset.s);
    }));
  }, 250));
  document.addEventListener('click', (e) => { if (!e.target.closest('.search-container')) dd.style.display = 'none'; });

  function select(s) {
    symbol = s;
    history.replaceState(null, '', '?symbol=' + s);
    A.$$('#watchlist .watch-item').forEach((el) => el.classList.toggle('active', el.dataset.s === s));
    A.$('#brief-symbol').value = s;
    A.$('#news-sym').textContent = s;
    A.$('#ask-hana-btn').href = `/anchor/?symbol=${encodeURIComponent(s)}&horizon=${horizon}`;
    loadQuote(); loadChart(); loadBrief(); loadNews();
  }

  async function loadQuote() {
    try {
      const quote = await A.api('/api/market/quote/' + symbol);
      A.$('#q-symbol').textContent = quote.symbol;
      A.$('#q-name').textContent = '· ' + quote.name;
      A.$('#q-sub').textContent = `NSE · ${quote.sector} · EOD as of ${quote.asOf}`;
      A.$('#asof-pill').textContent = 'NSE EOD ' + quote.asOf;
      A.$('#q-price').textContent = A.inr(quote.price);
      const d = A.$('#q-delta');
      d.className = 'stock-delta mono ' + quote.direction;
      d.textContent = `${quote.direction === 'up' ? '▲' : '▼'} ${A.num(Math.abs(quote.change))} (${A.pct(quote.changePct)}) on the day`;
      A.$('#s-range').textContent = quote.range52w;
      A.$('#s-vol').textContent = `${quote.volumeFmt}${quote.deliveryPct != null ? ' · ' + quote.deliveryPct + '%' : ''}`;
      A.$('#s-ret').innerHTML = `<span class="${A.cls(quote.ret1m)}">${A.pct(quote.ret1m, 1)}</span> · <span class="${A.cls(quote.ret1y)}">${A.pct(quote.ret1y, 1)}</span>`;
      A.$('#s-rv').textContent = quote.vol20Annual + '%';
    } catch (e) { A.$('#q-sub').textContent = 'Data unavailable: ' + e.message; }
  }

  async function loadChart() {
    const d = await A.api(`/api/market/chart/${symbol}?range=${range}`);
    const up = d.close[d.close.length - 1] >= d.close[0];
    const col = up ? '#4caf50' : '#df514c';
    const cfg = {
      type: 'line',
      data: { labels: d.labels, datasets: [
        { label: symbol, data: d.close, borderColor: col, borderWidth: 2, pointRadius: 0, tension: 0.15, fill: true,
          backgroundColor: (ctx) => { const g = ctx.chart.ctx.createLinearGradient(0, 0, 0, 280); g.addColorStop(0, col + '35'); g.addColorStop(1, col + '00'); return g; } },
        { label: '20-DMA', data: d.ma20, borderColor: '#387ed1', borderWidth: 1, pointRadius: 0, borderDash: [4, 3] },
        { label: '50-DMA', data: d.ma50, borderColor: '#8b949e', borderWidth: 1, pointRadius: 0, borderDash: [2, 3] },
      ] },
      options: { responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
        plugins: { legend: { display: true, labels: { boxWidth: 10 } }, tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${A.inr(c.parsed.y)}` } } },
        scales: { x: { ticks: { maxTicksLimit: 8 }, grid: { display: false } }, y: { position: 'right' } } },
    };
    if (chart) chart.destroy();
    chart = new Chart(A.$('#price-chart'), cfg);
  }

  A.$$('#range-tabs .range-tab').forEach((b) => (b.onclick = () => {
    range = b.dataset.r; A.$$('#range-tabs .range-tab').forEach((x) => x.classList.toggle('active', x === b)); loadChart();
  }));

  function setHorizon(h) {
    horizon = Math.max(1, Math.min(120, parseInt(h, 10) || 20));
    A.$('#brief-horizon').value = horizon;
    A.$('#ask-hana-btn').href = `/anchor/?symbol=${encodeURIComponent(symbol)}&horizon=${horizon}`;
    A.$('#outlook-horizon-badge').textContent = `${horizon}D HORIZON`;
    A.$$('#horizon-tabs .range-tab').forEach((x) => x.classList.toggle('active', +x.dataset.h === horizon));
    loadBrief();
  }

  A.$$('#horizon-tabs .range-tab').forEach((b) => (b.onclick = () => {
    A.$('#custom-horizon').value = '';
    setHorizon(b.dataset.h);
  }));

  A.$('#custom-horizon-form').onsubmit = (e) => {
    e.preventDefault();
    const val = A.$('#custom-horizon').value.trim();
    if (val) setHorizon(val);
  };

  async function loadBrief() {
    A.html('#brief-body', '<span class="spinner"></span> Building stock outlook…');
    A.$('#horizon-warning').style.display = 'none';
    try {
      const b = await A.api(`/api/research/brief/${symbol}?horizon=${horizon}`);
      if (b.custom_horizon && b.custom_horizon_warning) {
        const w = A.$('#horizon-warning');
        w.textContent = '⚠ ' + b.custom_horizon_warning;
        w.style.display = 'block';
      }
      const pPct = Math.max(2, Math.min(98, Math.round((b.probability_up || 0.5) * 100)));
      const gaugePct = b.gauge_pct != null ? b.gauge_pct : pPct;
      const fc = b.fused_components || {};
      const fmtPts = (v) => v == null ? '0' : `${v > 0 ? '+' : ''}${v}`;
      const volLvl = b.volatility_annual > 35 ? 'High' : b.volatility_annual > 22 ? 'Moderate' : 'Calm';
      const newsTxt = b.signals.sentiment.count ? `${b.signals.sentiment.label} (${b.signals.sentiment.count})` : 'No recent news';
      const regimeTxt = b.signals.relation.regime.split(' ')[0];
      const edgeTag = b.edge_verified
        ? '<span class="hc-tag">verified edge</span>'
        : '<span class="lc-tag">low hold-out edge</span>';
      const moveNote = Math.abs(b.expected_return) < 0.05
        ? '<span class="muted-flat">Flat</span>'
        : `<span class="${A.cls(b.expected_return)}">${A.pct(b.expected_return)}</span>`;

      A.html('#brief-body', `
        <div class="brief-summary-box">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
            <div class="view-badge tier-${b.signal_tier}">${A.esc(b.signal_label)} ${edgeTag}</div>
            <span class="tiny muted">Fused score <b style="color:var(--text)">${gaugePct}/100</b> · Model odds ${pPct}% · ${b.model_agreement.toFixed(0)}% agreement${b.summary_source === 'llm' ? ' · AI summary' : ''}</span>
          </div>
          <div class="signal-gauge-wrap">
            <div class="signal-gauge-labels tiny muted"><span>Bearish</span><span>Balanced</span><span>Bullish</span></div>
            <div class="signal-gauge"><span class="signal-gauge-center"></span><span class="signal-gauge-marker" style="left:${gaugePct}%"></span></div>
          </div>
          <div class="hana-context-chips" style="margin-top:6px">
            <span class="pill ${(fc.forecast_pts || 0) >= 0 ? 'pos' : 'neg'}">Models vs Peers: ${fmtPts(fc.forecast_pts)}</span>
            <span class="pill ${(fc.trend_pts || 0) >= 0 ? 'pos' : 'neg'}">vs NIFTY/Sector: ${fmtPts(fc.trend_pts)}</span>
            <span class="pill ${(fc.news_pts || 0) > 0 ? 'pos' : (fc.news_pts || 0) < 0 ? 'neg' : ''}">News Mood: ${fmtPts(fc.news_pts)}</span>
          </div>
          <p class="small" style="line-height:1.6;color:var(--text);margin-top:8px">${A.esc(b.summary)}</p>
        </div>
        <div class="brief-metrics-strip">
          <div class="brief-metric"><span class="brief-metric-label">Likely ${b.horizon}D Range (80%)</span><span class="mono">${A.inr(b.range_low, 0)} – ${A.inr(b.range_high, 0)} (${moveNote})</span></div>
          <div class="brief-metric"><span class="brief-metric-label">Risk · Market Regime</span><span>${volLvl} (${b.volatility_annual}%) · ${regimeTxt}</span></div>
          <div class="brief-metric"><span class="brief-metric-label">News Mood</span><span>${A.esc(newsTxt)}</span></div>
        </div>`);
    } catch (e) { A.html('#brief-body', `<span class="down">${A.esc(e.message)}</span>`); }
  }

  A.$$('.panel-tab').forEach((btn) => (btn.onclick = () => {
    const tab = btn.dataset.tab;
    A.$$('.panel-tab').forEach((b) => b.classList.toggle('active', b === btn));
    A.$('#tab-portfolio').style.display = tab === 'portfolio' ? '' : 'none';
    A.$('#tab-headlines').style.display = tab === 'headlines' ? '' : 'none';
  }));

  async function loadHoldings(method = 'GET', body) {
    try {
      const h = await A.api('/api/holdings', { method, body });
      A.html('#h-body', h.items.map((r) => `<tr><td class="mono">${r.symbol}</td><td class="td-right mono">${r.quantity}</td>
        <td class="td-right mono">${A.num(r.avgCost)}</td><td class="td-right mono">${A.num(r.ltp)}</td>
        <td class="td-right mono ${A.cls(r.pnl)}">${r.pnl != null ? A.inr(r.pnl, 0) + ' (' + A.pct(r.pnlPct, 1) + ')' : '—'}</td>
        <td class="td-right"><button class="link-btn" data-del="${r.id}">×</button></td></tr>`).join('') || '<tr><td colspan="6" class="muted">No paper positions yet.</td></tr>');
      A.$('#h-total').textContent = h.items.length ? `· ${A.inr(h.totalValue, 0)} (P&L ${A.inr(h.pnl, 0)})` : '';
      A.$$('[data-del]').forEach((b) => (b.onclick = () => loadHoldings('DELETE', { id: b.dataset.del })));
    } catch (e) { A.html('#h-body', `<tr><td colspan="6" class="down">${A.esc(e.message)}</td></tr>`); }
  }
  A.$('#h-form').onsubmit = (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    loadHoldings('POST', { symbol: f.get('symbol'), quantity: f.get('quantity'), avg_cost: f.get('avg_cost') }).then(() => e.target.reset());
  };

  async function loadNews() {
    A.html('#headlines', '<span class="spinner"></span>');
    try {
      const n = await A.api('/api/market/news/' + symbol);
      if (n.status !== 'ok' || !n.items.length) { A.html('#headlines', `<div class="muted small">${A.esc(n.error || 'No recent headlines.')}</div>`); return; }
      A.html('#headlines', `<div class="small" style="margin-bottom:6px">Aggregate: <b class="${n.aggregate.score >= 0 ? 'up' : 'down'}">${n.aggregate.label} (${n.aggregate.score})</b> over ${n.aggregate.count} headlines</div>` +
        n.items.map((i) => `<div class="headline"><span class="pill ${i.sentiment.label === 'positive' ? 'pos' : i.sentiment.label === 'negative' ? 'neg' : ''}">${i.sentiment.score > 0 ? '+' : ''}${i.sentiment.score}</span>
          <a href="${A.esc(i.url)}" target="_blank" rel="noopener">${A.esc(i.title)} <span class="muted">· ${A.esc(i.source)}</span></a></div>`).join(''));
    } catch (e) { A.html('#headlines', `<span class="muted">${A.esc(e.message)}</span>`); }
  }

  loadWatchlist(); loadHoldings(); select(symbol);
})();
