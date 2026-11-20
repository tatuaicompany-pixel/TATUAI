// Formatação pt-BR e rótulos derivados dos contratos do backend.

const numberFmt = new Intl.NumberFormat("pt-BR");
const pctFmt = new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 1 });
const dateTimeFmt = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
const timeFmt = new Intl.DateTimeFormat("pt-BR", { timeStyle: "medium" });

export const fmtNumber = (value) => (value === null || value === undefined ? "—" : numberFmt.format(value));
export const fmtPercent = (value) => (value === null || value === undefined ? "—" : pctFmt.format(value));
export const fmtDateTime = (iso) => (iso ? dateTimeFmt.format(new Date(iso)) : "—");
export const fmtTime = (date) => timeFmt.format(date);

export function fmtBytes(bytes) {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit += 1; }
  return `${value.toLocaleString("pt-BR", { maximumFractionDigits: value < 10 ? 1 : 0 })} ${units[unit]}`;
}

export function fmtDuration(ms) {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s`;
  return `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s`;
}

export function fmtRelative(iso) {
  if (!iso) return "";
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "agora há pouco";
  if (diff < 3600) return `há ${Math.floor(diff / 60)} min`;
  if (diff < 86400) return `há ${Math.floor(diff / 3600)} h`;
  return fmtDateTime(iso);
}

export const LANGUAGE_NAMES = { pt: "Português", en: "Inglês", es: "Espanhol", fr: "Francês", de: "Alemão", it: "Italiano" };
export const SCRIPT_NAMES = {
  Latin: "Latina", Greek: "Grega", Cyrillic: "Cirílica", Armenian: "Armênia", Hebrew: "Hebraica", Arabic: "Árabe",
  Devanagari: "Devanágari", Bengali: "Bengali", Gurmukhi: "Gurmukhi", Gujarati: "Guzerate", Tamil: "Tâmil",
  Telugu: "Télugo", Kannada: "Canarês", Malayalam: "Malaiala", Thai: "Tailandesa", Georgian: "Georgiana",
  Ethiopic: "Etiópica", Hangul: "Hangul", Hiragana: "Hiragana", Katakana: "Katakana", Han: "Han", Khmer: "Khmer",
  Lao: "Laosiana", Bopomofo: "Bopomofo", Unknown: "Não classificada",
};

// Reconhecedores por escrita do motor PP-OCRv5 (chaves do contrato lens.result/1.2 → rótulo).
export const RECOGNIZER_LABELS = {
  latin: "Latina", en: "Inglês", cjk: "Chinês/japonês", korean: "Coreana", cyrillic: "Cirílica",
  eslav: "Cirílica (eslavo oriental)", greek: "Grega", arabic: "Árabe", devanagari: "Devanágari", tamil: "Tâmil",
  telugu: "Télugo", thai: "Tailandesa",
};
export const VISUAL_STATUS = {
  identified: "identificada", ambiguous: "ambígua", undetermined: "indeterminada", no_text: "sem texto",
  manual: "escolhida manualmente", mixed: "várias escritas", unavailable: "indisponível",
};
export const VALIDATION_LABELS = { validated: "validada", limited: "validação limitada", not_validated: "não validada" };
export const QUALITY_LABELS = { good: "Boa", fair: "Regular", poor: "Baixa" };

export const STATE_INFO = {
  queued: { label: "Na fila", tone: "info" },
  running: { label: "Processando", tone: "info" },
  completed: { label: "Concluído", tone: "success" },
  partial: { label: "Concluído parcialmente", tone: "warning" },
  failed: { label: "Falha no processamento", tone: "danger" },
  cancelled: { label: "Cancelado", tone: "muted" },
};

export const TERMINAL = new Set(["completed", "partial", "failed", "cancelled"]);

export function languageLabel(report) {
  if (!report) return "—";
  if (report.status === "identified") return LANGUAGE_NAMES[report.language] || report.language;
  if (report.status === "undetermined") return "Indeterminado";
  return "Não aplicável";
}

export function scriptsLabel(report) {
  if (!report || !report.scripts.length) return "Não determinada";
  return report.scripts.slice(0, 3).map((s) => `${SCRIPT_NAMES[s.script] || s.script} ${fmtPercent(s.share)}`).join(" · ");
}
