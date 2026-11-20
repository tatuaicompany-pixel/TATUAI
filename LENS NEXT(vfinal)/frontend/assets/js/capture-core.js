// Núcleo da captura automática (sem DOM): análise de quadros, hash perceptual, estabilidade e decisão de disparo.
// Usado por views/capture.js e pelo teste tests/e2e/capture_harness.js. Os limiares padrão foram calibrados com
// imagens sintéticas degradadas e com a câmera física (ver docs/architecture/capture.md §4); todos são ajustáveis.

export const CAPTURE_DEFAULTS = Object.freeze({
  analysisWidth: 320,        // largura da imagem de análise (px)
  analysisFps: 8,            // análises por segundo (o vídeo ao vivo não é afetado)
  detailWidth: 640,          // largura do recorte central usado para medir a nitidez
  minStableMs: 1200,         // tempo mínimo parado e com qualidade antes de capturar
  maxMotion: 3.0,            // diferença média entre quadros (escala 1/16) aceita como "parado"
  minSharpness: 400,         // variância do Laplaciano no recorte central
  minContrast: 28,           // desvio-padrão da luminância
  minBrightness: 55,         // média da luminância
  maxBrightness: 235,
  maxGlare: 0.08,            // fração de pixels estourados (≥ 250) dentro do documento
  minEdgeDensity: 0.02,      // fração de pixels de borda (texto) no quadro
  minDocArea: 0.2,           // área do retângulo do documento / área do quadro
  maxSkewDeg: 15,            // inclinação máxima das linhas de texto
  minVideoSide: 720,         // menor lado do vídeo (resolução mínima)
  cooldownMs: 2500,          // intervalo mínimo entre capturas automáticas
  duplicateDistance: 40,     // bits (de 256): até aqui é "o mesmo documento"
  changeDistance: 60,        // bits: a partir daqui a cena mudou e uma nova captura é permitida
  duplicateWindowMs: 10 * 60 * 1000,
  absentRearmMs: 400,        // documento fora de quadro por este tempo também permite nova captura
  maxQueue: 5,               // capturas aguardando OCR; acima disso a captura automática espera
  maxUploadFailures: 3,      // falhas seguidas de envio antes de pausar a captura automática
});

// ------------------------------------------------------------------------------------- amostragem
// Reduz um quadro (vídeo ou canvas) para a imagem de análise e recorta o centro para medir a nitidez.
// Os canvases são reaproveitados: nenhum quadro antigo fica acumulado na memória.
export function createSampler(config = CAPTURE_DEFAULTS) {
  const analysisCanvas = document.createElement("canvas");
  const detailCanvas = document.createElement("canvas");
  const a = analysisCanvas.getContext("2d", { willReadFrequently: true });
  const d = detailCanvas.getContext("2d", { willReadFrequently: true });
  return function sample(source, srcW, srcH) {
    const aw = config.analysisWidth;
    const ah = Math.max(1, Math.round((srcH / srcW) * aw));
    if (analysisCanvas.width !== aw || analysisCanvas.height !== ah) { analysisCanvas.width = aw; analysisCanvas.height = ah; }
    a.drawImage(source, 0, 0, aw, ah);
    const cw = Math.round(srcW / 2);
    const ch = Math.round(srcH / 2);
    const dw = Math.min(config.detailWidth, cw);
    const dh = Math.max(1, Math.round((ch / cw) * dw));
    if (detailCanvas.width !== dw || detailCanvas.height !== dh) { detailCanvas.width = dw; detailCanvas.height = dh; }
    d.drawImage(source, Math.round(srcW / 4), Math.round(srcH / 4), cw, ch, 0, 0, dw, dh);
    return { analysis: a.getImageData(0, 0, aw, ah), detail: d.getImageData(0, 0, dw, dh) };
  };
}

// ------------------------------------------------------------------------------------- imagem
export function toGray(rgba, width, height) {
  const gray = new Uint8ClampedArray(width * height);
  for (let i = 0, p = 0; p < gray.length; i += 4, p += 1) {
    gray[p] = (rgba[i] * 299 + rgba[i + 1] * 587 + rgba[i + 2] * 114) / 1000;
  }
  return gray;
}

function meanStd(gray) {
  let sum = 0;
  let sq = 0;
  for (let i = 0; i < gray.length; i += 1) { sum += gray[i]; sq += gray[i] * gray[i]; }
  const mean = sum / gray.length;
  return { mean, std: Math.sqrt(Math.max(0, sq / gray.length - mean * mean)) };
}

