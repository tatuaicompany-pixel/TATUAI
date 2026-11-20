// Harness da captura automática, executado no navegador REAL contra o backend real (ver docs/engineering/testing.md).
// Gera "quadros de câmera" sintéticos (papel com texto sobre uma mesa) com degradações controladas e:
//   calibrate()        → métricas por condição (base dos limiares de CAPTURE_DEFAULTS)
//   dedupStudy()       → distâncias do hash perceptual: mesma página × páginas diferentes
//   controllerTests()  → asserções do controlador (presença, desfoque, inclinação, luz, movimento, estabilidade,
//                        duplicata, nova página, pausa, fila cheia)
//   installFakeCamera(scenario) → substitui getUserMedia por um stream de canvas (câmera simulada para o E2E)
// Uso: `const h = await import("/__e2e__/capture_harness.js"); await h.runAll()`.

const core = await import("/assets/js/capture-core.js");

const LOREM = ("O reconhecimento de documentos pela câmera deve aguardar que a página fique parada e nítida antes da " +
  "captura. Cada página capturada segue para o motor de OCR local e o resultado aparece na ordem em que foi " +
  "fotografada. A revisão inteligente só corrige trechos com indícios de erro e preserva sempre o texto original. " +
  "Relatório anual de atividades da biblioteca municipal com acervo histórico e programas de leitura acessível.").split(" ");

function rng(seed) {
  let s = seed >>> 0 || 1;
  return () => { s ^= s << 13; s ^= s >>> 17; s ^= s << 5; return ((s >>> 0) % 100000) / 100000; };
}

// Quadro sintético: mesa texturizada + folha (com sombra) + parágrafos com quebras dependentes da semente.
export function makeFrame({ width = 1280, height = 720, seed = 1, paper = 0.55, angle = 0, blur = 0, brightness = 1,
  shiftX = 0, shiftY = 0, glare = 0, noise = 3, document = true, fontPx = 15, noiseSeed = 0 } = {}) {
  const canvas = Object.assign(window.document.createElement("canvas"), { width, height });
  const ctx = canvas.getContext("2d");
  const r = rng(seed);
  const t = rng(seed * 7919 + 11); // textura da mesa: fixa por semente (a cena não muda entre quadros)
  const n = rng(seed * 7919 + Math.round(shiftX * 13 + shiftY * 31 + brightness * 97 + blur * 7) + 11 + noiseSeed * 104729);
  ctx.fillStyle = "#5b4a3c";
  ctx.fillRect(0, 0, width, height);
  for (let i = 0; i < 400; i += 1) { // textura da mesa
    ctx.fillStyle = `rgba(${40 + t() * 40},${30 + t() * 30},${20 + t() * 20},0.25)`;
    ctx.fillRect(t() * width, t() * height, 2 + t() * 30, 1 + t() * 3);
  }
  if (document) {
    const pw = Math.sqrt(paper * width * height * (0.75));
    const ph = pw / 0.75;
    const scale = Math.min(1, (height * 0.98) / ph);
    const w = pw * scale;
    const h = ph * scale;
    ctx.save();
    ctx.translate(width / 2 + shiftX, height / 2 + shiftY);
    ctx.rotate((angle * Math.PI) / 180);
    ctx.fillStyle = "rgba(0,0,0,0.35)";
    ctx.fillRect(-w / 2 + 6, -h / 2 + 6, w, h);
    ctx.fillStyle = "#f4f2ec";
    ctx.fillRect(-w / 2, -h / 2, w, h);
    ctx.fillStyle = "#1d1d1d";
    ctx.font = `${fontPx}px Georgia, serif`;
    let y = -h / 2 + fontPx * 2.4;
    const left = -w / 2 + fontPx * 2;
    const right = w / 2 - fontPx * 2;
    let word = Math.floor(r() * LOREM.length);
    while (y < h / 2 - fontPx * 2) {
      if (r() < 0.12) { y += fontPx * 1.4; continue; } // parágrafo
      let x = left + (r() < 0.2 ? fontPx * 2 : 0);
      const lineEnd = right - r() * w * 0.35;
      while (x < lineEnd) {
        const text = LOREM[word % LOREM.length];
        word += 1 + Math.floor(r() * 3);
        const tw = ctx.measureText(`${text} `).width;
        if (x + tw > right) break;
        ctx.fillText(text, x, y);
        x += tw;
      }
      y += fontPx * 1.45;
    }
    ctx.restore();
  }
  if (glare > 0) {
    const g = ctx.createRadialGradient(width * 0.55, height * 0.45, 5, width * 0.55, height * 0.45, width * 0.18 * glare);
    g.addColorStop(0, "rgba(255,255,255,1)");
    g.addColorStop(0.6, "rgba(255,255,255,0.95)");
    g.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, width, height);
  }
  // óptica e sensor: desfoque, exposição e ruído
  const out = Object.assign(window.document.createElement("canvas"), { width, height });
  const o = out.getContext("2d");
  o.filter = `${blur ? `blur(${blur}px) ` : ""}brightness(${brightness})`;
  o.drawImage(canvas, 0, 0);
  o.filter = "none";
  if (noise) {
    const img = o.getImageData(0, 0, width, height);
    for (let i = 0; i < img.data.length; i += 4) {
      const v = (n() + n() + n() - 1.5) * noise * 2;
      img.data[i] += v; img.data[i + 1] += v; img.data[i + 2] += v;
    }
    o.putImageData(img, 0, 0);
  }
  return out;
}

