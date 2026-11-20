/**
 * Speech segmentation for a non-streaming ASR API (Groq Whisper).
 * - opens a chunk when the VAD reports speech, with 300 ms of pre-roll (word onsets are never cut);
 * - closes at a natural pause once the chunk is long enough, or at the end of an utterance;
 * - on long continuous speech, cuts at the quietest 20 ms frame of the last 2 s and starts the next chunk
 *   800 ms earlier (controlled overlap, reconciled on the server);
 * - drops bursts with too little voiced audio (coughs, clicks, door slams).
 */
export interface Frame {
  pcm: Float32Array;
  db: number;
  voiced: boolean;
  speaking: boolean;
  at?: number; // performance.now() when the frame reached the main thread (telemetry)
}

export interface Chunk {
  seq: number;
  startMs: number;
  endMs: number;
  overlapMs: number;
  voicedMs: number;
  pcm: Float32Array;
  firstSpeechAt: number; // arrival time of the first voiced frame in the chunk
  lastSpeechAt: number; // arrival time of the last voiced frame (end of speech)
  emittedAt: number; // arrival time of the frame that triggered the cut
}

export type ChunkParams = typeof CHUNK;

export const FRAME_MS = 20;
export const CHUNK = {
  preRoll: 15, // frames (300 ms)
  minVoiced: 15, // 300 ms of voiced frames to keep a chunk
  pause: 20, // frames after "speaking" ended (+300 ms VAD hangover = ~700 ms of silence)
  end: 45, // end of utterance (~1.2 s of silence)
  softMin: 250, // close at a pause once the chunk has 5 s (latency vs. per-request cost and rate limits)
  max: 700, // 14 s: forced cut
  overlap: 40, // 800 ms
  cutSearch: 100, // look for the quietest frame in the last 2 s
  keepTail: 10, // keep 200 ms of trailing silence
};
const MAX_GAIN = 8; // +18 dB
const TARGET_PEAK = 0.89; // -1 dBFS

export class Chunker {
  private seq = 0;
  private t = 0; // frames seen (session timeline, excludes paused time)
  private pre: Frame[] = [];
  private cur: Frame[] | null = null;
  private start = 0;
  private overlap = 0;
  private silence = 0;
  private lastAt = 0;
  private p: ChunkParams;

  constructor(private emit: (c: Chunk) => void, params: Partial<ChunkParams> = {}) {
    this.p = { ...CHUNK, ...params };
  }

  get active(): boolean {
    return this.cur !== null;
  }

  push(f: Frame): void {
    const p = this.p;
    this.t++;
    this.lastAt = f.at ?? 0;
    if (!this.cur) {
      this.pre.push(f);
      if (this.pre.length > p.preRoll) this.pre.shift();
      if (f.speaking) {
        this.cur = this.pre;
        this.start = this.t - this.cur.length;
        this.pre = [];
        this.overlap = 0;
        this.silence = 0;
      }
      return;
    }
    this.cur.push(f);
    this.silence = f.speaking ? 0 : this.silence + 1;
    const len = this.cur.length;
    if (this.silence >= p.end) {
      if (this.voiced(this.cur) >= p.minVoiced) this.close(len - this.silence + p.keepTail);
      else this.cur = null;
    } else if (this.silence >= p.pause && len >= p.softMin) {
      this.close(len - this.silence + p.keepTail);
    } else if (len >= p.max) {
      this.forceCut();
    }
  }

  /** Emit what is buffered (pause/finish). */
  flush(): void {
    if (this.cur && this.voiced(this.cur) >= this.p.minVoiced) this.close(this.cur.length);
    this.cur = null;
    this.pre = [];
  }

  private voiced(frames: Frame[]): number {
    let n = 0;
    for (const f of frames) if (f.voiced) n++;
    return n;
  }

  private close(end: number): void {
    const frames = this.cur!.slice(0, Math.min(end, this.cur!.length));
    this.send(frames, this.start, this.overlap);
    this.pre = this.cur!.slice(-this.p.preRoll);
    this.cur = null;
  }

  private forceCut(): void {
    const cur = this.cur!;
    let cut = cur.length - 1;
    for (let i = cur.length - 1; i >= Math.max(1, cur.length - this.p.cutSearch); i--) if (cur[i].db < cur[cut].db) cut = i;
    this.send(cur.slice(0, cut), this.start, this.overlap);
    const from = Math.max(0, cut - this.p.overlap);
    this.cur = cur.slice(from);
    this.start += from;
    this.overlap = cut - from;
    this.silence = 0;
  }

  private send(frames: Frame[], startFrame: number, overlapFrames: number): void {
    const pcm = new Float32Array(frames.length * frames[0].pcm.length);
    let peak = 0;
    frames.forEach((f, i) => pcm.set(f.pcm, i * f.pcm.length));
    for (const v of pcm) peak = Math.max(peak, Math.abs(v));
    const gain = Math.min(MAX_GAIN, TARGET_PEAK / (peak || 1));
    if (gain > 1) for (let i = 0; i < pcm.length; i++) pcm[i] *= gain;
    const voiced = frames.filter((f) => f.voiced);
    this.emit({
      seq: this.seq++,
      startMs: startFrame * FRAME_MS,
      endMs: (startFrame + frames.length) * FRAME_MS,
      overlapMs: overlapFrames * FRAME_MS,
      voicedMs: voiced.length * FRAME_MS,
      pcm,
      firstSpeechAt: voiced[0]?.at ?? 0,
      lastSpeechAt: voiced[voiced.length - 1]?.at ?? 0,
      emittedAt: this.lastAt,
    });
  }
}

export function encodeWav(pcm: Float32Array, rate = 16000): Blob {
  const buf = new ArrayBuffer(44 + pcm.length * 2);
  const v = new DataView(buf);
  const str = (o: number, s: string) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF");
  v.setUint32(4, 36 + pcm.length * 2, true);
  str(8, "WAVE");
  str(12, "fmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); // PCM
  v.setUint16(22, 1, true); // mono
  v.setUint32(24, rate, true);
  v.setUint32(28, rate * 2, true);
  v.setUint16(32, 2, true);
  v.setUint16(34, 16, true);
  str(36, "data");
  v.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) {
    const s = Math.max(-1, Math.min(1, pcm[i]));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}