// Variância do Laplaciano (4-vizinhos): medida clássica de foco; cai com desfoque e movimento.
export function laplacianVariance(gray, width, height) {
  let sum = 0;
  let sq = 0;
  let n = 0;
  for (let y = 1; y < height - 1; y += 1) {
    for (let x = 1; x < width - 1; x += 1) {
      const i = y * width + x;
      const value = 4 * gray[i] - gray[i - 1] - gray[i + 1] - gray[i - width] - gray[i + width];
      sum += value; sq += value * value; n += 1;
    }
  }
  if (!n) return 0;
  const mean = sum / n;
  return sq / n - mean * mean;
}

// Reduz por média em blocos f×f (movimento medido em escala grossa: deslocamento da mão, não tremor de 1 px).
export function downsample(gray, width, height, factor) {
  const w = Math.floor(width / factor);
  const h = Math.floor(height / factor);
  const out = new Uint8ClampedArray(w * h);
  for (let y = 0; y < h; y += 1) {
    for (let x = 0; x < w; x += 1) {
      let sum = 0;
      for (let dy = 0; dy < factor; dy += 1) {
        const row = (y * factor + dy) * width + x * factor;
        for (let dx = 0; dx < factor; dx += 1) sum += gray[row + dx];
      }
      out[y * w + x] = sum / (factor * factor);
    }
  }
  return out;
}

// Inclinação das linhas de texto por perfil de projeção: projeta os pixels de tinta em retas de ângulo θ e escolhe o
// θ com o perfil mais "pontudo" (linhas de texto alinhadas). Medido no recorte central em alta resolução.
export function estimateSkew(gray, width, height, { maxAngle = 40, radius = 7, darker = 25 } = {}) {
  // "Tinta" = pixel mais escuro que a média da vizinhança (imagem integral): ignora áreas uniformes, como a mesa
  // ao redor do papel, que de outro modo dominariam a projeção.
  const W = width + 1;
  const integral = new Float64Array(W * (height + 1));
  for (let y = 0; y < height; y += 1) {
    let row = 0;
    for (let x = 0; x < width; x += 1) {
      row += gray[y * width + x];
      integral[(y + 1) * W + x + 1] = integral[y * W + x + 1] + row;
    }
  }
  const xs = [];
  const ys = [];
  const stride = Math.max(1, Math.round(Math.sqrt((width * height) / 60000)));
  // Só pontos de um disco central: a extensão da projeção é a mesma em qualquer ângulo (um retângulo favoreceria 0°).
  const disk = (Math.min(width, height) / 2 - radius) ** 2;
  for (let y = radius; y < height - radius; y += stride) {
    for (let x = radius; x < width - radius; x += stride) {
      if ((x - width / 2) ** 2 + (y - height / 2) ** 2 > disk) continue;
      const x0 = x - radius;
      const y0 = y - radius;
      const x1 = x + radius + 1;
      const y1 = y + radius + 1;
      const local = (integral[y1 * W + x1] - integral[y0 * W + x1] - integral[y1 * W + x0] + integral[y0 * W + x0])
        / ((x1 - x0) * (y1 - y0));
      if (gray[y * width + x] < local - darker) { xs.push(x - width / 2); ys.push(y - height / 2); }
    }
  }
  if (xs.length < 200) return null;
  const span = Math.ceil(Math.hypot(width, height));
  const bins = new Float64Array(span + 2);
  const score = (deg) => {
    bins.fill(0);
    const t = (deg * Math.PI) / 180;
    const c = Math.cos(t);
    const s = Math.sin(t);
    for (let i = 0; i < xs.length; i += 1) bins[Math.round(ys[i] * c - xs[i] * s + span / 2)] += 1;
    let energy = 0;
    for (let i = 0; i < bins.length; i += 1) energy += bins[i] * bins[i];
    return energy;
  };
  let best = 0;
  let bestScore = -1;
  for (let deg = -maxAngle; deg <= maxAngle; deg += 2) {
    const value = score(deg);
    if (value > bestScore) { bestScore = value; best = deg; }
  }
  for (let deg = best - 2; deg <= best + 2; deg += 0.5) {
    const value = score(deg);
    if (value > bestScore) { bestScore = value; best = deg; }
  }
  return Math.round(best * 2) / 2;
}