export function measure(canvas, previousGray = null, sampler = core.createSampler(core.CAPTURE_DEFAULTS)) {
  const { analysis, detail } = sampler(canvas, canvas.width, canvas.height);
  return core.analyzeFrame(analysis, detail, previousGray);
}

const round = (v, d = 1) => (v === null || v === undefined ? null : Math.round(v * 10 ** d) / 10 ** d);

function summary(m) {
  return { present: core.documentPresent(m, core.CAPTURE_DEFAULTS), brightness: round(m.brightness), contrast: round(m.contrast),
    sharpness: round(m.sharpness, 0), edgeDensity: round(m.edgeDensity, 3), docArea: round(m.docArea, 2),
    skew: m.skewDeg, glare: round(m.glare, 3), motion: round(m.motion, 2),
    issues: core.qualityIssues(m, core.CAPTURE_DEFAULTS) };
}

export function calibrate() {
  const conditions = {
    "boa (3 sementes)": [1, 2, 3].map((seed) => ({ seed })),
    "boa, fonte pequena 11px": [{ fontPx: 11 }],
    "boa, fonte grande 20px": [{ fontPx: 20 }],
    "ruído forte do sensor (σ≈8)": [{ noise: 8 }],
    "desfoque 1px": [{ blur: 1 }], "desfoque 1,5px": [{ blur: 1.5 }], "desfoque 2px": [{ blur: 2 }],
    "desfoque 3px": [{ blur: 3 }], "desfoque 5px": [{ blur: 5 }],
    "escuro (×0,35)": [{ brightness: 0.35 }], "pouca luz (×0,6)": [{ brightness: 0.6 }],
    "superexposto (×1,6)": [{ brightness: 1.6 }], "reflexo forte": [{ glare: 1.4 }],
    "inclinado 5°": [{ angle: 5 }], "inclinado 10°": [{ angle: 10 }], "inclinado 20°": [{ angle: 20 }],
    "inclinado 30°": [{ angle: 30 }],
    "documento distante (8% do quadro)": [{ paper: 0.08, fontPx: 7 }],
    "documento médio (25%)": [{ paper: 0.25, fontPx: 10 }],
    "sem documento (só a mesa)": [{ document: false }],
  };
  const report = {};
  for (const [name, variants] of Object.entries(conditions)) {
    report[name] = variants.map((options) => summary(measure(makeFrame(options))));
  }
  // movimento: diferença entre quadros consecutivos (mesma página) com deslocamento e com câmera parada
  const motion = {};
  const base = measure(makeFrame({ seed: 4 }));
  for (const [label, opts] of [["parado, ruído novo σ3", { noiseSeed: 1 }], ["parado, ruído novo σ8", { noiseSeed: 2, noise: 8 }],
    ["1px", { shiftX: 1 }], ["2px", { shiftX: 2 }], ["4px", { shiftX: 4 }], ["8px", { shiftX: 8 }], ["16px", { shiftX: 16 }],
    ["32px", { shiftX: 32 }], ["luz +10%", { brightness: 1.1, noiseSeed: 3 }]]) {
    motion[label] = round(measure(makeFrame({ seed: 4, ...opts }), base.gray).motion, 2);
  }
  return { thresholds: { ...core.CAPTURE_DEFAULTS }, conditions: report, motion };
}

