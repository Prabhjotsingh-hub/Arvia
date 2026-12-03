const root = document.getElementById('hana');
let focus = root.dataset.focus || '';
const MODEL_PATH = root.dataset.modelPath, MS_PATH = root.dataset.motionsyncPath;
const $ = (s) => document.querySelector(s);
let app, model, motionSync, audioCtx, audioEl, controller, mouthTimer;
let isPaused = false, isMuted = localStorage.getItem('arvia-hana-muted') === '1', lastChartKey = '';
const messages = [];

function status(t) { $('#speak-status').textContent = t ? '· ' + t : ''; }

async function loadAvatar() {
  try {
    const stage = $('#stage');
    app = new PIXI.Application({ view: $('#canvas'), autoStart: true, backgroundAlpha: 0, resizeTo: stage, antialias: true,
                                 resolution: window.devicePixelRatio || 1 });
    model = await PIXI.live2d.Live2DModel.from(MODEL_PATH, { autoInteract: false });
    model.anchor.set(0.5, 0.5);
    const fit = () => {
      model.x = stage.clientWidth / 2; model.y = stage.clientHeight * 0.55;
      model.scale.set(Math.min(stage.clientWidth / model.width, stage.clientHeight / model.height) * 1.0 * (model.scale.x || 1));
    };
    app.stage.addChild(model); fit(); window.addEventListener('resize', fit);
    try {
      const { MotionSync } = await import('../vendor/motionsync/stream.es.js');
      motionSync = new MotionSync(model.internalModel);
      await motionSync.loadMotionSyncFromUrl(MS_PATH);
    } catch (e) { console.warn('MotionSync unavailable, using simple mouth animation', e); motionSync = null; }
    status('ready');
  } catch (e) {
    console.error(e); status('avatar failed to load (' + e.message + ')');
  }
}

function setMouth(v) {
  try { model?.internalModel?.coreModel?.setParameterValueById('ParamMouthOpenY', v); } catch (e) { /* ignore */ }
}

function syncVoiceButtons(playing = false) {
  const p = $('#pause-voice'), m = $('#mute-voice');
  if (p) {
    p.disabled = !playing;
    p.textContent = isPaused ? '▶ Resume' : '⏸ Pause';
  }
  if (m) {
    m.textContent = isMuted ? '🔇 Unmute' : '🔊 Mute';
    m.classList.toggle('active-mute', isMuted);
  }
}

function stopSpeaking() {
  if (audioEl) { audioEl.pause(); audioEl.src = ''; audioEl = null; }
  if (motionSync) { try { motionSync.reset(); } catch (e) { /* */ } }
  if (window.speechSynthesis) speechSynthesis.cancel();
  clearInterval(mouthTimer); mouthTimer = null; isPaused = false;
  setMouth(0); status(''); syncVoiceButtons(false);
}

