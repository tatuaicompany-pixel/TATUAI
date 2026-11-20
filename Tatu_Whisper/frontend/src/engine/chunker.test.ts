import { CHUNK, Chunker, encodeWav, type Chunk, type Frame } from "./chunker";

const speech = (db = -25): Frame => ({ pcm: new Float32Array(320).fill(0.05), db, voiced: true, speaking: true });
const silence = (): Frame => ({ pcm: new Float32Array(320), db: -70, voiced: false, speaking: false });

function run(frames: Frame[]): Chunk[] {
  const out: Chunk[] = [];
  const c = new Chunker((x) => out.push(x));
  frames.forEach((f) => c.push(f));
  c.flush();
  return out;
}

const times = (n: number, f: () => Frame) => Array.from({ length: n }, f);

describe("Chunker", () => {
  it("keeps pre-roll before speech and cuts at the end of an utterance", () => {
    const out = run([...times(50, silence), ...times(100, () => speech()), ...times(60, silence)]);
    expect(out).toHaveLength(1);
    // 300 ms pre-roll before the first voiced frame (frame 50 -> 1000 ms)
    expect(out[0].startMs).toBe((50 - CHUNK.preRoll + 1) * 20);
    expect(out[0].overlapMs).toBe(0);
    expect(out[0].voicedMs).toBe(2000);
    // trailing silence trimmed to keepTail
    expect(out[0].endMs - out[0].startMs).toBeLessThanOrEqual((CHUNK.preRoll + 100 + CHUNK.keepTail) * 20);
  });

  it("drops short noise bursts", () => {
    expect(run([...times(5, () => speech()), ...times(60, silence)])).toHaveLength(0);
  });

  it("closes at a natural pause once the chunk is long enough", () => {
    const out = run([...times(300, () => speech()), ...times(CHUNK.pause, silence), ...times(100, () => speech())]);
    expect(out).toHaveLength(2);
    expect(out[0].endMs).toBeLessThanOrEqual(out[1].startMs + CHUNK.preRoll * 20);
  });

  it("forces a cut at the quietest frame with a controlled overlap during long speech", () => {
    const frames = times(900, () => speech());
    frames[650] = speech(-48); // a breath inside the 2 s search window
    const out = run(frames);
    expect(out.length).toBeGreaterThanOrEqual(2);
    const firstFrames = 650 - 0; // chunk started at frame 1 (no pre-roll available before)
    expect(out[0].endMs).toBe(out[0].startMs + firstFrames * 20);
    expect(out[1].overlapMs).toBe(CHUNK.overlap * 20);
    expect(out[1].startMs).toBe(out[0].endMs - CHUNK.overlap * 20);
    for (const c of out) expect(c.endMs - c.startMs).toBeLessThanOrEqual(CHUNK.max * 20);
  });

  it("normalizes quiet speech gain without clipping", () => {
    const quiet = times(100, () => ({ ...speech(), pcm: new Float32Array(320).fill(0.01) }));
    const [c] = run([...quiet, ...times(60, silence)]);
    expect(Math.max(...c.pcm)).toBeCloseTo(0.08, 3); // capped at +18 dB (x8)
    const loud = times(100, () => ({ ...speech(), pcm: new Float32Array(320).fill(0.95) }));
    const [d] = run([...loud, ...times(60, silence)]);
    expect(Math.max(...d.pcm)).toBeCloseTo(0.95, 5); // never attenuated or amplified when already loud
  });
});

describe("encodeWav", () => {
  it("writes a 16 kHz mono PCM16 header and clamps samples", async () => {
    const blob = encodeWav(new Float32Array([0, 1, -1, 2]));
    const buf = await new Promise<ArrayBuffer>((ok) => {
      const fr = new FileReader(); // jsdom's Blob has no arrayBuffer()
      fr.onload = () => ok(fr.result as ArrayBuffer);
      fr.readAsArrayBuffer(blob);
    });
    const v = new DataView(buf);
    expect(blob.size).toBe(44 + 8);
    expect(v.getUint32(24, true)).toBe(16000);
    expect(v.getUint16(22, true)).toBe(1);
    expect(v.getUint16(34, true)).toBe(16);
    expect(v.getInt16(46, true)).toBe(32767);
    expect(v.getInt16(48, true)).toBe(-32768);
    expect(v.getInt16(50, true)).toBe(32767);
  });
});
