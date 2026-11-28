(() => {
  A.chartDefaults();
  const HC = { green: 'var(--gain)', yellow: 'var(--accent)', red: 'var(--loss)', neutral: 'var(--text-dim)' };
  const HB = { green: 'var(--gain-soft)', yellow: 'var(--accent-soft)', red: 'var(--loss-soft)', neutral: 'var(--surface-2)' };
  const fmtL = (n) => (n >= 1e7 ? '₹' + (n / 1e7).toFixed(1) + ' Cr' : n >= 1e5 ? '₹' + (n / 1e5).toFixed(1) + ' L' : n >= 1e3 ? '₹' + (n / 1e3).toFixed(1) + 'K' : '₹' + Math.round(n).toLocaleString('en-IN'));

  async function decode() {
    const sym = A.$('#dec-sym').value.trim().toUpperCase();
    let q, p;
    try { q = await A.api('/api/market/quote/' + sym); } catch (e) { A.html('#dec-grid', `<p class="down">${A.esc(e.message)}</p>`); return; }
    try { p = (await A.api(`/api/predict?symbol=${sym}&horizon=20&model=Ensemble`)); } catch (e) { p = null; }
    const pos = q.high52w > q.low52w ? (100 * (q.price - q.low52w)) / (q.high52w - q.low52w) : 50;
    const relVol = q.avgVolume20 ? q.volume / q.avgVolume20 : 1;
    const cards = [
      { icon: '📅', plain: 'How did it do on the last session?', tech: `Change: ${A.pct(q.changePct)}`,
        ...(Math.abs(q.changePct) < 0.5 ? { h: 'neutral', t: 'Basically flat — the market was undecided on this stock.' }
          : q.changePct >= 3 ? { h: 'green', t: `Up ${q.changePct}% — a strong day. A big move alone is not a reason to act; check why it moved.` }
          : q.changePct > 0 ? { h: 'green', t: `Up ${q.changePct}% — a normal positive day.` }
          : q.changePct > -3 ? { h: 'yellow', t: `Down ${Math.abs(q.changePct)}% — a red day, but within normal daily noise.` }
          : { h: 'red', t: `Down ${Math.abs(q.changePct)}% — a significant fall. Look for news or a sector-wide sell-off.` }) },
      { icon: '📈', plain: 'Where is the price vs its yearly high and low?', tech: `52W: ${q.range52w}`,
        ...(pos >= 85 ? { h: 'yellow', t: `Near its 1-year high (top ${Math.round(100 - pos)}% of the range). Momentum is strong, but it is no longer “cheap” versus its own history.` }
          : pos >= 50 ? { h: 'green', t: 'In the upper half of its yearly range — healthy territory.' }
          : pos >= 20 ? { h: 'yellow', t: 'In the lower-middle of its yearly range — neither stretched nor cheap.' }
          : { h: 'red', t: 'Near its 1-year low. It could be a bargain or a sign of a real problem — find out why it fell.' }) },
      { icon: '📊', plain: 'How busy was trading?', tech: `Volume: ${q.volumeFmt} (${relVol.toFixed(1)}× 20-day avg)`,
        ...(relVol > 1.5 ? { h: 'yellow', t: 'Much busier than usual — something (news, results, index changes) attracted traders.' }
          : relVol < 0.6 ? { h: 'neutral', t: 'Quieter than usual — few people were trading it.' }
          : { h: 'green', t: 'Normal activity — easy to buy or sell without moving the price.' }) },
      { icon: '🤝', plain: 'Are buyers taking delivery or just trading?', tech: `Delivery: ${q.deliveryPct ?? '—'}%`,
        ...(q.deliveryPct == null ? { h: 'neutral', t: 'Delivery data not available for this session.' }
          : q.deliveryPct >= 55 ? { h: 'green', t: `${q.deliveryPct}% of shares traded were taken into demat accounts — investors holding, not day-traders flipping.` }
          : q.deliveryPct >= 35 ? { h: 'yellow', t: `${q.deliveryPct}% delivery — a mix of investors and short-term traders.` }
          : { h: 'red', t: `Only ${q.deliveryPct}% delivery — most volume was intraday speculation.` }) },
      { icon: '🎢', plain: 'How bumpy is the ride?', tech: `20-day volatility: ${q.vol20Annual}% annualised`,
        ...(q.vol20Annual < 20 ? { h: 'green', t: 'A calm stock right now — typical daily moves are small.' }
          : q.vol20Annual < 35 ? { h: 'yellow', t: 'Moderately bumpy — expect a few ±2% days each month.' }
          : { h: 'red', t: 'Very bumpy — large daily swings are common; position sizes should be smaller.' }) },
    ];
    if (p) cards.push({ icon: '🧭', plain: 'What do the models think (next ~1 month)?', tech: `Ensemble P(higher) ${(100 * p.probUp).toFixed(0)}%`,
      h: p.highConviction ? (p.trend === 'up' ? 'green' : 'red') : 'neutral',
      t: p.highConviction ? `The models lean ${p.trend === 'up' ? 'higher' : 'lower'} with above-normal confidence (${p.confidence}%). Even then they are wrong a large share of the time — it is one input, not advice.`
        : `The models see no reliable edge (${p.confidence}% confidence) — essentially a coin-flip. Expected swing is about ±${p.volatility}%.` });
    const score = cards.filter((c) => c.h !== 'neutral').map((c) => ({ green: 2, yellow: 1, red: 0 }[c.h]));
    const avg = score.reduce((a, b) => a + b, 0) / Math.max(score.length, 1);
    const ov = avg >= 1.5 ? ['Looking Healthy', 'var(--gain)', '✅'] : avg >= 0.8 ? ['Mixed Signals', 'var(--accent)', '⚠️'] : ['Caution Needed', 'var(--loss)', '🚨'];
    A.$('#dec-banner').style.borderLeftColor = ov[1];
    A.html('#dec-banner', `<span class="decoder-health-emoji">${ov[2]}</span><div><div class="decoder-health-label" style="color:${ov[1]}">${q.name}: ${ov[0]}</div><div class="decoder-health-sub">${cards.length} metrics in plain English · data as of ${q.asOf}</div></div>`);
    A.html('#dec-grid', cards.map((c) => `<div class="decoder-card expanded"><div class="decoder-card-header"><div class="decoder-card-icon">${c.icon}</div>
      <div class="decoder-card-titles"><div class="decoder-card-plain-label">${c.plain}</div><div class="decoder-card-tech-label mono">${A.esc(c.tech)}</div></div>
      <div class="decoder-health-dot" style="background:${HC[c.h]};box-shadow:0 0 8px ${HC[c.h]}"></div></div>
      <div class="decoder-card-body" style="background:${HB[c.h]}"><p>${A.esc(c.t)}</p></div></div>`).join(''));
  }
  A.$('#dec-go').onclick = decode;

  const RED = [
    [/100\s*x/gi, 'Claims 100x returns', 'critical', 3], [/guaranteed\s+(return|profit|income|gain)s?/gi, 'Guarantees returns (impossible)', 'critical', 3],
    [/risk\s*-?\s*free/gi, 'Claims risk-free investing', 'critical', 3], [/double\s+your\s+money/gi, 'Promises to double money', 'critical', 3],
    [/get\s+rich\s+quick/gi, 'Get-rich-quick framing', 'critical', 3], [/secret\s+(stock|strategy|trick|method|formula|tip)/gi, 'Secret stock/strategy claims', 'high', 2],
    [/limited\s+(time|seats|spots|offer)/gi, 'False urgency / scarcity', 'high', 2], [/act\s+(now|fast|quickly|immediately)/gi, 'Pressure to act immediately', 'high', 2],
    [/insider\s+(tip|info|knowledge|trading)/gi, 'Claims insider information (illegal)', 'critical', 3], [/only\s+\d+\s*(people|investors|traders|members)/gi, 'Exclusivity pressure', 'high', 2],
    [/no\s+(experience|knowledge)\s+(needed|required)/gi, 'No-experience-needed claims', 'medium', 1], [/join\s+(my|our)\s+(premium\s+)?(telegram|whatsapp|channel|group)/gi, 'Social-group pump scheme', 'high', 2],
    [/multi\s*-?\s*bagger/gi, 'Multi-bagger hype', 'medium', 1], [/penny\s+stock/gi, 'Penny-stock promotion', 'medium', 1], [/sure\s*-?\s*shot/gi, 'Sure-shot tip claims', 'high', 2],
    [/to\s+the\s+moon|rocket/gi, 'Hype language (to the moon)', 'medium', 1], [/\b\d{3,4}\s*%\s*(return|profit|gain)/gi, 'Unrealistic % return claims', 'high', 2],
    [/free\s+(tips?|calls?|signals?)/gi, 'Free tips (usually a paid upsell)', 'medium', 1], [/operator|pump/gi, 'Operator / pump language', 'high', 2],
  ];
  const TRUST = [[/risk/i, 'Mentions risk', 1], [/diversif/i, 'Mentions diversification', 1], [/long\s*-?\s*term/i, 'Long-term perspective', 1],
    [/SIP|systematic\s+investment/i, 'Mentions SIP / systematic investing', 1], [/expense\s+ratio/i, 'Mentions expense ratio', 1], [/CAGR/i, 'Uses a proper metric (CAGR)', 1],
    [/fundamental|technical\s+analysis/i, 'References proper analysis', 1], [/past\s+performance.*(guarantee|indicat)/i, 'Proper disclaimer', 2],
    [/consult.*(advis|planner)/i, 'Suggests consulting an adviser', 2], [/SEBI/i, 'References SEBI', 1]];
  const SAMPLES = [
    ['🚨 Scam tip', '🔥🔥 SECRET STOCK TIP 🔥🔥 This penny stock is going to 100x!! Guaranteed returns of 500% in just 3 months! Only 50 people will get this insider tip. Join my Telegram group NOW and double your money! Act fast — limited time offer!! No experience needed. Risk-free profits guaranteed!!!'],
    ['✅ Balanced advice', "If you're a beginner, consider a monthly SIP in a broad index fund. The expense ratio matters — direct plans are cheaper. Past performance doesn't guarantee future results, and diversification across asset classes helps manage risk. Consult a SEBI-registered adviser before investing."],
    ['⚠️ Subtle hype', 'This multi-bagger has been my best pick this year — 200% profit and it can go to the moon! Sure-shot buy at current levels. My premium Telegram group gives amazing calls — free tips for the first 100 members only!'],
  ];
  A.html('#truth-samples', SAMPLES.map((s, i) => `<button class="truth-sample-btn" data-i="${i}">${s[0]}</button>`).join(''));
  A.$$('#truth-samples button').forEach((b) => (b.onclick = () => { A.$('#truth-text').value = SAMPLES[b.dataset.i][1]; A.$('#truth-text').dispatchEvent(new Event('input')); A.html('#truth-results', ''); }));
  A.$('#truth-text').oninput = (e) => (A.$('#truth-count').textContent = e.target.value.length + ' chars');
  A.$('#truth-clear').onclick = () => { A.$('#truth-text').value = ''; A.html('#truth-results', ''); };
  A.$('#truth-go').onclick = () => {
    const t = A.$('#truth-text').value;
    if (t.trim().length < 10) return;
    const flags = [], trusts = []; let pen = 0, tr = 0;
    RED.forEach(([re, l, sev, pts]) => { const m = t.match(re); if (m) { flags.push({ l, sev, n: m.length }); pen += pts * m.length; } });
    TRUST.forEach(([re, l, w]) => { if (re.test(t)) { trusts.push(l); tr += w; } });
    const ex = (t.match(/!/g) || []).length, caps = (t.match(/\b[A-Z]{3,}\b/g) || []).filter((w) => !['SIP', 'NSE', 'BSE', 'SEBI', 'CAGR', 'IPO', 'ETF', 'NAV', 'AMC', 'NOW'].includes(w)).length;
    const warns = [];
    if (ex > 3) warns.push(`${ex} exclamation marks — hype formatting`);
    if (caps > 4) warns.push(`${caps} SHOUTING words in capitals`);
    if (t.split(/\s+/).length < 25 && flags.length) warns.push('Very short message with red flags — typical pump forward');
    const score = Math.max(1, Math.min(10, Math.round(10 - pen + tr)));
    const col = score >= 7 ? 'var(--gain)' : score >= 4 ? 'var(--accent)' : 'var(--loss)';
    const C = 2 * Math.PI * 48;
    const SC = { critical: 'var(--loss)', high: '#e67e22', medium: 'var(--accent)' };
    A.html('#truth-results', `<div class="truth-results"><div class="truth-score-card">
      <div class="score-ring-container"><svg height="108" width="108" class="score-ring-svg"><circle stroke="var(--border)" fill="transparent" stroke-width="6" r="48" cx="54" cy="54"/>
        <circle stroke="${col}" fill="transparent" stroke-width="6" stroke-linecap="round" stroke-dasharray="${C} ${C}" style="stroke-dashoffset:${C - (score / 10) * C}" r="48" cx="54" cy="54" transform="rotate(-90 54 54)"/></svg>
        <div class="score-ring-value" style="color:${col}"><span class="score-ring-number mono">${score}</span><span class="score-ring-label">/10</span></div></div>
      <div class="truth-score-info"><div class="truth-score-title" style="color:${col}">${score >= 7 ? 'Looks responsible' : score >= 4 ? 'Treat with caution' : 'High scam / hype risk'}</div>
        <div class="truth-score-sub">${flags.length} red flags · ${trusts.length} trust signals</div></div></div>
      ${flags.length ? `<div class="truth-flags-section"><div class="truth-flags-label">Red flags</div><div class="truth-flags-list">${flags.map((f) => `<div class="truth-flag-item"><span class="truth-flag-badge" style="color:${SC[f.sev]}">${f.sev}</span> ${f.l}${f.n > 1 ? ' ×' + f.n : ''}</div>`).join('')}${warns.map((w) => `<div class="truth-flag-item"><span class="truth-flag-badge">style</span> ${w}</div>`).join('')}</div></div>` : ''}
      ${trusts.length ? `<div class="truth-flags-section"><div class="truth-flags-label">Trust signals</div><div class="truth-flags-list">${trusts.map((x) => `<div class="truth-trust-item">✓ ${x}</div>`).join('')}</div></div>` : ''}
      <p class="truth-disclaimer">Pattern-based screening, not a legal finding. Verify any adviser on the SEBI intermediary register.</p></div>`);
  };

  const PROFILES = [
    { name: 'Salaried professional', icon: '💼', subs: [['Netflix Premium', 649, 45], ['Spotify Family', 179, 5], ['Amazon Prime', 299, 12], ['LinkedIn Premium', 1499, 90], ['Gym membership', 2500, 62], ['YouTube Premium', 149, 2], ['Coursera Plus', 3299, 120]],
      mfs: [['Flexi Cap Fund – Regular', 500000, 1.74, 0.77], ['Large Cap Fund – Regular', 300000, 1.62, 0.82], ['Balanced Advantage – Regular', 200000, 1.55, 0.92], ['ELSS Tax Saver – Regular', 150000, 1.69, 0.63]],
      fees: [['SMS alert charges', 100], ['Debit card annual fee', 500], ['Minimum-balance penalty', 2400], ['NEFT/IMPS charges', 180]] },
    { name: 'Young investor', icon: '🎓', subs: [['Netflix Basic', 199, 8], ['Spotify', 119, 1], ['AI assistant subscription', 1680, 3], ['Design tool Pro', 499, 75], ['Game Pass', 449, 40]],
      mfs: [['Flexi Cap – Regular', 100000, 1.33, 0.63], ['Large Cap – Regular', 80000, 1.59, 0.53]], fees: [['SMS alert charges', 100], ['Excess ATM withdrawals', 252]] },
  ];
  A.html('#leak-profiles', PROFILES.map((p, i) => `<div class="leak-profile-card" data-i="${i}"><div class="leak-profile-icon">${p.icon}</div><div class="leak-profile-name">${p.name}</div>
    <div class="leak-profile-meta">${p.subs.length} subscriptions · ${p.mfs.length} funds</div></div>`).join(''));
  A.$$('#leak-profiles .leak-profile-card').forEach((c) => (c.onclick = () => {
    A.$$('#leak-profiles .leak-profile-card').forEach((x) => x.classList.toggle('active', x === c));
    const p = PROFILES[c.dataset.i];
    const subs = p.subs.filter((s) => s[2] > 30).map((s) => ({ n: s[0], amt: s[1] * 12, st: s[2] > 60 ? 'ghost' : 'dormant', days: s[2] }));
    const mfs = p.mfs.map((m) => { const leak = (m[2] - m[3]) / 100 * m[1]; const yrs = 15, r = 0.12; const drag = m[1] * (Math.pow(1 + r - m[3] / 100, yrs) - Math.pow(1 + r - m[2] / 100, yrs)); return { n: m[0], inv: m[1], er: m[2], der: m[3], leak, drag }; });
    const tot = subs.reduce((a, s) => a + s.amt, 0) + mfs.reduce((a, m) => a + m.leak, 0) + p.fees.reduce((a, f) => a + f[1], 0);
    A.html('#leak-results', `<div class="leak-results"><div class="leak-total-banner"><div class="leak-total-label">Estimated annual leakage</div>
      <div class="leak-total-amount mono">${fmtL(tot)}</div><div class="leak-total-sub">≈ ${fmtL(tot / 12)} every month</div></div>
      <div class="leak-category-section"><div class="leak-cat-header">🔄 Unused subscriptions</div>${subs.map((s) => `<div class="leak-item"><div class="leak-item-left"><div class="leak-item-name">${s.n}</div><div class="leak-item-meta">last used ${s.days} days ago</div></div><div class="leak-item-right"><span class="leak-status-badge ${s.st}">${s.st}</span><div class="leak-item-amount mono">${fmtL(s.amt)}/yr</div></div></div>`).join('')}</div>
      <div class="leak-category-section"><div class="leak-cat-header">📉 Regular-plan commission</div>${mfs.map((m) => `<div class="leak-item"><div class="leak-item-left"><div class="leak-item-name">${m.n}</div><div class="leak-item-meta">${fmtL(m.inv)} · TER ${m.er}% vs direct ${m.der}%</div><div class="leak-item-issue">Over 15 years at 12% gross this drag compounds to ≈ ${fmtL(m.drag)}.</div></div><div class="leak-item-right"><div class="leak-item-amount mono">${fmtL(m.leak)}/yr</div></div></div>`).join('')}</div>
      <div class="leak-category-section"><div class="leak-cat-header">🏦 Bank fees</div>${p.fees.map((f) => `<div class="leak-item"><div class="leak-item-left"><div class="leak-item-name">${f[0]}</div></div><div class="leak-item-right"><div class="leak-item-amount mono">${fmtL(f[1])}/yr</div></div></div>`).join('')}</div>
      <p class="leak-disclaimer">Sample profile for illustration. Expense ratios are representative regular-vs-direct gaps; check the fund's latest factsheet.</p></div>`);
  }));

  const PRESETS = [['🏠 House', 5000000, 10, 25000], ['🎓 Education', 2500000, 15, 8000], ['🚗 Car', 1200000, 3, 30000], ['🧓 Retirement', 30000000, 25, 20000]];
  const INV = [['Savings account', 3.5, 'No risk'], ['Fixed deposit', 7.0, 'Low'], ['Debt fund', 7.5, 'Low'], ['Index fund (NIFTY 50)', 12.0, 'Moderate'], ['Flexi-cap equity MF', 13.0, 'High']];
  let infl = 6, inv = 3, gchart;
  A.html('#goal-presets', PRESETS.map((p, i) => `<button class="goal-preset-btn" data-i="${i}">${p[0]}</button>`).join(''));
  A.html('#g-infl', [5, 6, 7, 8].map((r) => `<button class="goal-rate-pill ${r === infl ? 'active' : ''}" data-r="${r}">${r}%</button>`).join(''));
  A.html('#g-invest', INV.map((x, i) => `<div class="goal-invest-card ${i === inv ? 'active' : ''}" data-i="${i}"><div class="goal-invest-name">${x[0]}</div><div class="goal-invest-return mono">${x[1]}% p.a.</div><div class="goal-invest-risk">${x[2]} risk</div></div>`).join(''));
  function sim() {
    const cost = +A.$('#g-cost').value, yrs = +A.$('#g-years').value, sip = +A.$('#g-sip').value, r = INV[inv][1];
    A.$('#g-cost-v').textContent = fmtL(cost); A.$('#g-years-v').textContent = yrs + ' yrs'; A.$('#g-sip-v').textContent = fmtL(sip) + '/mo';
    const nominal = [0], invested = [0]; let t = 0;
    for (let m = 1; m <= yrs * 12; m++) { t = t * (1 + r / 1200) + sip; if (m % 12 === 0) { nominal.push(Math.round(t)); invested.push(sip * m); } }
    const real = nominal.map((v, i) => Math.round(v / Math.pow(1 + infl / 100, i)));
    const goal = nominal.map((_, i) => Math.round(cost * Math.pow(1 + infl / 100, i)));
    const fin = nominal[yrs], g = goal[yrs], ok = fin >= g;
    const need = (g * (r / 1200)) / (Math.pow(1 + r / 1200, yrs * 12) - 1);
    if (gchart) gchart.destroy();
    gchart = new Chart(A.$('#g-chart'), { type: 'line', data: { labels: nominal.map((_, i) => 'Y' + i), datasets: [
      { label: 'Goal cost (inflated)', data: goal, borderColor: '#E1574F', borderDash: [6, 4], pointRadius: 0 },
      { label: 'SIP value (nominal)', data: nominal, borderColor: '#3FB68B', pointRadius: 0, fill: false },
      { label: 'SIP value (real, today’s ₹)', data: real, borderColor: '#D4A017', pointRadius: 0 },
      { label: 'Amount invested', data: invested, borderColor: '#7A8699', borderDash: [2, 3], pointRadius: 0 }] },
      options: { maintainAspectRatio: false, scales: { y: { ticks: { callback: (v) => fmtL(v) } } }, plugins: { tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${fmtL(c.parsed.y)}` } } } } });
    A.html('#g-out', `<div class="goal-outcome-card"><div class="goal-outcome-label">Corpus after ${yrs} yrs</div><div class="goal-outcome-value mono">${fmtL(fin)}</div><div class="goal-outcome-sub">worth ${fmtL(real[yrs])} in today’s money</div></div>
      <div class="goal-outcome-card"><div class="goal-outcome-label">Goal cost then</div><div class="goal-outcome-value mono">${fmtL(g)}</div><div class="goal-outcome-sub">${fmtL(cost)} today at ${infl}% inflation</div></div>
      <div class="goal-outcome-card"><div class="goal-outcome-label">Required SIP</div><div class="goal-outcome-value mono">${fmtL(need)}/mo</div><div class="goal-outcome-sub">to reach the inflated goal at ${r}%</div></div>
      <div class="goal-outcome-verdict ${ok ? 'success' : 'fail'}">${ok ? `✅ On track — surplus of ${fmtL(fin - g)}` : `⚠️ Short by ${fmtL(g - fin)} — raise the SIP, extend the horizon or revisit the goal`}</div>`);
  }
  ['#g-cost', '#g-years', '#g-sip'].forEach((s) => (A.$(s).oninput = sim));
  A.$$('#g-infl button').forEach((b) => (b.onclick = () => { infl = +b.dataset.r; A.$$('#g-infl button').forEach((x) => x.classList.toggle('active', x === b)); sim(); }));
  A.$$('#g-invest .goal-invest-card').forEach((c) => (c.onclick = () => { inv = +c.dataset.i; A.$$('#g-invest .goal-invest-card').forEach((x) => x.classList.toggle('active', x === c)); sim(); }));
  A.$$('#goal-presets button').forEach((b) => (b.onclick = () => { const p = PRESETS[b.dataset.i]; A.$('#g-cost').value = p[1]; A.$('#g-years').value = p[2]; A.$('#g-sip').value = p[3]; sim(); }));

  let episodes = [];
  async function breaker() {
    const [h, dd] = await Promise.all([A.api('/api/holdings'), A.api('/api/market/drawdowns?threshold=10')]);
    episodes = dd.episodes;
    A.html('#br-hist', episodes.map((e) => `<tr><td>${e.peak}</td><td>${e.trough}</td><td class="td-right mono down">${e.drop}%</td><td class="td-right mono">${e.days_to_recover ?? 'not yet recovered'}</td></tr>`).join(''));
    const rec = episodes.filter((e) => e.days_to_recover != null);
    const med = rec.map((e) => e.days_to_recover).sort((a, b) => a - b)[Math.floor(rec.length / 2)];
    A.html('#br-avg', `${rec.length} of ${episodes.length} drawdowns deeper than 10% since 2012 have fully recovered; median ${med} trading days from trough to a new high. Past recoveries do not guarantee future ones.`);
    A.html('#br-holdings', (h.items.length ? h.items : []).map((x) => `<div class="breaker-scenario-card"><div class="breaker-scenario-icon">📉</div><div class="breaker-scenario-info">
      <div class="breaker-scenario-name">${x.symbol}</div><div class="breaker-scenario-holding">${x.quantity} @ ${A.inr(x.avgCost)} · LTP ${A.inr(x.ltp)}</div>
      <div class="breaker-scenario-drop"><span class="breaker-drop-badge ${A.cls(x.pnlPct)}">${A.pct(x.pnlPct, 1)}</span></div></div>
      <button class="breaker-sell-btn" data-s="${x.symbol}" data-q="${x.quantity}" data-c="${x.avgCost}" data-l="${x.ltp}">Sell everything now</button></div>`).join('') || '<p class="muted small">Add paper holdings on the dashboard to try the breaker.</p>');
    A.$$('.breaker-sell-btn').forEach((b) => (b.onclick = () => cooldown(b.dataset)));
  }
  function cooldown(d) {
    const pnl = (d.l - d.c) * d.q;
    let left = 30;
    const facts = episodes.filter((e) => e.days_to_recover != null).map((e) => `NIFTY 50 fell ${Math.abs(e.drop)}% from ${e.peak} to ${e.trough} and regained its high ${e.days_to_recover} trading days later.`);
    facts.push('Selling in a panic converts a paper loss into a realised one; re-check the original thesis instead.', 'Ask: has anything changed about the business, or only the price?');
    A.html('#br-modal', `<div class="breaker-modal-overlay"><div class="breaker-modal"><div class="breaker-modal-header"><div class="breaker-modal-shield">🛡️</div>
      <div><div class="breaker-modal-title">Circuit breaker engaged</div><div class="breaker-modal-sub">A 30-second pause before selling ${d.s}</div></div></div>
      <div class="breaker-action-card"><div class="breaker-action-label">You are about to sell</div><div class="breaker-action-detail mono">${d.q} × ${d.s} at ≈ ${A.inr(d.l)}</div>
        <div class="breaker-action-loss ${pnl >= 0 ? 'up' : 'down'}">${pnl >= 0 ? 'Locks in a gain of ' : 'Locks in a loss of '}${A.inr(Math.abs(pnl), 0)}</div></div>
      <div class="breaker-cooldown-area"><div class="breaker-timer"><div class="breaker-timer-value"><span class="breaker-timer-number mono" id="br-t">30</span><span class="breaker-timer-label">sec</span></div></div>
        <div class="breaker-nudge"><span class="breaker-nudge-icon">📊</span><span class="breaker-nudge-text" id="br-n">${A.esc(facts[0])}</span></div></div>
      <div class="breaker-decision-area"><button class="breaker-hold-btn" id="br-hold">Hold — review the thesis instead</button><button class="breaker-confirm-sell-btn" id="br-sell" disabled>Confirm sell (paper)</button></div></div></div>`);
    let i = 0;
    const tm = setInterval(() => {
      left--; A.$('#br-t').textContent = left;
      if (left % 5 === 0) A.$('#br-n').textContent = facts[++i % facts.length];
      if (left <= 0) { clearInterval(tm); A.$('#br-sell').disabled = false; }
    }, 1000);
    const close = (msg) => { clearInterval(tm); A.html('#br-modal', `<div class="breaker-outcome ${msg[0]}"><div class="breaker-outcome-title">${msg[1]}</div><div class="breaker-outcome-body">${msg[2]}</div></div>`); };
    A.$('#br-hold').onclick = () => close(['held', '🧘 Position held', 'Decision logged for the client file. Schedule a thesis review rather than reacting to price alone.']);
    A.$('#br-sell').onclick = () => close(['sold', 'Sell confirmed (paper)', 'Paper decision recorded after the cool-down. ARVIA does not execute trades.']);
  }

  decode(); sim(); breaker();
})();
