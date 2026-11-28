const root = document.getElementById('hana');
const focus = root.dataset.focus || '';
const MODEL_PATH = root.dataset.modelPath, MS_PATH = root.dataset.motionsyncPath;
const $ = (s) => document.querySelector(s);
let app, model, motionSync, audioCtx, audioEl, controller, mouthTimer;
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

function stopSpeaking() {
  if (audioEl) { audioEl.pause(); audioEl.src = ''; audioEl = null; }
  if (motionSync) { try { motionSync.reset(); } catch (e) { /* */ } }
  if (window.speechSynthesis) speechSynthesis.cancel();
  clearInterval(mouthTimer); setMouth(0); status('');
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
    const src = audioCtx.createMediaElementSource(audioEl);
    const dest = audioCtx.createMediaStreamDestination();
    src.connect(dest); src.connect(audioCtx.destination);
    if (motionSync) await motionSync.play(dest.stream);
    else mouthTimer = setInterval(() => setMouth(0.2 + Math.random() * 0.7), 90);
    audioEl.onended = stopSpeaking;
    await audioEl.play();
    $('#tts-status').textContent = 'voice: neural (Edge-TTS)';
    status('speaking');
  } catch (e) {
    if (!window.speechSynthesis) return;
    const u = new SpeechSynthesisUtterance(clean);
    u.lang = 'en-IN'; u.rate = 1.02;
    const v = speechSynthesis.getVoices().find((x) => /en-IN|female|zira|samantha/i.test(x.name + x.lang));
    if (v) u.voice = v;
    u.onstart = () => { status('speaking'); mouthTimer = setInterval(() => setMouth(0.15 + Math.random() * 0.75), 90); };
    u.onend = u.onerror = () => { clearInterval(mouthTimer); setMouth(0); status(''); };
    speechSynthesis.speak(u);
    $('#tts-status').textContent = 'voice: browser speech';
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

async function send(text) {
  text = (text || $('#input').value).trim();
  if (!text) return;
  $('#input').value = '';
  stopSpeaking();
  messages.push({ role: 'user', content: text });
  addMsg('user', A.esc(text));
  const bubble = addMsg('bot', '<span class="spinner"></span>');
  $('#send').style.display = 'none'; $('#stop').style.display = '';
  controller = new AbortController();
  let full = '', mode = 'llm';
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
          if (j.mode) mode = j.mode;
          if (j.message?.content) { full += j.message.content; bubble.innerHTML = render(full); $('#history').scrollTop = 1e9; }
        } catch (e) { /* partial line */ }
      }
    }
  } catch (e) {
    if (e.name !== 'AbortError') full = full || 'Sorry — I could not reach the ARVIA server (' + e.message + ').';
  }
  bubble.innerHTML = render(full || '…') + `<div class="meta">${mode === 'offline' ? 'offline mode · data-grounded template (start Ollama for conversation)' : 'LLM answer grounded in ARVIA data'} · not investment advice</div>`;
  messages.push({ role: 'assistant', content: full });
  $('#send').style.display = ''; $('#stop').style.display = 'none';
  speak(full);
}

$('#send').onclick = () => send();
$('#stop').onclick = () => { controller?.abort(); stopSpeaking(); };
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
}
loadAvatar();
