(() => {
  const app = A.$('#app');
  let symbol = app.dataset.symbol;
  let horizon = 20, range = '6M', selectedModel = 'Ensemble', chart = null, preds = null, quote = null;
  const MODELS = ['Ensemble', 'LSTM', 'GRU', 'LSTM_GRU', 'BiLSTM_Attention', 'CNN_BiLSTM_Attention', 'Transformer_TCN', 'TFT', 'XGBoost', 'LightGBM'];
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
    renderBriefs(d.items);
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
    A.$('#brief-symbol').value = s; A.$('#cta-sym').textContent = s; A.$('#news-sym').textContent = s;
    A.$('.anchor-cta').href = '/anchor/?symbol=' + s;
    loadQuote(); loadChart(); loadPredictions(); loadBrief(); loadNews();
  }

  async function loadQuote() {
    try {
      quote = await A.api('/api/market/quote/' + symbol);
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
    const col = up ? '#3FB68B' : '#E1574F';
    const cfg = {
      type: 'line',
      data: { labels: d.labels, datasets: [
        { label: symbol, data: d.close, borderColor: col, borderWidth: 2, pointRadius: 0, tension: 0.15, fill: true,
          backgroundColor: (ctx) => { const g = ctx.chart.ctx.createLinearGradient(0, 0, 0, 280); g.addColorStop(0, col + '40'); g.addColorStop(1, col + '00'); return g; } },
        { label: '20-DMA', data: d.ma20, borderColor: '#D4A017', borderWidth: 1, pointRadius: 0, borderDash: [4, 3] },
        { label: '50-DMA', data: d.ma50, borderColor: '#7A8699', borderWidth: 1, pointRadius: 0, borderDash: [2, 3] },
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

  async function loadPredictions() {
    A.html('#cmp-body', '<tr><td colspan="7" class="muted"><span class="spinner"></span> Running 9 models…</td></tr>');
    try {
      preds = await A.api(`/api/predict/all?symbol=${symbol}&horizon=${horizon}`);
      const tr = preds.trackRecord;
      A.$('#model-status').textContent = `as of ${preds.asOf}` + (tr ? ` · ${symbol} hold-out track record: ${(100 * tr.accuracy).toFixed(1)}% over ${tr.n} days` +
        (tr.high_conf_accuracy != null ? `, ${(100 * tr.high_conf_accuracy).toFixed(1)}% on ${tr.high_conf_n} high-conviction calls` : '') : '');
      renderPredictions();
    } catch (e) {
      A.html('#cmp-body', `<tr><td colspan="7" class="down">${A.esc(e.message)}</td></tr>`);
      A.html('#pred-grid', '');
    }
  }
  function renderPredictions() {
    const P = preds.predictions;
    const avail = MODELS.filter((m) => P[m]);
    if (!P[selectedModel]) selectedModel = avail[0];
    A.html('#model-pills', avail.map((m) => `<button class="model-pill ${m === selectedModel ? 'active' : ''}" data-m="${m}">${A.label(m)}</button>`).join(''));
    A.$$('#model-pills [data-m]').forEach((b) => (b.onclick = () => { selectedModel = b.dataset.m; renderPredictions(); }));
    const p = P[selectedModel];
    const ta = preds.testAccuracy[selectedModel] || {};
    A.html('#pred-grid', `
      <div class="prediction-card"><div class="prediction-head-label">Trend direction</div>
        <div class="trend-badge ${p.trend}">${p.trend === 'up' ? '▲ Upward bias' : '▼ Downward bias'}</div>
        <div class="prediction-detail" style="margin-top:8px">Calibrated confidence <span class="mono">${p.confidence}%</span>
        ${p.highConviction ? '<span class="hc-tag">HIGH CONVICTION</span>' : '<span class="lc-tag">low conviction</span>'}</div>
        ${p.agreement != null ? `<div class="prediction-detail">${p.agreement}% model agreement (${p.modelsUp}/${p.modelsTotal} up)</div>` : ''}</div>
      <div class="prediction-card"><div class="prediction-head-label">Price return</div>
        <div class="prediction-value mono ${A.cls(p.priceReturn)}">${A.pct(p.priceReturn)}</div>
        <div class="prediction-detail">Expected ${horizon}-day return (shrunk toward 0)</div></div>
      <div class="prediction-card"><div class="prediction-head-label">Volatility</div>
        <div class="prediction-value mono">${A.num(p.volatility, 1)}%</div>
        <div class="prediction-detail">${horizon}-day σ · ${p.volatilityAnnual}% annualised</div></div>
      <div class="prediction-card"><div class="prediction-head-label">Price estimate</div>
        <div class="prediction-value mono ${Math.abs(p.pricePred / preds.close - 1) < 0.002 ? '' : p.pricePred >= preds.close ? 'up' : 'down'}">${A.inr(p.pricePred)}</div>
        <div class="prediction-detail">Central estimate in ${horizon} trading days</div></div>`);
    const rows = avail.map((m) => {
      const x = P[m]; const t = preds.testAccuracy[m] || {};
      return `<tr data-m="${m}" style="${m === selectedModel ? 'background:var(--accent-soft)' : 'cursor:pointer'}${m === 'Ensemble' ? ';font-weight:600' : ''}">
        <td class="model-name-cell">${A.label(m)}${m === 'Ensemble' ? ' <span class="tiny muted">(' + (preds.ensembleMembers || []).join(' + ') + ')</span>' : (preds.ensembleMembers || []).includes(m) ? '' : ' <span class="tiny muted">challenger</span>'}</td>
        <td class="td-right mono ${x.trend}">${x.trend === 'up' ? '▲' : '▼'}${x.highConviction ? ' ●' : ''}</td>
        <td class="td-right mono">${(100 * x.probUp).toFixed(1)}%</td>
        <td class="td-right mono ${A.cls(x.priceReturn)}">${A.pct(x.priceReturn)}</td>
        <td class="td-right mono">${A.num(x.volatility, 1)}%</td>
        <td class="td-right mono">${A.inr(x.pricePred)}</td>
        <td class="td-right mono">${t.accuracy != null ? (100 * t.accuracy).toFixed(1) + '%' : '—'}${t.highConfAccuracy ? ` <span class="muted">(${(100 * t.highConfAccuracy).toFixed(0)}% hc)</span>` : ''}</td></tr>`;
    }).join('');
    A.html('#cmp-body', rows);
    A.$$('#cmp-body tr').forEach((tr) => (tr.onclick = () => { selectedModel = tr.dataset.m; renderPredictions(); }));
  }
  A.$$('#horizon-tabs .range-tab').forEach((b) => (b.onclick = () => {
    horizon = +b.dataset.h; A.$('#brief-horizon').value = horizon;
    A.$$('#horizon-tabs .range-tab').forEach((x) => x.classList.toggle('active', x === b));
    loadPredictions(); loadBrief();
  }));

  async function loadBrief() {
    A.html('#brief-body', '<span class="spinner"></span> Fusing forecast, sentiment and correlation modules…');
    try {
      const b = await A.api(`/api/research/brief/${symbol}?horizon=${horizon}`);
      const vtxt = { positive: 'Positive bias', negative: 'Negative bias', neutral: 'Neutral — no reliable edge' }[b.view];
      A.html('#brief-body', `
        <div class="brief-hero">
          <div>
            <div class="view-badge ${b.view}">${vtxt}</div>
            <div class="conf-meter"><span style="width:${b.confidence}%"></span></div>
            <div class="small muted">Confidence ${b.confidence}% · model agreement ${b.model_agreement}% · module agreement ${b.module_agreement}%
              ${b.historical_accuracy ? ` · hold-out accuracy at this conviction ${(100 * b.historical_accuracy).toFixed(1)}%` : ''}</div>
            <p class="small" style="margin-top:10px;line-height:1.6;color:var(--text)">${A.esc(b.summary)}</p>
          </div>
          <dl class="kv">
            <dt>Central estimate</dt><dd>${A.inr(b.reference_price)}</dd>
            <dt>80% range</dt><dd>${A.inr(b.range_low, 0)} – ${A.inr(b.range_high, 0)}</dd>
            <dt>Expected return</dt><dd class="${A.cls(b.expected_return)}">${A.pct(b.expected_return)}</dd>
            <dt>Volatility (${b.horizon}d)</dt><dd>${A.num(b.expected_volatility, 1)}%</dd>
            <dt>Sentiment</dt><dd>${b.signals.sentiment.count ? b.signals.sentiment.label + ' (' + b.signals.sentiment.score + ')' : 'feed unavailable'}</dd>
            <dt>Beta · regime</dt><dd>${b.signals.relation.beta ?? '—'} · ${b.signals.relation.regime.split(' ')[0]}</dd>
          </dl>
        </div>
        <div class="grid cols-2" style="margin-top:14px">
          <div><div class="metric-label" style="margin-bottom:4px">Reasoning</div><ul class="list-plain">${b.reasoning.slice(0, 5).map((r) => `<li>${A.esc(r)}</li>`).join('')}</ul></div>
          <div><div class="metric-label" style="margin-bottom:4px">Risks</div><ul class="list-plain">${b.risks.slice(0, 5).map((r) => `<li class="risk-item"><span class="pill ${r.level}">${r.level}</span><span><b>${A.esc(r.title)}.</b> ${A.esc(r.detail)}</span></li>`).join('')}</ul></div>
        </div>
        <div class="fixed-disclosure">${A.esc(b.disclosure)}</div>`);
    } catch (e) { A.html('#brief-body', `<span class="down">${A.esc(e.message)}</span>`); }
  }

  async function loadHoldings(method = 'GET', body) {
    try {
      const h = await A.api('/api/holdings', { method, body });
      A.html('#h-body', h.items.map((r) => `<tr><td class="mono">${r.symbol}</td><td class="td-right mono">${r.quantity}</td>
        <td class="td-right mono">${A.num(r.avgCost)}</td><td class="td-right mono">${A.num(r.ltp)}</td>
        <td class="td-right mono ${A.cls(r.pnl)}">${r.pnl != null ? A.inr(r.pnl, 0) + ' (' + A.pct(r.pnlPct, 1) + ')' : '—'}</td>
        <td class="td-right"><button class="link-btn" data-del="${r.id}">×</button></td></tr>`).join('') || '<tr><td colspan="6" class="muted">No paper positions yet.</td></tr>');
      A.$('#h-total').textContent = h.items.length ? `Value ${A.inr(h.totalValue, 0)} · P&L ${A.inr(h.pnl, 0)}` : '';
      A.$$('[data-del]').forEach((b) => (b.onclick = () => loadHoldings('DELETE', { id: b.dataset.del })));
    } catch (e) { A.html('#h-body', `<tr><td colspan="6" class="down">${A.esc(e.message)}</td></tr>`); }
  }
  A.$('#h-form').onsubmit = (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    loadHoldings('POST', { symbol: f.get('symbol'), quantity: f.get('quantity'), avg_cost: f.get('avg_cost') }).then(() => e.target.reset());
  };

  async function loadAnchor() {
    try {
      const b = await A.api('/api/market/close-brief');
      A.$('#anchor-ts').textContent = `SESSION ${b.asOf} · MARKET CLOSE BRIEF`;
      A.html('#anchor-script', `<p><span class="lead">Good evening.</span> ${A.esc(b.headline)}</p>` +
        b.stocks.slice(0, 2).map((s) => `<p>${A.esc(s.text)}</p>`).join(''));
      const items = b.ticker.map((t) => `<span><span style="color:var(--text-dim)">${t.name}</span> <span class="${t.direction}">${A.num(t.value)} ${A.pct(t.changePct)}</span></span>`).join('');
      A.html('#ticker', items + items);
    } catch (e) { A.html('#anchor-script', `<p class="muted">${A.esc(e.message)}</p>`); }
  }
  function renderBriefs(items) {
    A.html('#briefs', items.filter((w) => w.price != null).map((w) => `<div class="brief-item"><div class="brief-symbol">${w.symbol}</div>
      <div class="brief-text">${A.esc(w.name)} closed at ${A.inr(w.price)} (<span class="${w.direction}">${A.pct(w.changePct)}</span>).</div></div>`).join(''));
  }
  async function loadNews() {
    A.html('#headlines', '<span class="spinner"></span>');
    try {
      const n = await A.api('/api/market/news/' + symbol);
      if (n.status !== 'ok' || !n.items.length) { A.html('#headlines', `<div class="muted small">${A.esc(n.error || 'No recent headlines.')} Sentiment carries zero weight in the fused view.</div>`); return; }
      A.html('#headlines', `<div class="small" style="margin-bottom:6px">Aggregate: <b class="${n.aggregate.score >= 0 ? 'up' : 'down'}">${n.aggregate.label} (${n.aggregate.score})</b> over ${n.aggregate.count} headlines</div>` +
        n.items.map((i) => `<div class="headline"><span class="pill ${i.sentiment.label === 'positive' ? 'pos' : i.sentiment.label === 'negative' ? 'neg' : ''}">${i.sentiment.score > 0 ? '+' : ''}${i.sentiment.score}</span>
          <a href="${A.esc(i.url)}" target="_blank" rel="noopener">${A.esc(i.title)} <span class="muted">· ${A.esc(i.source)}</span></a></div>`).join(''));
    } catch (e) { A.html('#headlines', `<span class="muted">${A.esc(e.message)}</span>`); }
  }

  loadWatchlist(); loadAnchor(); loadHoldings(); select(symbol);
})();