export function meanAbsDiff(a, b) {
  if (!a || !b || a.length !== b.length) return null;
  let total = 0;
  for (let i = 0; i < a.length; i += 1) total += Math.abs(a[i] - b[i]);
  return total / a.length;
}

// Bordas (Sobel), região do documento (maior componente de células com texto) e inclinação das linhas.
const EDGE_MAGNITUDE = 80;
const GRID_X = 16;
const GRID_Y = 12;
const CELL_EDGE_DENSITY = 0.06;

export function edgeAnalysis(gray, width, height) {
  const cellW = width / GRID_X;
  const cellH = height / GRID_Y;
  const cellEdges = new Float64Array(GRID_X * GRID_Y);
  const cellPixels = new Float64Array(GRID_X * GRID_Y);
  let edges = 0;
  for (let y = 1; y < height - 1; y += 1) {
    for (let x = 1; x < width - 1; x += 1) {
      const i = y * width + x;
      const gx = -gray[i - width - 1] - 2 * gray[i - 1] - gray[i + width - 1]
        + gray[i - width + 1] + 2 * gray[i + 1] + gray[i + width + 1];
      const gy = -gray[i - width - 1] - 2 * gray[i - width] - gray[i - width + 1]
        + gray[i + width - 1] + 2 * gray[i + width] + gray[i + width + 1];
      const magnitude = Math.abs(gx) + Math.abs(gy);
      const cell = Math.min(GRID_Y - 1, Math.floor(y / cellH)) * GRID_X + Math.min(GRID_X - 1, Math.floor(x / cellW));
      cellPixels[cell] += 1;
      if (magnitude >= EDGE_MAGNITUDE) {
        edges += 1;
        cellEdges[cell] += 1;
      }
    }
  }
  // maior componente conexo de células "com texto" → retângulo do documento
  const texty = new Uint8Array(GRID_X * GRID_Y);
  for (let c = 0; c < texty.length; c += 1) texty[c] = cellPixels[c] && cellEdges[c] / cellPixels[c] >= CELL_EDGE_DENSITY ? 1 : 0;
  const seen = new Uint8Array(texty.length);
  let best = [];
  for (let c = 0; c < texty.length; c += 1) {
    if (!texty[c] || seen[c]) continue;
    const stack = [c];
    const component = [];
    seen[c] = 1;
    while (stack.length) {
      const cur = stack.pop();
      component.push(cur);
      const cx = cur % GRID_X;
      const cy = Math.floor(cur / GRID_X);
      for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, -1], [1, -1], [-1, 1]]) {
        const nx = cx + dx;
        const ny = cy + dy;
        if (nx < 0 || ny < 0 || nx >= GRID_X || ny >= GRID_Y) continue;
        const next = ny * GRID_X + nx;
        if (texty[next] && !seen[next]) { seen[next] = 1; stack.push(next); }
      }
    }
    if (component.length > best.length) best = component;
  }
  let box = null;
  if (best.length) {
    const xs = best.map((c) => c % GRID_X);
    const ys = best.map((c) => Math.floor(c / GRID_X));
    const x0 = Math.min(...xs);
    const y0 = Math.min(...ys);
    const x1 = Math.max(...xs) + 1;
    const y1 = Math.max(...ys) + 1;
    box = { x: x0 / GRID_X, y: y0 / GRID_Y, w: (x1 - x0) / GRID_X, h: (y1 - y0) / GRID_Y, cells: best.length };
  }
  return { edgeDensity: edges / (width * height), box };
}

// dHash 256 bits (17×16, diferenças horizontais) da região do documento: estável a pequenas variações de luz e
// enquadramento, diferente para páginas com linhas e parágrafos em outras posições.
const HASH_W = 17;
const HASH_H = 16;

