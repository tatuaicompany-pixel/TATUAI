/**
 * Microphone capture: the browser's native WebRTC Audio Processing does the heavy lifting (AEC3 echo
 * cancellation, noise suppression, AGC2), we add only what does not hurt intelligibility:
 * a 4th-order 80 Hz high-pass (rumble, mains hum, HVAC, handling noise) and VAD/analysis in an AudioWorklet.
 * No extra spectral denoiser is stacked on top of WebRTC NS: double suppression creates artifacts that
 * swallow consonants and raise Whisper's error rate.
 */
export interface CaptureFrame {
  pcm: Float32Array; // 20 ms, 16 kHz mono
  db: number;
  floor: number;
  snr: number;
  voiced: boolean;
  speaking: boolean;
}

export interface CaptureInfo {
  echoCancellation: boolean;
  noiseSuppression: boolean;
  autoGainControl: boolean;
  voiceIsolation: boolean;
  contextRate: number;
  device: string;
  latencyMs: number | null; // capture latency reported by the browser for this track
}

/** Processing switches (all on in production; turned off only by controlled A/B experiments). */
export interface CaptureOptions {
  ns?: boolean;
  agc?: boolean;
  ec?: boolean;
  hpf?: boolean;
}

export type MicState = "off" | "live" | "lost" | "recovering" | "denied" | "error";

const RETRY_MS = 2000;
const MAX_RETRIES = 15;

export class MicCapture {
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private node: AudioWorkletNode | null = null;
  private stopped = true;
  private retries = 0;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(
    private onFrame: (f: CaptureFrame) => void,
    private onState: (s: MicState, message?: string, info?: CaptureInfo) => void,
    private opts: CaptureOptions = {},
  ) {}

  async start(): Promise<void> {
    this.stopped = false;
    this.retries = 0;
    await this.open();
  }

  private constraints(): MediaTrackConstraints {
    const supported = navigator.mediaDevices.getSupportedConstraints() as Record<string, boolean>;
    const o = this.opts;
    const audio: MediaTrackConstraints & Record<string, unknown> = {
      echoCancellation: o.ec ?? true,
      noiseSuppression: o.ns ?? true,
      autoGainControl: o.agc ?? true,
      channelCount: 1,
    };
    if (supported.voiceIsolation && (o.ns ?? true)) audio.voiceIsolation = true; // platform ML voice isolation
    return audio;
  }

  private async open(): Promise<void> {
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: this.constraints() });
    } catch (e) {
      const name = (e as DOMException)?.name;
      if (name === "NotAllowedError" || name === "SecurityError") {
        this.stopped = true;
        this.onState("denied", "Permissão do microfone negada. Libere o microfone no navegador.");
        return;
      }
      this.scheduleRetry(name === "NotFoundError" ? "Nenhum microfone encontrado." : "Falha ao abrir o microfone.");
      return;
    }
    const track = this.stream.getAudioTracks()[0];
    track.onended = () => this.lost("O microfone foi desconectado.");

    // 16 kHz context: the browser resamples with a proper filter. Firefox refuses mixed rates -> native rate,
    // and the worklet resamples (anti-aliased) itself.
    let source: MediaStreamAudioSourceNode;
    try {
      this.ctx = new AudioContext({ sampleRate: 16000, latencyHint: "interactive" });
      source = this.ctx.createMediaStreamSource(this.stream);
    } catch {
      await this.ctx?.close().catch(() => undefined);
      this.ctx = new AudioContext({ latencyHint: "interactive" });
      source = this.ctx.createMediaStreamSource(this.stream);
    }
    const ctx = this.ctx;
    await ctx.audioWorklet.addModule(new URL("./processor.worklet.js", import.meta.url));
    // 4th-order Butterworth high-pass at 80 Hz: -24 dB/oct keeps voice fundamentals (>= ~85 Hz).
    const hp1 = new BiquadFilterNode(ctx, { type: "highpass", frequency: 80, Q: 0.5412 });
    const hp2 = new BiquadFilterNode(ctx, { type: "highpass", frequency: 80, Q: 1.3066 });
    this.node = new AudioWorkletNode(ctx, "tatu-capture", { numberOfInputs: 1, numberOfOutputs: 1 });
    this.node.port.onmessage = (e: MessageEvent<CaptureFrame>) => this.onFrame(e.data);
    const mute = new GainNode(ctx, { gain: 0 }); // keeps the graph pulled without playing anything back
    const head = this.opts.hpf === false ? source : source.connect(hp1).connect(hp2);
    head.connect(this.node).connect(mute).connect(ctx.destination);
    ctx.onstatechange = () => {
      if (!this.stopped && (ctx.state as string) === "interrupted") void ctx.resume().catch(() => undefined);
    };
    if (ctx.state === "suspended") await ctx.resume();

    const s = track.getSettings() as MediaTrackSettings & { voiceIsolation?: boolean; latency?: number };
    this.retries = 0;
    this.onState("live", undefined, {
      echoCancellation: !!s.echoCancellation,
      noiseSuppression: !!s.noiseSuppression,
      autoGainControl: !!s.autoGainControl,
      voiceIsolation: !!s.voiceIsolation,
      contextRate: ctx.sampleRate,
      device: track.label || "Microfone",
      latencyMs: typeof s.latency === "number" ? Math.round(s.latency * 1000) : null,
    });
  }

  private lost(message: string): void {
    if (this.stopped) return;
    this.teardown();
    this.scheduleRetry(message);
  }

  private scheduleRetry(message: string): void {
    if (this.stopped) return;
    if (++this.retries > MAX_RETRIES) {
      this.stopped = true;
      this.onState("error", `${message} Reconexão automática esgotada.`);
      return;
    }
    this.onState("recovering", `${message} Tentando reconectar…`);
    this.retryTimer = setTimeout(() => void this.open(), RETRY_MS);
  }

  /** Pause/resume processing without releasing the device (no new permission prompt on resume). */
  async setEnabled(enabled: boolean): Promise<void> {
    if (!this.ctx) return;
    if (enabled) await this.ctx.resume();
    else await this.ctx.suspend();
  }

  private teardown(): void {
    this.node?.port.close();
    this.stream?.getTracks().forEach((t) => {
      t.onended = null;
      t.stop();
    });
    void this.ctx?.close().catch(() => undefined);
    this.node = null;
    this.stream = null;
    this.ctx = null;
  }

  stop(): void {
    this.stopped = true;
    if (this.retryTimer) clearTimeout(this.retryTimer);
    this.teardown();
    this.onState("off");
  }
}