export function dedupStudy() {
  const sameVariants = [{ shiftX: 6 }, { shiftY: -8 }, { brightness: 0.85 }, { brightness: 1.12 }, { angle: 2 },
    { noise: 6 }, { shiftX: -10, brightness: 0.9 }, { paper: 0.5 }, { paper: 0.6 }, { blur: 1 }];
  const same = [];
  const different = [];
  for (const seed of [11, 12, 13, 14, 15]) {
    const ref = measure(makeFrame({ seed })).hash;
    for (const v of sameVariants) same.push(core.hammingDistance(ref, measure(makeFrame({ seed, ...v })).hash));
  }
  const hashes = [21, 22, 23, 24, 25, 26, 27, 28].map((seed) => measure(makeFrame({ seed })).hash);
  for (let i = 0; i < hashes.length; i += 1) for (let j = i + 1; j < hashes.length; j += 1) different.push(core.hammingDistance(hashes[i], hashes[j]));
  const stats = (list) => ({ min: Math.min(...list), max: Math.max(...list), mean: round(list.reduce((a, b) => a + b, 0) / list.length) });
  return { bits: 256, same_page: stats(same), different_pages: stats(different), same, different };
}

function check(results, name, condition, detail = "") {
  results.push({ name, ok: Boolean(condition), detail });
}

// Sequência de quadros pelo controlador, com relógio simulado (sem esperar tempo real).
function feed(controller, frames, { stepMs = 125, start = 0, context = {} } = {}) {
  let previous = null;
  let now = start;
  const out = [];
  for (const frame of frames) {
    const m = measure(frame, previous);
    previous = m.gray;
    out.push(controller.update(m, now, context));
    now += stepMs;
  }
  return { out, now };
}