export function perceptualHash(gray, width, height, box = null) {
  const rx = box ? box.x * width : 0;
  const ry = box ? box.y * height : 0;
  const rw = box ? box.w * width : width;
  const rh = box ? box.h * height : height;
  const cells = new Float64Array(HASH_W * HASH_H);
  for (let cy = 0; cy < HASH_H; cy += 1) {
    for (let cx = 0; cx < HASH_W; cx += 1) {
      const x0 = Math.floor(rx + (cx * rw) / HASH_W);
      const x1 = Math.max(x0 + 1, Math.floor(rx + ((cx + 1) * rw) / HASH_W));
      const y0 = Math.floor(ry + (cy * rh) / HASH_H);
      const y1 = Math.max(y0 + 1, Math.floor(ry + ((cy + 1) * rh) / HASH_H));
      let sum = 0;
      let n = 0;
      for (let y = y0; y < Math.min(y1, height); y += 1) {
        for (let x = x0; x < Math.min(x1, width); x += 1) { sum += gray[y * width + x]; n += 1; }
      }
      cells[cy * HASH_W + cx] = n ? sum / n : 0;
    }
  }
  const words = new Uint32Array(8);
  let bit = 0;
  for (let cy = 0; cy < HASH_H; cy += 1) {
    for (let cx = 0; cx < HASH_W - 1; cx += 1) {
      if (cells[cy * HASH_W + cx] > cells[cy * HASH_W + cx + 1]) words[bit >> 5] |= 1 << (bit & 31);
      bit += 1;
    }
  }
  return Array.from(words, (w) => (w >>> 0).toString(16).padStart(8, "0")).join("");
}

export function hammingDistance(a, b) {
  if (!a || !b || a.length !== b.length) return Infinity;
  let distance = 0;
  for (let i = 0; i < a.length; i += 8) {
    let x = (parseInt(a.slice(i, i + 8), 16) ^ parseInt(b.slice(i, i + 8), 16)) >>> 0;
    while (x) { x &= x - 1; distance += 1; }
  }
  return distance;
}

// Métricas de um quadro. `analysis`: ImageData reduzido do quadro inteiro; `detail`: ImageData do recorte central.
export function analyzeFrame(analysis, detail, previousGray = null) {
  const gray = toGray(analysis.data, analysis.width, analysis.height);
  const { mean, std } = meanStd(gray);
  const detailGray = detail ? toGray(detail.data, detail.width, detail.height) : gray;
  const dw = detail ? detail.width : analysis.width;
  const dh = detail ? detail.height : analysis.height;
  const sharpness = laplacianVariance(detailGray, dw, dh);
  const edges = edgeAnalysis(gray, analysis.width, analysis.height);
  const coarse = downsample(gray, analysis.width, analysis.height, 4);
  let glare = 0;
  if (edges.box) {
    const { box } = edges;
    let blown = 0;
    let n = 0;
    for (let y = Math.floor(box.y * analysis.height); y < Math.ceil((box.y + box.h) * analysis.height); y += 1) {
      for (let x = Math.floor(box.x * analysis.width); x < Math.ceil((box.x + box.w) * analysis.width); x += 1) {
        n += 1;
        if (gray[y * analysis.width + x] >= 250) blown += 1;
      }
    }
    glare = n ? blown / n : 0;
  }
  return {
    gray: coarse, // só para medir o movimento no próximo quadro
    brightness: mean,
    contrast: std,
    sharpness,
    motion: meanAbsDiff(coarse, previousGray),
    edgeDensity: edges.edgeDensity,
    box: edges.box,
    docArea: edges.box ? edges.box.w * edges.box.h : 0,
    skewDeg: edges.box ? estimateSkew(detailGray, dw, dh) : null,
    glare,
    hash: perceptualHash(gray, analysis.width, analysis.height, edges.box),
  };
}

// ------------------------------------------------------------------------------------- decisão
export const STATES = {
  paused: "Captura automática em pausa",
  searching: "Posicione um documento diante da câmera",
  adjusting: "Ajuste o documento",
  moving: "Segure firme",
  stabilizing: "Estabilizando…",
  capturing: "Capturando",
  holding: "Página já capturada — troque a página",
  duplicate: "Esta página já foi capturada",
  waiting: "Aguardando o processamento",
};

export const ISSUE_TEXT = {
  dark: "pouca luz", bright: "luz excessiva", glare: "reflexo no papel", lowContrast: "pouco contraste",
  blurry: "imagem desfocada", small: "documento pequeno ou distante", skewed: "documento inclinado",
  lowResolution: "resolução da câmera baixa",
};

export function qualityIssues(m, config, video = null) {
  const issues = [];
  if (m.brightness < config.minBrightness) issues.push("dark");
  if (m.brightness > config.maxBrightness) issues.push("bright");
  if (m.glare > config.maxGlare) issues.push("glare");
  if (m.contrast < config.minContrast) issues.push("lowContrast");
  if (m.sharpness < config.minSharpness) issues.push("blurry");
  if (m.docArea < config.minDocArea) issues.push("small");
  if (m.skewDeg !== null && Math.abs(m.skewDeg) > config.maxSkewDeg) issues.push("skewed");
  if (video && Math.min(video.width, video.height) < config.minVideoSide) issues.push("lowResolution");
  return issues;
}

