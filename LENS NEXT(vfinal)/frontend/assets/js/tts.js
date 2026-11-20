// Leitura em voz alta com vozes LOCAIS do sistema (Web Speech API, localService === true).
// Vozes de rede são excluídas para que nenhum texto saia do computador (ADR-0008).

import { getPrefs } from "./prefs.js";

export function speechSupported() {
  return "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
}

export function localVoices() {
  if (!speechSupported()) return [];
  return window.speechSynthesis.getVoices().filter((voice) => voice.localService);
}

export function whenVoicesReady() {
  return new Promise((resolve) => {
    if (!speechSupported()) return resolve([]);
    const voices = localVoices();
    if (voices.length) return resolve(voices);
    const done = () => resolve(localVoices());
    window.speechSynthesis.addEventListener("voiceschanged", done, { once: true });
    window.setTimeout(done, 1500);
  });
}

export function pickVoice(language) {
  const voices = localVoices();
  const saved = getPrefs().voiceURI;
  return voices.find((v) => v.voiceURI === saved)
    || (language && voices.find((v) => v.lang.toLowerCase().startsWith(`${language}-br`)))
    || (language && voices.find((v) => v.lang.toLowerCase().startsWith(language)))
    || voices[0] || null;
}

// Divide blocos longos em frases (alguns motores de voz interrompem falas muito longas).
function chunk(text) {
  const clean = text.replace(/\s+/g, " ").trim();
  if (clean.length <= 220) return clean ? [clean] : [];
  const parts = clean.match(/[^.!?;:]+[.!?;:]*\s*/g) || [clean];
  const out = [];
  let buffer = "";
  for (const part of parts) {
    if ((buffer + part).length > 220 && buffer) { out.push(buffer.trim()); buffer = ""; }
    buffer += part;
  }
  if (buffer.trim()) out.push(buffer.trim());
  return out;
}

export class Reader {
  constructor(onChange) {
    this.onChange = onChange;
    this.blocks = [];
    this.language = null;
    this.index = 0;
    this.state = "idle"; // idle | speaking | paused
    this.token = 0;
  }

  load(blocks, language) {
    this.stop();
    this.blocks = blocks.filter((b) => b.text && b.text.trim());
    this.language = language;
    this.index = 0;
    this.emit();
  }

  emit() { this.onChange?.(this); }

  play(from = this.index) {
    if (!speechSupported() || !this.blocks.length) return;
    const voice = pickVoice(this.language);
    if (!voice) { this.state = "idle"; this.emit(); return; }
    window.speechSynthesis.cancel();
    const token = ++this.token;
    this.index = Math.max(0, Math.min(from, this.blocks.length - 1));
    this.state = "speaking";
    this.emit();
    const speakBlock = () => {
      if (token !== this.token) return;
      if (this.index >= this.blocks.length) { this.state = "idle"; this.index = 0; this.emit(); return; }
      const pieces = chunk(this.blocks[this.index].text);
      let piece = 0;
      const next = () => {
        if (token !== this.token) return;
        if (piece >= pieces.length) { this.index += 1; this.emit(); speakBlock(); return; }
        const utterance = new SpeechSynthesisUtterance(pieces[piece]);
        utterance.voice = voice;
        utterance.lang = voice.lang;
        utterance.rate = getPrefs().rate || 1;
        utterance.onend = () => { piece += 1; next(); };
        utterance.onerror = (event) => {
          if (event.error === "interrupted" || event.error === "canceled") return;
          this.state = "idle"; this.emit();
        };
        window.speechSynthesis.speak(utterance);
      };
      next();
    };
    speakBlock();
  }

  pause() {
    if (this.state !== "speaking") return;
    window.speechSynthesis.pause();
    this.state = "paused";
    this.emit();
  }

  resume() {
    if (this.state !== "paused") return;
    window.speechSynthesis.resume();
    this.state = "speaking";
    this.emit();
  }

  stop() {
    this.token += 1;
    if (speechSupported()) window.speechSynthesis.cancel();
    this.state = "idle";
    this.emit();
  }

  next() { if (this.index < this.blocks.length - 1) this.play(this.index + 1); }
  prev() { if (this.index > 0) this.play(this.index - 1); }
}
