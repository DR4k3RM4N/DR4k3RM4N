// src/live-assistant.js — Asistente de producción
// Escucha el audio de la computadora, lo transcribe con Groq y mantiene con Gemini una lista de
// preguntas para el chat del live que se va renovando según lo que se está hablando.
// No envía nada a TikTok: la persona elige una pregunta, la copia y la manda a mano.
(function () {
  const TICK_MS = 100;               // cada cuánto se mide el volumen
  const SEGMENT_SEC = 30;            // duración de cada pedazo de audio que se manda a transcribir
  const KEEP_TRANSCRIPT_MIN = 10;    // minutos de transcripción que se conservan
  const MAX_USED = 30;               // preguntas usadas que se recuerdan para no repetirlas
  const MAX_SILENT_REFRESHES = 3;    // renovaciones seguidas sin que se oiga nada; luego se pausan
  const RMS_SILENCE = 0.008;         // por debajo de este volumen se considera silencio
  // Frases que Whisper inventa cuando le llega ruido casi mudo.
  const HALLUCINATION = /amara\.org|subt[ií]tulos (realizados )?por/i;

  const settings = { silenceSec: 8, gapSec: 30 };

  let running = false;
  let stream = null, track = null, audioCtx = null, analyser = null, samples = null;
  let tickTimer = 0, segTimer = 0, recorder = null, segChunks = [];
  let segPeak = 0;                   // volumen más alto del pedazo que se está grabando
  let silenceStart = 0;
  let lastRefreshAt = -Infinity;
  let contextDirty = false;          // llegó transcripción nueva desde la última renovación
  let heardSinceRefresh = true, silentRefreshes = 0;
  let busy = false;
  let hovering = false;              // con el mouse sobre la lista no se cambia, para no moverla mientras eliges
  let pending = null;                // lista nueva que llegó mientras el mouse estaba encima
  let transcript = [];               // { t, text }
  let questions = [];                // { id, text, isNew }
  let used = [];                     // { t, text }, la más reciente primero
  let discarded = [];                // textos quitados con ✕: tampoco se vuelven a proponer
  let updatedAt = 0;

  const $ = (id) => document.getElementById(id);
  const isMac = window.app && window.app.info && window.app.info.platform === 'darwin';
  const hhmm = (t) => new Date(t).toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit', hour12: false });
  // Quita el "Error invoking remote method…" que agrega Electron a los errores del proceso principal.
  const cleanError = (err) => String((err && err.message) || err).replace(/^Error invoking remote method '[^']+': (Error: )?/, '');

  // ---------- Estado visible ----------
  function paintState() {
    let text, kind;
    if (busy) { text = 'Actualizando preguntas…'; kind = 'busy'; }
    else if (!running) { text = 'Detenido'; kind = 'off'; }
    else if (silentRefreshes >= MAX_SILENT_REFRESHES) { text = 'No se oye nada: lista en pausa'; kind = 'paused'; }
    else { text = 'Escuchando…'; kind = 'on'; }
    const el = $('assistantState');
    el.textContent = text;
    el.dataset.kind = kind;
    $('assistantToggle').textContent = running ? 'Detener escucha' : 'Iniciar escucha';
    $('assistantToggle').classList.toggle('primary', !running);
    $('assistantRefresh').disabled = busy;
  }
  function setMeta(text, isError) {
    const el = $('assistantMeta');
    el.textContent = text;
    el.classList.toggle('error', !!isError);
  }
  let keysText = '—';
  function showKeys() { setMeta(keysText); }

  // ---------- Configuración ----------
  async function refreshConfigUI() {
    const cfg = await window.app.assistantGetConfig();
    $('assistantGroq').value = cfg.groqKey || '';
    $('assistantGemini').value = cfg.geminiKey || '';
    $('assistantBrand').value = cfg.brandContext || '';
    settings.silenceSec = cfg.silenceSec || settings.silenceSec;
    settings.gapSec = cfg.gapSec || settings.gapSec;
    $('assistantSilence').value = settings.silenceSec;
    $('assistantGap').value = settings.gapSec;
    keysText = `Groq: ${cfg.hasGroq ? '✓' : '✗ falta la clave'} · Gemini: ${cfg.hasGemini ? '✓' : '✗ falta la clave'}`;
    showKeys();
    // Sin claves, la configuración se abre sola para que se vea qué falta.
    if (!cfg.hasGroq || !cfg.hasGemini) $('assistantConfig').open = true;
  }

  async function saveConfig() {
    readNumbers();
    try {
      await window.app.assistantSetConfig({
        groqKey: $('assistantGroq').value,
        geminiKey: $('assistantGemini').value,
        brandContext: $('assistantBrand').value,
        silenceSec: settings.silenceSec,
        gapSec: settings.gapSec,
      });
      await refreshConfigUI();
      setMeta(keysText + ' · guardado ✓');
      setTimeout(showKeys, 2000);
    } catch (err) {
      setMeta('No se pudo guardar: ' + cleanError(err), true);
    }
  }

  function readNumbers() {
    const clamp = (v, min, max, def) => Math.min(max, Math.max(min, Math.round(Number(v)) || def));
    settings.silenceSec = clamp($('assistantSilence').value, 3, 60, 8);
    settings.gapSec = clamp($('assistantGap').value, 10, 300, 30);
    $('assistantSilence').value = settings.silenceSec;
    $('assistantGap').value = settings.gapSec;
  }

  // ---------- Escucha ----------
  async function startListening() {
    if (isMac) {
      setMeta('En Mac todavía no se puede escuchar el audio de la computadora. Puedes usar ↻ Actualizar con el contexto de marca.', true);
      return;
    }
    try {
      // El proceso principal responde con el audio de todo el sistema (loopback), sin preguntar.
      stream = await navigator.mediaDevices.getDisplayMedia({
        video: true,
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      });
      stream.getVideoTracks().forEach((t) => { t.stop(); stream.removeTrack(t); });
      track = stream.getAudioTracks()[0];
      if (!track) throw new Error('No llegó el audio de la computadora.');
      track.addEventListener('ended', () => { if (running) { stopListening(); setMeta('Se cortó la captura de audio. Pulsa Iniciar escucha otra vez.', true); } });

      audioCtx = new AudioContext();
      const src = audioCtx.createMediaStreamSource(new MediaStream([track]));
      analyser = audioCtx.createAnalyser();
      analyser.fftSize = 2048;
      samples = new Float32Array(analyser.fftSize);
      src.connect(analyser);

      running = true;
      silenceStart = 0;
      heardSinceRefresh = true;
      silentRefreshes = 0;
      startSegment();
      // setInterval y no requestAnimationFrame: así sigue midiendo con la app minimizada o tapada.
      tickTimer = setInterval(tick, TICK_MS);
      paintState();
      showKeys();
      // Primera lista de inmediato, con el contexto de marca, para no empezar en blanco.
      if (!questions.length) refresh('start');
    } catch (err) {
      cleanup();
      paintState();
      setMeta('No se pudo escuchar el audio: ' + cleanError(err), true);
    }
  }

  function stopListening() {
    running = false;
    clearInterval(tickTimer);
    clearTimeout(segTimer);
    // Se manda a transcribir lo último que se alcanzó a grabar.
    if (recorder && recorder.state !== 'inactive') finishSegment(recorder, segChunks, segPeak);
    cleanup();
    $('assistantLevel').style.transform = 'scaleX(0)';
    paintState();
  }

  function cleanup() {
    clearInterval(tickTimer);
    clearTimeout(segTimer);
    recorder = null;
    try { if (audioCtx) audioCtx.close(); } catch {}
    try { if (stream) stream.getTracks().forEach((t) => t.stop()); } catch {}
    stream = track = audioCtx = analyser = samples = null;
  }

  // Cada pedazo se graba con un MediaRecorder nuevo. Con un solo MediaRecorder y start(30000),
  // solo el primer pedazo trae la cabecera del archivo y Groq rechaza todos los demás.
  function startSegment() {
    const chunks = [];
    const rec = new MediaRecorder(new MediaStream([track]), { mimeType: 'audio/webm;codecs=opus', audioBitsPerSecond: 32000 });
    rec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
    rec.start();
    recorder = rec;
    segChunks = chunks;
    segPeak = 0;
    segTimer = setTimeout(() => {
      finishSegment(rec, chunks, segPeak);
      if (running) startSegment();
    }, SEGMENT_SEC * 1000);
  }

  function finishSegment(rec, chunks, peak) {
    rec.onstop = () => {
      // Si todo el pedazo fue silencio no se manda: ahorra uso y evita frases inventadas.
      if (peak < RMS_SILENCE) return;
      transcribe(new Blob(chunks, { type: 'audio/webm' }));
    };
    try { rec.stop(); } catch {}
  }

  async function transcribe(blob) {
    if (blob.size < 2000) return;
    try {
      const bytes = new Uint8Array(await blob.arrayBuffer());
      const { text } = await window.app.assistantTranscribe({ bytes });
      if (!text || text.length < 3 || HALLUCINATION.test(text)) return;
      transcript.push({ t: Date.now(), text });
      const cutoff = Date.now() - KEEP_TRANSCRIPT_MIN * 60000;
      transcript = transcript.filter((x) => x.t > cutoff);
      renderTranscript();
      contextDirty = true; // la plática avanzó: la lista se renueva en cuanto toque
      if (!busy) showKeys();
    } catch (err) {
      setMeta('Transcripción: ' + cleanError(err), true);
    }
  }

  function tick() {
    if (!running || !analyser) return;
    analyser.getFloatTimeDomainData(samples);
    let sum = 0;
    for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
    const rms = Math.sqrt(sum / samples.length);
    if (rms > segPeak) segPeak = rms;
    paintLevel(rms);

    const now = performance.now();
    if (rms >= RMS_SILENCE) {
      silenceStart = 0;
      if (!heardSinceRefresh || silentRefreshes) {
        heardSinceRefresh = true;
        silentRefreshes = 0;
        paintState();
      }
    } else if (!silenceStart) {
      silenceStart = now;
    }

    if (busy || hovering || (now - lastRefreshAt) / 1000 < settings.gapSec) return;
    if (contextDirty) { refresh('context'); return; }
    const silentSec = silenceStart ? (now - silenceStart) / 1000 : 0;
    if (silentSec >= settings.silenceSec && silentRefreshes < MAX_SILENT_REFRESHES) {
      // Si no se ha oído nada desde la última renovación por silencio, cuenta como "a ciegas".
      silentRefreshes = heardSinceRefresh ? 1 : silentRefreshes + 1;
      heardSinceRefresh = false;
      refresh('silence');
    }
  }

  // Medidor de volumen: escala de raíz cuadrada para que la voz normal quede a media barra.
  const levelPos = (rms) => Math.min(1, Math.sqrt(rms / 0.25));
  function paintLevel(rms) {
    const el = $('assistantLevel');
    el.style.transform = `scaleX(${levelPos(rms).toFixed(3)})`;
    el.classList.toggle('loud', rms >= RMS_SILENCE);
  }

  // ---------- Lista de preguntas ----------
  async function refresh(reason) {
    if (busy) return;
    busy = true;
    contextDirty = false;
    lastRefreshAt = performance.now();
    paintState();
    try {
      const silent = running && silenceStart ? (performance.now() - silenceStart) / 1000 : 0;
      const { questions: list } = await window.app.assistantQuestions({
        reason,
        silenceSec: Math.round(silent),
        transcript: transcript.map((x) => x.text).join(' '),
        current: questions.map((q) => q.text),
        avoid: used.map((u) => u.text).concat(discarded),
      });
      if (list && list.length) {
        if (hovering) pending = list; else applyList(list);
      }
      showKeys();
    } catch (err) {
      setMeta('Preguntas: ' + cleanError(err), true);
    } finally {
      busy = false;
      lastRefreshAt = performance.now();
      paintState();
    }
  }

  function applyList(list) {
    const before = new Set(questions.map((q) => q.text));
    const avoid = new Set(used.map((u) => u.text).concat(discarded));
    questions = list.filter((text) => !avoid.has(text))
      .map((text) => ({ id: crypto.randomUUID(), text, isNew: before.size > 0 && !before.has(text) }));
    updatedAt = Date.now();
    renderQuestions();
  }

  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return; } catch {}
    const ta = document.createElement('textarea');
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    ta.remove();
  }

  // Clic en una pregunta: se copia, se marca como usada y sale de la lista.
  async function pick(q, li) {
    await copyText(q.text);
    li.classList.add('copied');
    li.querySelector('.assistant-q-text').textContent = '✓ Copiada: pégala en el chat';
    used.unshift({ t: Date.now(), text: q.text });
    if (used.length > MAX_USED) used.pop();
    setTimeout(() => {
      questions = questions.filter((x) => x.id !== q.id);
      // Con pocas preguntas en la lista, se pide una renovación en cuanto toque.
      if (questions.length <= 2) contextDirty = true;
      renderQuestions();
      renderUsed();
    }, 900);
  }

  function discard(q) {
    questions = questions.filter((x) => x.id !== q.id);
    discarded.unshift(q.text);
    if (discarded.length > MAX_USED) discarded.pop();
    if (questions.length <= 2) contextDirty = true;
    renderQuestions();
  }

  function renderQuestions() {
    const ol = $('assistantQuestions');
    ol.replaceChildren(...questions.map((q) => {
      const li = document.createElement('li');
      li.className = 'assistant-q' + (q.isNew ? ' is-new' : '');
      const text = document.createElement('button');
      text.className = 'assistant-q-text';
      text.title = 'Copiar y marcar como usada';
      text.textContent = q.text;
      text.onclick = () => pick(q, li);
      const x = document.createElement('button');
      x.className = 'assistant-q-x';
      x.title = 'Quitar de la lista';
      x.textContent = '✕';
      x.onclick = () => discard(q);
      li.append(text, x);
      return li;
    }));
    $('assistantQEmpty').hidden = questions.length > 0;
    $('assistantUpdated').textContent = updatedAt ? 'actualizada ' + hhmm(updatedAt) : '';
  }

  function renderUsed() {
    $('assistantUsedCount').textContent = used.length;
    $('assistantUsedBox').hidden = !used.length;
    $('assistantUsed').replaceChildren(...used.map((u) => {
      const li = document.createElement('li');
      const time = document.createElement('time');
      time.textContent = hhmm(u.t);
      li.append(time, ' ', u.text);
      return li;
    }));
  }

  function renderTranscript() {
    const el = $('assistantTranscript');
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
    el.replaceChildren(...transcript.map((x) => {
      const p = document.createElement('p');
      const time = document.createElement('time');
      time.textContent = hhmm(x.t);
      p.append(time, ' ', x.text);
      return p;
    }));
    el.classList.toggle('is-empty', !transcript.length);
    if (atBottom) el.scrollTop = el.scrollHeight;
  }

  // ---------- Arranque ----------
  function wire() {
    $('assistantToggle').onclick = () => (running ? stopListening() : startListening());
    $('assistantSave').onclick = saveConfig;
    $('assistantRefresh').onclick = () => refresh('manual');
    $('assistantSilence').onchange = readNumbers;
    $('assistantGap').onchange = readNumbers;
    const list = $('assistantQuestions');
    list.addEventListener('mouseenter', () => { hovering = true; });
    list.addEventListener('mouseleave', () => {
      hovering = false;
      if (pending) { applyList(pending); pending = null; }
    });
    // Marca en el medidor dónde empieza a contar como sonido.
    $('assistantThreshold').style.left = (levelPos(RMS_SILENCE) * 100).toFixed(1) + '%';
  }

  document.addEventListener('DOMContentLoaded', async () => {
    if (!window.app || !window.app.assistantGetConfig) return;
    wire();
    paintState();
    renderTranscript();
    renderQuestions();
    renderUsed();
    try { await refreshConfigUI(); } catch (err) { setMeta('No se pudo leer la configuración: ' + cleanError(err), true); }
  });
})();