export function documentPresent(m, config) {
  return Boolean(m.box) && m.box.cells >= 4 && m.edgeDensity >= config.minEdgeDensity && m.contrast >= config.minContrast * 0.5;
}

export class CaptureController {
  constructor(config = {}) {
    this.config = { ...CAPTURE_DEFAULTS, ...config };
    this.reset();
    this.stats = { analyzed: 0, autoCaptures: 0, duplicatesAvoided: 0 };
  }

  reset() {
    this.stableSince = null;
    this.armed = true;
    this.absentSince = null;
    this.lastCaptureAt = -Infinity;
    this.lastCaptureHash = null;
    this.recent = []; // { hash, at }
  }

  setConfig(config) { this.config = { ...this.config, ...config }; }

  remember(hash, at) {
    this.recent.push({ hash, at });
    this.lastCaptureHash = hash;
    this.lastCaptureAt = at;
    this.armed = false;
    this.stableSince = null;
  }

  nearestRecent(hash, now) {
    let best = Infinity;
    this.recent = this.recent.filter((item) => now - item.at <= this.config.duplicateWindowMs);
    for (const item of this.recent) best = Math.min(best, hammingDistance(hash, item.hash));
    return best;
  }

  // Decide o estado a partir das métricas de um quadro. `context`: { paused, queueFull, video:{width,height} }.
  update(m, now, context = {}) {
    const c = this.config;
    this.stats.analyzed += 1;
    if (context.paused) { this.stableSince = null; return { state: "paused", issues: [], stability: 0, trigger: false }; }
    if (!documentPresent(m, c)) {
      this.stableSince = null;
      this.absentSince ??= now;
      if (!this.armed && now - this.absentSince >= c.absentRearmMs) this.armed = true;
      return { state: "searching", issues: [], stability: 0, trigger: false };
    }
    this.absentSince = null;
    if (!this.armed) {
      const distance = hammingDistance(m.hash, this.lastCaptureHash);
      if (distance >= c.changeDistance) this.armed = true;
      else return { state: "holding", issues: [], stability: 0, trigger: false, distance };
    }
    const issues = qualityIssues(m, c, context.video);
    if (issues.length) { this.stableSince = null; return { state: "adjusting", issues, stability: 0, trigger: false }; }
    if (m.motion === null || m.motion > c.maxMotion) {
      this.stableSince = null;
      return { state: "moving", issues: [], stability: 0, trigger: false };
    }
    this.stableSince ??= now;
    const stability = Math.min(1, (now - this.stableSince) / c.minStableMs);
    if (stability < 1) return { state: "stabilizing", issues: [], stability, trigger: false };
    if (context.queueFull) return { state: "waiting", issues: [], stability, trigger: false };
    if (now - this.lastCaptureAt < c.cooldownMs) return { state: "stabilizing", issues: [], stability, trigger: false };
    const distance = this.nearestRecent(m.hash, now);
    if (distance <= c.duplicateDistance) {
      this.stats.duplicatesAvoided += 1;
      this.armed = false;
      this.lastCaptureHash = m.hash;
      return { state: "duplicate", issues: [], stability, trigger: false, distance };
    }
    this.stats.autoCaptures += 1;
    this.remember(m.hash, now);
    return { state: "capturing", issues: [], stability: 1, trigger: true, distance };
  }
}

// Duplicata pelo TEXTO reconhecido (depois do OCR): Jaccard de trigramas de palavras.
export function textSimilarity(a, b) {
  const grams = (text) => {
    const words = (text || "").toLowerCase().normalize("NFC").split(/\s+/).filter(Boolean);
    const set = new Set();
    for (let i = 0; i + 2 < words.length; i += 1) set.add(`${words[i]} ${words[i + 1]} ${words[i + 2]}`);
    if (!set.size && words.length) set.add(words.join(" "));
    return set;
  };
  const x = grams(a);
  const y = grams(b);
  if (!x.size || !y.size) return 0;
  let inter = 0;
  for (const g of x) if (y.has(g)) inter += 1;
  return inter / (x.size + y.size - inter);
}

export const TEXT_DUPLICATE_SIMILARITY = 0.9;
