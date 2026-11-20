// Tatu_Whisper capture processor (AudioWorklet — runs on the audio thread).
// Input: microphone already processed by the browser's WebRTC APM (echo cancellation, noise suppression,
// automatic gain) and by the 4th-order 80 Hz high-pass built in capture.ts.
// Output (port messages): 20 ms frames of 16 kHz mono PCM + level, noise floor, SNR and voice activity.
const OUT_RATE = 16000;
const FRAME = 320; // 20 ms at 16 kHz
const HANG_FRAMES = 15; // keep "speaking" 300 ms after the last voiced frame (protects word endings)

function coeffs(type, f0, q, fs) {
  const w = (2 * Math.PI * f0) / fs;
  const alpha = Math.sin(w) / (2 * q);
  const cos = Math.cos(w);
  const a0 = 1 + alpha;
  const b = type === "lowpass" ? [(1 - cos) / 2, 1 - cos, (1 - cos) / 2] : [(1 + cos) / 2, -(1 + cos), (1 + cos) / 2];
  return { b0: b[0] / a0, b1: b[1] / a0, b2: b[2] / a0, a1: (-2 * cos) / a0, a2: (1 - alpha) / a0 };
}

class Biquad {
  constructor(c) {
    this.c = c;
    this.x1 = this.x2 = this.y1 = this.y2 = 0;
  }
  run(x) {
    const c = this.c;
    const y = c.b0 * x + c.b1 * this.x1 + c.b2 * this.x2 - c.a1 * this.y1 - c.a2 * this.y2;
    this.x2 = this.x1; this.x1 = x; this.y2 = this.y1; this.y1 = y;
    return y;
  }
}

class TatuCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / OUT_RATE;
    // 4th-order Butterworth anti-alias low-pass (two biquads, Q 0.54 / 1.31) before decimation.
    this.aa = this.ratio > 1.001
      ? [new Biquad(coeffs("lowpass", 7000, 0.5412, sampleRate)), new Biquad(coeffs("lowpass", 7000, 1.3066, sampleRate))]
      : [];
    this.t = 1;
    this.prev = 0;
    this.frame = new Float32Array(FRAME);
    this.n = 0;
    // Voice-band side chain (300–3400 Hz): fans and hiss are broadband, speech energy concentrates here.
    this.bandHp = new Biquad(coeffs("highpass", 300, 0.7071, OUT_RATE));
    this.bandLp = new Biquad(coeffs("lowpass", 3400, 0.7071, OUT_RATE));
    // Minimum statistics noise floor: minimum of each 1 s window, floor = min of the last 8 windows.
    this.winMin = Infinity;
    this.winCount = 0;
    this.mins = [];
    this.history = 0; // bit mask of the last 5 frame decisions
    this.speaking = false;
    this.hang = 0;
  }

  emit(y) {
    this.frame[this.n++] = y;
    if (this.n === FRAME) {
      this.analyze();
      this.n = 0;
    }
  }

  analyze() {
    const pcm = this.frame.slice();
    let e = 0;
    let eb = 0;
    for (let i = 0; i < FRAME; i++) {
      const v = pcm[i];
      e += v * v;
      const b = this.bandLp.run(this.bandHp.run(v));
      eb += b * b;
    }
    const db = 10 * Math.log10(e / FRAME + 1e-12);
    const bandRatio = eb / (e + 1e-12);

    this.winMin = Math.min(this.winMin, db);
    if (++this.winCount >= 50) {
      this.mins.push(this.winMin);
      if (this.mins.length > 8) this.mins.shift();
      this.winMin = Infinity;
      this.winCount = 0;
    }
    // Before the first full window, assume a quiet room. Clamp: after NS, digital silence would make any click "speech".
    const raw = this.mins.length ? Math.min(...this.mins) : Math.min(this.winMin, -60);
    const floor = Math.max(raw, -75);
    const snr = db - floor;

    const voiced = snr > 9 && db > -60 && bandRatio > 0.3;
    this.history = ((this.history << 1) | (voiced ? 1 : 0)) & 0b11111;
    let count = 0;
    for (let h = this.history; h; h >>= 1) count += h & 1;
    if (!this.speaking && count >= 3) this.speaking = true; // onset needs 3 of the last 5 frames (60 ms)
    if (voiced) this.hang = HANG_FRAMES;
    else if (this.speaking && --this.hang <= 0) this.speaking = false;

    this.port.postMessage({ pcm, db, floor, snr, voiced, speaking: this.speaking }, [pcm.buffer]);
  }

  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      let x = ch[i];
      for (let k = 0; k < this.aa.length; k++) x = this.aa[k].run(x);
      // Linear interpolation resampler: emit every output sample whose time falls in (prev, current].
      while (this.t <= 1) {
        this.emit(this.prev + (x - this.prev) * this.t);
        this.t += this.ratio;
      }
      this.t -= 1;
      this.prev = x;
    }
    return true;
  }
}

registerProcessor("tatu-capture", TatuCapture);