export function controllerTests() {
  const results = [];
  const page = (opts = {}) => makeFrame({ seed: 31, ...opts });
  const repeat = (frame, count) => Array.from({ length: count }, () => frame);
  // documento presente e estável → exatamente uma captura
  let c = new core.CaptureController();
  let r = feed(c, repeat(page(), 16));
  check(results, "documento estável dispara uma única captura", r.out.filter((s) => s.trigger).length === 1,
    r.out.map((s) => s.state).join(","));
  check(results, "captura só depois do tempo mínimo de estabilidade",
    r.out.findIndex((s) => s.trigger) * 125 >= core.CAPTURE_DEFAULTS.minStableMs);
  // mesma página continua diante da câmera → não captura de novo
  r = feed(c, repeat(page({ shiftX: 3 }), 40), { start: r.now });
  check(results, "mesma página parada não é capturada de novo", r.out.every((s) => !s.trigger),
    [...new Set(r.out.map((s) => s.state))].join(","));
  // página retirada e outra colocada → nova captura
  r = feed(c, [...repeat(makeFrame({ document: false }), 6), ...repeat(makeFrame({ seed: 77 }), 16)], { start: r.now + 3000 });
  check(results, "nova página após retirar a anterior é capturada", r.out.filter((s) => s.trigger).length === 1);
  // a primeira página volta → duplicata evitada
  r = feed(c, [...repeat(makeFrame({ document: false }), 6), ...repeat(page({ shiftY: 5 }), 16)], { start: r.now + 3000 });
  check(results, "página já capturada recolocada é reconhecida como duplicata",
    r.out.some((s) => s.state === "duplicate") && r.out.every((s) => !s.trigger), [...new Set(r.out.map((s) => s.state))].join(","));
  check(results, "contador de duplicatas evitadas", c.stats.duplicatesAvoided >= 1, String(c.stats.duplicatesAvoided));
  // sem documento
  c = new core.CaptureController();
  r = feed(c, repeat(makeFrame({ document: false }), 20));
  check(results, "sem documento: procura e não captura", r.out.every((s) => s.state === "searching" && !s.trigger));
  // desfocado, inclinado, escuro, reflexo → ajustar, sem captura
  for (const [label, opts, issue] of [["desfocado", { blur: 4 }, "blurry"], ["inclinado 30°", { angle: 30 }, "skewed"],
    ["escuro", { brightness: 0.35 }, "dark"], ["reflexo", { glare: 1.4 }, "glare"]]) {
    c = new core.CaptureController();
    r = feed(c, repeat(page(opts), 20));
    check(results, `${label}: pede ajuste e não captura`,
      r.out.every((s) => !s.trigger) && r.out.some((s) => s.issues.includes(issue)),
      [...new Set(r.out.flatMap((s) => [s.state, ...s.issues]))].join(","));
  }
  // movimento contínuo → não captura
  c = new core.CaptureController();
  r = feed(c, Array.from({ length: 24 }, (_, i) => page({ shiftX: (i % 2 ? 1 : -1) * 14, shiftY: i * 2 })));
  check(results, "documento em movimento: pede para segurar firme e não captura",
    r.out.every((s) => !s.trigger) && r.out.some((s) => s.state === "moving"));
  // pausa e fila cheia
  c = new core.CaptureController();
  r = feed(c, repeat(page(), 16), { context: { paused: true } });
  check(results, "pausado: nunca captura", r.out.every((s) => s.state === "paused" && !s.trigger));
  c = new core.CaptureController();
  r = feed(c, repeat(page(), 16), { context: { queueFull: true } });
  check(results, "fila cheia: espera sem capturar", r.out.every((s) => !s.trigger) && r.out.some((s) => s.state === "waiting"));
  // hash e similaridade de texto
  check(results, "distância de Hamming de hashes idênticos é zero", core.hammingDistance("ff00", "ff00") === 0);
  check(results, "texto idêntico tem similaridade 1", core.textSimilarity("a b c d e", "a b c d e") === 1);
  check(results, "textos diferentes têm similaridade baixa",
    core.textSimilarity("o gato subiu no telhado ontem à noite", "a reunião terminou cedo por causa da chuva") < 0.2);
  return { passed: results.filter((x) => x.ok).length, failed: results.filter((x) => !x.ok), total: results.length, results };
}

// Câmera simulada: getUserMedia devolve um stream de canvas que percorre o roteiro (quadros por segundo).
export function installFakeCamera(scenario, { fps = 15, width = 1280, height = 720 } = {}) {
  const canvas = Object.assign(window.document.createElement("canvas"), { width, height });
  const ctx = canvas.getContext("2d");
  let step = 0;
  let timer = null;
  const frames = scenario.map((s) => ({ canvas: makeFrame({ width, height, ...s.frame }), ms: s.ms }));
  const draw = () => {
    let t = step * (1000 / fps);
    let frame = frames[frames.length - 1];
    for (const f of frames) { if (t < f.ms) { frame = f; break; } t -= f.ms; }
    ctx.drawImage(frame.canvas, 0, 0);
    step += 1;
  };
  const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  const originalEnum = navigator.mediaDevices.enumerateDevices.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async () => {
    draw();
    timer = window.setInterval(draw, 1000 / fps);
    const stream = canvas.captureStream(fps);
    for (const track of stream.getVideoTracks()) {
      track.getSettings = () => ({ deviceId: "fake-camera", width, height });
    }
    return stream;
  };
  navigator.mediaDevices.enumerateDevices = async () => [{ kind: "videoinput", deviceId: "fake-camera", label: "Câmera simulada (teste)" }];
  return { restore() { window.clearInterval(timer); navigator.mediaDevices.getUserMedia = original; navigator.mediaDevices.enumerateDevices = originalEnum; } };
}

export async function runAll() {
  return { calibration: calibrate(), dedup: dedupStudy(), controller: controllerTests() };
}