function speakable(md) {
  return md.replace(/```[\s\S]*?```/g, '').replace(/[*_#>`|]/g, '').replace(/\[(.*?)\]\(.*?\)/g, '$1')
           .replace(/₹/g, 'rupees ').replace(/\s+/g, ' ').trim().slice(0, 1400);
}

async function speak(text) {
  if (!$('#voice').checked || !text) return;
  stopSpeaking();
  const clean = speakable(text);
  try {
    const r = await fetch('/anchor/api/tts', { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': window.CSRF }, body: JSON.stringify({ text: clean }) });
    if (!r.ok) throw new Error('tts ' + r.status);
    const blob = await r.blob();
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    if (audioCtx.state === 'suspended') await audioCtx.resume();
    audioEl = new Audio(URL.createObjectURL(blob));
    audioEl.muted = isMuted;
    const src = audioCtx.createMediaElementSource(audioEl);
    const dest = audioCtx.createMediaStreamDestination();
    src.connect(dest); src.connect(audioCtx.destination);
    if (motionSync) await motionSync.play(dest.stream);
    else mouthTimer = setInterval(() => { if (!isPaused && !isMuted) setMouth(0.2 + Math.random() * 0.7); else setMouth(0); }, 90);
    audioEl.onended = stopSpeaking;
    await audioEl.play();
    $('#tts-status').textContent = isMuted ? 'voice: muted' : 'voice: neural (Edge-TTS)';
    status('speaking');
    syncVoiceButtons(true);
  } catch (e) {
    if (!window.speechSynthesis) return;
    const u = new SpeechSynthesisUtterance(clean);
    u.lang = 'en-IN'; u.rate = 1.02; u.volume = isMuted ? 0 : 1;
    const v = speechSynthesis.getVoices().find((x) => /en-IN|female|zira|samantha/i.test(x.name + x.lang));
    if (v) u.voice = v;
    u.onstart = () => {
      status('speaking'); syncVoiceButtons(true);
      mouthTimer = setInterval(() => { if (!isPaused && !isMuted) setMouth(0.15 + Math.random() * 0.75); else setMouth(0); }, 90);
    };
    u.onend = u.onerror = stopSpeaking;
    speechSynthesis.speak(u);
    $('#tts-status').textContent = isMuted ? 'voice: muted' : 'voice: browser speech';
  }
}

function addMsg(role, html) {
  const d = document.createElement('div');
  d.className = 'msg ' + (role === 'user' ? 'user' : 'bot');
  d.innerHTML = html;
  $('#history').appendChild(d);
  $('#history').scrollTop = 1e9;
  return d;
}
const render = (t) => (window.marked ? marked.parse(t) : A.esc(t).replace(/\n/g, '<br>'));

let chatChartSeq = 0;

function renderVisualCard(ctx, slot) {
  if (!ctx || !slot || !ctx.show_chart) return;
  const stocks = ctx.stocks || [];
  const market = ctx.market || null;
  const chartKey = stocks.length ? 'stocks:' + stocks.map((s) => s.symbol).join(',') : (market?.sectors?.length ? 'market' : '');
  if (!chartKey || chartKey === lastChartKey) return;
  lastChartKey = chartKey;
  if (stocks.length) {
    const cid = 'hana-chart-' + (++chatChartSeq);
    const rowsHtml = stocks.map((s) => {
      const f20 = s.forecasts?.['20d'] || {};
      const chgCls = s.changePct >= 0 ? 'up' : 'down';
      const sn = s.sentiment || { label: 'no news', score: 0, count: 0 };
      const snCls = sn.label === 'positive' ? 'pos' : sn.label === 'negative' ? 'neg' : '';
      return `<tr>
        <td><a href="/?symbol=${A.esc(s.symbol)}" style="color:var(--text);text-decoration:none"><b>${A.esc(s.symbol)}</b></a></td>
        <td class="num">${A.inr(s.close)} <span class="${chgCls} tiny">(${A.pct(s.changePct, 1)})</span></td>
        <td><span class="view-badge tier-${f20.signal_tier || 'balanced'}" style="font-size:12px">${A.esc(f20.signal_label || '—')}</span></td>
        <td class="num"><b>${f20.gauge_pct != null ? f20.gauge_pct + '/100' : '—'}</b></td>
        <td><span class="pill ${snCls}">${A.esc(sn.label)}${sn.count ? ' (' + sn.score + ')' : ''}</span></td>
        <td class="num">${f20.price_low != null ? A.inr(f20.price_low, 0) + '–' + A.inr(f20.price_high, 0) : '—'}</td>
      </tr>`;
    }).join('');
    const chipsHtml = stocks.map((s) => `<a class="pill" href="/?symbol=${A.esc(s.symbol)}" style="text-decoration:none;color:var(--accent)">Open ${A.esc(s.symbol)} →</a>`).join('');
    slot.innerHTML = `
      <div class="hana-visual-card">
        <div class="hana-chart-box"><canvas id="${cid}"></canvas></div>
        <div style="overflow-x:auto">
          <table class="data hana-mini-table">
            <thead><tr><th>Stock</th><th class="num">Close</th><th>20D Fused</th><th class="num">Score</th><th>Sentiment</th><th class="num">80% Range</th></tr></thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
        <div class="hana-context-chips">${chipsHtml}</div>
      </div>`;
    if (window.Chart) {
      A.chartDefaults();
      if (stocks.length >= 2) {
        new Chart(document.getElementById(cid), {
          type: 'bar',
          data: {
            labels: ['5D Score', '20D Score', '60D Score'],
            datasets: stocks.map((s, i) => ({
              label: s.symbol,
              data: [s.forecasts?.['5d']?.gauge_pct ?? 50, s.forecasts?.['20d']?.gauge_pct ?? 50, s.forecasts?.['60d']?.gauge_pct ?? 50],
              backgroundColor: ['#387ed1', '#4caf50', '#d4a017'][i % 3],
              borderRadius: 4,
            })),
          },
          options: { maintainAspectRatio: false, scales: { y: { min: 0, max: 100 } } },
        });
      } else {
        const s = stocks[0];
        const f5 = s.forecasts?.['5d'] || {}, f20 = s.forecasts?.['20d'] || {}, f60 = s.forecasts?.['60d'] || {};
        const path = [s.close, f5.central_price ?? s.close, f20.central_price ?? s.close, f60.central_price ?? s.close];
        const hi = [s.close, f5.price_high ?? s.close, f20.price_high ?? s.close, f60.price_high ?? s.close];
        const lo = [s.close, f5.price_low ?? s.close, f20.price_low ?? s.close, f60.price_low ?? s.close];
        const up = (f20.gauge_pct ?? 50) >= 54, dn = (f20.gauge_pct ?? 50) <= 46;
        const lineCol = up ? '#4caf50' : dn ? '#df514c' : '#387ed1';
        new Chart(document.getElementById(cid), {
          type: 'line',
          data: {
            labels: ['Today', '5D', '20D', '60D'],
            datasets: [
              { label: `${s.symbol} Predicted Price (₹)`, data: path, borderColor: lineCol, backgroundColor: lineCol, borderWidth: 2.5, tension: 0.25, pointRadius: 4 },
              { label: '80% High', data: hi, borderColor: 'rgba(76,175,80,0.55)', borderDash: [4, 4], borderWidth: 1.5, pointRadius: 0, fill: '+1', backgroundColor: 'rgba(56,126,209,0.08)' },
              { label: '80% Low', data: lo, borderColor: 'rgba(223,81,76,0.55)', borderDash: [4, 4], borderWidth: 1.5, pointRadius: 0 },
            ],
          },
          options: { maintainAspectRatio: false, interaction: { mode: 'index', intersect: false }, plugins: { tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${A.inr(c.parsed.y)}` } } } },
        });
      }
    }
    return;
  }

  if (market?.sectors?.length) {
    const cid = 'hana-chart-' + (++chatChartSeq);
    const pills = (market.indices || []).slice(0, 3).map((x) =>
      `<span class="pill ${x.changePct >= 0 ? 'pos' : 'neg'}">${A.esc(x.name)} ${A.pct(x.changePct, 2)}</span>`
    ).join('');
    slot.innerHTML = `
      <div class="hana-visual-card">
        <div class="hana-context-chips" style="margin-top:0;margin-bottom:8px">${pills}</div>
        <div class="hana-chart-box"><canvas id="${cid}"></canvas></div>
      </div>`;
    if (window.Chart) {
      A.chartDefaults();
      new Chart(document.getElementById(cid), {
        type: 'bar',
        data: {
          labels: market.sectors.map((x) => x.name),
          datasets: [{
            label: 'Sector Move %',
            data: market.sectors.map((x) => x.changePct),
            backgroundColor: market.sectors.map((x) => x.changePct >= 0 ? '#4caf50' : '#df514c'),
            borderRadius: 3,
          }],
        },
        options: { indexAxis: 'y', maintainAspectRatio: false, plugins: { legend: { display: false } } },
      });
    }
  }
}

function updateFollowUps(ctx) {
  const sug = $('#suggestions');
  if (!sug || !ctx?.stocks?.length) return;
  const s = ctx.stocks[0].symbol;
  const alt = s === 'RELIANCE' ? 'TCS' : 'RELIANCE';
  const prompts = [
    `What is the main risk for ${s}?`,
    `Compare ${s} and ${alt}`,
    `Which stocks look strongest today?`,
  ];
  sug.innerHTML = prompts.map((p) => `<button>${A.esc(p)}</button>`).join('');
  sug.querySelectorAll('button').forEach((b) => (b.onclick = () => send(b.textContent)));
}

async function send(text) {
  text = (text || $('#input').value).trim();
  if (!text) return;
  $('#input').value = '';
  stopSpeaking();
  messages.push({ role: 'user', content: text });
  addMsg('user', A.esc(text));
  const bubble = addMsg('bot', '<div class="hana-visual-slot"></div><div class="hana-text-slot"><span class="spinner"></span></div><div class="meta"></div>');
  const visualSlot = bubble.querySelector('.hana-visual-slot');
  const textSlot = bubble.querySelector('.hana-text-slot');
  const metaSlot = bubble.querySelector('.meta');
  $('#send').style.display = 'none'; $('#stop').style.display = '';
  controller = new AbortController();
  let full = '', mode = 'llm', lastCtx = null;
  try {
    const r = await fetch('/anchor/api/chat', { method: 'POST', signal: controller.signal, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': window.CSRF },
      body: JSON.stringify({ messages, symbol: focus }) });
    if (!r.ok) throw new Error((await r.json()).error || r.status);
    const reader = r.body.getReader(); const dec = new TextDecoder(); let buf = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
        if (!line) continue;
        try {
          const j = JSON.parse(line);
          if (j.context && !lastCtx) { lastCtx = j.context; renderVisualCard(lastCtx, visualSlot); $('#history').scrollTop = 1e9; }
          if (j.mode) mode = j.mode;
          if (j.message?.content) { full += j.message.content; textSlot.innerHTML = render(full); $('#history').scrollTop = 1e9; }
        } catch (e) { /* partial line */ }
      }
    }
  } catch (e) {
    if (e.name !== 'AbortError') full = full || 'Sorry — I could not reach the ARVIA server (' + e.message + ').';
  }
  textSlot.innerHTML = render(full || '…');
  metaSlot.textContent = `${mode === 'offline' ? 'offline mode · data-grounded template' : 'AI answer grounded in ARVIA data'} · not investment advice`;
  messages.push({ role: 'assistant', content: full });
  $('#send').style.display = ''; $('#stop').style.display = 'none';
  updateFollowUps(lastCtx);
  speak(full);
}

$('#send').onclick = () => send();
$('#stop').onclick = () => { controller?.abort(); stopSpeaking(); };
if ($('#reset-chat')) {
  $('#reset-chat').onclick = () => {
    controller?.abort();
    stopSpeaking();
    messages.length = 0;
    focus = '';
    lastChartKey = '';
    $('#history').innerHTML = `<div class="msg bot">Started a fresh chat. Ask me about today's market close, which stocks look strongest, or any specific NSE stock.</div>`;
    $('#suggestions').innerHTML = `
      <button>Which stocks look strongest today?</button>
      <button>Give me today's market close brief</button>
      <button>Compare Reliance and HDFC Bank forecasts</button>`;
    document.querySelectorAll('#suggestions button').forEach((b) => (b.onclick = () => send(b.textContent)));
    $('#input').focus();
  };
}
if ($('#pause-voice')) {
  $('#pause-voice').onclick = async () => {
    isPaused = !isPaused;
    if (audioEl) {
      if (isPaused) audioEl.pause();
      else { if (audioCtx?.state === 'suspended') await audioCtx.resume(); await audioEl.play(); }
    } else if (window.speechSynthesis) {
      if (isPaused) speechSynthesis.pause(); else speechSynthesis.resume();
    }
    if (isPaused) setMouth(0);
    status(isPaused ? 'paused' : 'speaking');
    syncVoiceButtons(true);
  };
}
if ($('#mute-voice')) {
  $('#mute-voice').onclick = () => {
    isMuted = !isMuted;
    localStorage.setItem('arvia-hana-muted', isMuted ? '1' : '0');
    if (audioEl) audioEl.muted = isMuted;
    if (isMuted) setMouth(0);
    syncVoiceButtons(Boolean(audioEl || window.speechSynthesis?.speaking));
  };
}
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && !isPaused && audioCtx?.state === 'suspended') audioCtx.resume().catch(() => {});
});
syncVoiceButtons(false);
$('#input').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } });
document.querySelectorAll('#suggestions button').forEach((b) => (b.onclick = () => send(b.textContent)));

A.api('/anchor/api/status').then((s) => {
  $('#llm-dot').className = 'status-dot ' + (s.online ? 'on' : 'off');
  $('#llm-status').textContent = s.online ? `Ollama online · ${s.configured}${s.models.includes(s.configured) ? '' : ' (model not pulled!)'}`
                                          : 'Ollama offline — data-grounded offline mode';
}).catch(() => {});

{
  const b = document.createElement('button'); b.textContent = `How does ${focus || 'TCS'} look over the next 20 days?`;
  b.onclick = () => send(b.textContent); $('#suggestions').prepend(b);
  const qs = new URLSearchParams(window.location.search);
  const customPrompt = qs.get('prompt');
  const hParam = qs.get('horizon') || '20';
  if (customPrompt) {
    $('#input').value = customPrompt;
    $('#input').focus();
  } else if (focus) {
    $('#input').value = `Explain ${focus} over the next ${hParam} trading days — what is the outlook, main risks, and recent news mood?`;
    $('#input').focus();
  }
}
loadAvatar();
