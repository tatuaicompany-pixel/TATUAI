from __future__ import annotations

"""Câmera -> OCR, local e sem os limites da API web.

Chama o OCREngine diretamente (sem HTTP), então não há limite de upload,
orçamento de latência nem timeout. Cada captura fica salva em camera/captures/
(imagem + .txt + .json com a avaliação) e entra no histórico da interface web.

Cada frame passa por uma checagem de legibilidade (foco, luz, contraste,
reflexo, movimento) e a captura só começa quando o detector de texto encontra
texto no quadro. Depois do OCR o resultado recebe um veredito, é comparado com
a leitura anterior e qualquer interrupção (câmera caiu, motor cortou variantes,
erro) é registrada.

Teclas na janela da câmera:
    ESPAÇO  captura o frame atual se estiver legível e com texto identificado
    F       força a captura mesmo sem essas condições
    A       liga/desliga captura automática (só dispara com texto identificado,
            frame legível e parado)
    Q / ESC sai
"""

import argparse
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from camera.legibility import FrameCheck, LegibilityGate, compare_texts, evaluate_report  # noqa: E402
from camera.text_presence import TextPresence  # noqa: E402
from ocr_engine.core.config import STRATEGY_MODES, EngineConfig  # noqa: E402
from ocr_engine.core.exceptions import OCREngineError  # noqa: E402
from ocr_engine.core.jsonutil import json_safe  # noqa: E402
from ocr_engine.core.logging_setup import configure_logging, get_logger  # noqa: E402
from ocr_engine.engine import OCREngine  # noqa: E402
from ocr_engine.history import append_history  # noqa: E402
from ocr_engine.subjects import classify  # noqa: E402

logger = get_logger("camera")

DEFAULT_OUT = Path(__file__).resolve().parent / "captures"
WINDOW = "TATUAI OCR - Camera"
# Sem limites práticos: o motor roda até terminar todas as variantes.
UNLIMITED_MS = 10_000_000.0
UNLIMITED_S = 10_000.0
# Sem frame por mais que isso = câmera interrompida; tenta reabrir.
CAMERA_LOST_S = 2.0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="TATUAI OCR - captura da câmera")
    parser.add_argument("--camera", type=int, default=0, help="Índice da câmera (0 = padrão)")
    parser.add_argument("--width", type=int, default=3840, help="Largura pedida à câmera (usa a maior suportada)")
    parser.add_argument("--height", type=int, default=2160, help="Altura pedida à câmera")
    parser.add_argument("--strategy", choices=STRATEGY_MODES, default="full_analysis")
    parser.add_argument("--languages", default="pt,en", help="Idiomas do EasyOCR (reserva)")
    parser.add_argument("--engine", choices=("lens_next", "easyocr"), default="lens_next",
                        help="Motor principal: LENS NEXT (PP-OCRv5 multiescrita) ou só o EasyOCR legado")
    parser.add_argument("--script", default="auto",
                        help="Escrita do PP-OCRv5 (auto, latin, cyrillic, arabic, korean, devanagari, ...)")
    parser.add_argument("--compare-legacy", action="store_true",
                        help="Também roda as variantes EasyOCR para comparação (mais lento)")
    parser.add_argument("--gpu", action="store_true")
    parser.add_argument("--auto", action="store_true", help="Começa com captura automática ligada")
    parser.add_argument("--interval", type=float, default=3.0, help="Segundos mínimos entre capturas automáticas")
    parser.add_argument("--min-sharpness", type=float, default=20.0, help="Nitidez mínima do frame (nítido ~40, borrado ~10)")
    parser.add_argument("--stable-seconds", type=float, default=0.6, help="Tempo que o frame precisa ficar legível e parado no automático")
    parser.add_argument("--text-min-regions", type=int, default=1, help="Regiões de texto mínimas para liberar a captura")
    parser.add_argument("--detect-width", type=int, default=640, help="Largura usada na detecção de texto (maior = acha texto menor, mais lento)")
    parser.add_argument("--out", type=str, default=str(DEFAULT_OUT), help="Pasta das capturas")
    parser.add_argument("--no-history", action="store_true", help="Não gravar no histórico da interface web")
    parser.add_argument("--voice", choices=("Maria", "Daniel"), default=None,
                        help="Voz do Windows que lê cada texto (padrão: a última escolhida no launcher)")
    parser.add_argument("--no-voice", action="store_true", help="Não ler os textos em voz alta")
    parser.add_argument("--log-level", default="INFO")
    return parser


def build_config(args) -> EngineConfig:
    return EngineConfig(
        ocr_engine=args.engine,
        lens_script_hint=args.script,
        lens_compare_legacy_in_full_analysis=args.compare_legacy,
        strategy_mode=args.strategy,
        enable_all_variants=True,
        enable_early_stopping=False,
        latency_budget_ms=UNLIMITED_MS,
        processing_timeout=UNLIMITED_S,
        max_image_dimension=100_000,
        easyocr_languages=[p.strip() for p in args.languages.split(",") if p.strip()] or ["pt", "en"],
        easyocr_gpu=args.gpu,
        gpu_requested=args.gpu,
        enable_cache=False,
        log_level=args.log_level,
    )


def open_camera(index: int, width: int, height: int) -> cv2.VideoCapture:
    # Nem todo build do OpenCV traz todos os backends; tenta em ordem até um abrir.
    backends = [cv2.CAP_MSMF, cv2.CAP_DSHOW, cv2.CAP_ANY] if sys.platform.startswith("win") else [cv2.CAP_ANY]
    cap = None
    for backend in backends:
        cap = cv2.VideoCapture(index, backend)
        if cap.isOpened():
            break
        cap.release()
    if cap is None or not cap.isOpened():
        raise RuntimeError(
            f"Não foi possível abrir a câmera {index}. Verifique se ela está conectada, se outro "
            "programa não está usando e se 'Permitir que aplicativos da área de trabalho acessem "
            "a câmera' está ligado em Configurações > Privacidade > Câmera. Tente também --camera 1."
        )
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    real_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    real_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    logger.info("Câmera %s aberta em %sx%s (%s)", index, real_w, real_h, cap.getBackendName())
    return cap


class CameraOCR:
    def __init__(self, engine: OCREngine, out_dir: Path, save_history: bool, speaker=None):
        self.engine = engine
        self.out_dir = out_dir
        self.save_history = save_history
        # ocr_engine.tts.Speaker (vozes do Windows): lê em voz alta cada .txt novo, salvando o .wav ao lado.
        self.speaker = speaker
        self.busy = threading.Event()
        # O detector de texto usa o mesmo modelo do OCR (PP-OCRv5 ou EasyOCR); o lock evita uso simultâneo.
        self.reader_lock = threading.Lock()
        self.status = "Pronto - ESPACO captura, F forca, A automatico, Q sai"
        self.last_text: str | None = None
        self.last_evaluation: dict | None = None
        # Interrupções da câmera desde a última captura, anexadas à próxima avaliação.
        self.camera_events: list = []

    def submit(self, frame, precheck: FrameCheck | None = None, forced: bool = False, text_info: dict | None = None) -> bool:
        if self.busy.is_set():
            return False
        self.busy.set()
        events, self.camera_events = self.camera_events, []
        threading.Thread(target=self._run, args=(frame.copy(), precheck, forced, events, text_info), daemon=True).start()
        return True

    def _run(self, frame, precheck, forced, camera_events, text_info) -> None:
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            stem = datetime.now().strftime("camera_%Y%m%d_%H%M%S_%f")
            image_path = self.out_dir / f"{stem}.png"
            cv2.imwrite(str(image_path), frame)
            self.status = "Processando OCR..."
            with self.reader_lock:
                report = self.engine.process(image_path)

            evaluation = evaluate_report(report, precheck, forced)
            evaluation["text_presence"] = text_info
            # Métricas do canto da tela (launcher): tempo da leitura e confiança do motor.
            evaluation["latency_ms"] = round(float(report.actual_latency_ms or 0.0), 1)
            evaluation["interruptions"] = camera_events + evaluation["interruptions"]
            evaluation["comparison"] = compare_texts(self.last_text, report.text or "")
            # Matéria escolar antes de tudo: decide a pasta da captura (captures\Biologia\...).
            subject = classify(report.text or "")
            evaluation["subject"] = subject
            self.last_text = report.text or ""
            self.last_evaluation = evaluation

            subject_dir = self.out_dir / subject["subject"]
            subject_dir.mkdir(parents=True, exist_ok=True)
            image_path = image_path.replace(subject_dir / image_path.name)
            payload = report.to_dict()
            payload["camera_evaluation"] = evaluation
            payload["subject"] = subject
            (subject_dir / f"{stem}.txt").write_text(report.text or "", encoding="utf-8")
            (subject_dir / f"{stem}.json").write_text(
                json.dumps(json_safe(payload), ensure_ascii=False, indent=2), encoding="utf-8"
            )
            # O mesmo texto lido de novo (câmera parada no mesmo papel) não é falado de novo:
            # ouvir de novo a mesma leitura só atrapalha.
            if self.speaker is not None and (report.text or "").strip() and evaluation["comparison"]["status"] != "IGUAL":
                self.speaker.speak(report.text, subject_dir / f"{stem}.wav")
            if self.save_history:
                append_history(
                    {
                        "file_name": image_path.name,
                        "text": report.text,
                        "character_count": report.character_count,
                        "word_count": report.word_count,
                        "quality_score": report.final_quality_score or report.quality_score,
                        "engine_confidence": report.engine_confidence,
                        "confidence_type": report.confidence_type,
                        "latency_ms": report.actual_latency_ms,
                        "variant": report.preprocessing_variant,
                        "motors_used": report.motors_used,
                        "variants_used": report.variants_used,
                        "language": report.language,
                        "cache_status": report.cache_status,
                        "subject": subject,
                    }
                )
            print_result(image_path.name, report, evaluation)
            comp = evaluation["comparison"]
            self.status = (
                f"{evaluation['verdict']} ({evaluation['score']:.0f}) | texto {comp['status']} | "
                f"{report.character_count} car. em {report.actual_latency_ms / 1000:.1f}s"
            )
        except OCREngineError as exc:
            logger.error("Falha no OCR: %s", exc)
            self.status = f"INTERROMPIDO: {exc}"
        except Exception as exc:  # o preview não pode morrer por causa de uma captura
            logger.exception("Falha inesperada na captura")
            self.status = f"INTERROMPIDO: {exc}"
        finally:
            self.busy.clear()


def print_result(name: str, report, evaluation: dict) -> None:
    comp = evaluation["comparison"]
    sim = f" ({comp['similarity'] * 100:.1f}%)" if comp["similarity"] is not None else ""
    img = evaluation["image"]
    txt = evaluation["text"]
    print("\n" + "=" * 60)
    print(f"{name}  |  {report.actual_latency_ms:.0f} ms  |  variante {report.preprocessing_variant}")
    print(f"Legibilidade: {evaluation['verdict']}  nota {evaluation['score']:.1f}"
          + ("  [captura forcada]" if evaluation["forced_capture"] else ""))
    print(f"  imagem: qualidade {img['image_quality_score']}  foco {img['blur']}  contraste {img['contrast']}  "
          f"brilho {img['brightness']}  inclinacao {img['skew_angle']}")
    print(f"  texto: confianca {txt['engine_confidence']}  consenso {txt['variant_consensus']}  "
          f"estabilidade {txt['variant_stability']}  variantes {txt['variants_run']}")
    presence = evaluation.get("text_presence") or {}
    if presence:
        print(f"Texto identificado antes da captura: {'sim' if presence['identified'] else 'nao'} "
              f"({presence['regions']} regioes)")
    print(f"Comparado com a leitura anterior: {comp['status']}{sim}")
    subject = evaluation.get("subject") or {}
    if subject:
        print(f"Materia: {subject['subject']} (confianca {subject['confidence']:.2f})")
    if evaluation["interruptions"]:
        print("Interrupcoes:")
        for item in evaluation["interruptions"]:
            print(f"  - {item['code']}: {item['message']}")
    if evaluation["reasons"]:
        print("Avisos: " + "; ".join(evaluation["reasons"]))
    print("-" * 60)
    print(report.text or "(nenhum texto)")
    print("=" * 60, flush=True)


def draw_overlay(frame, status: str, check: FrameCheck, auto: bool, busy: bool, text_line: str, text_found: bool, boxes):
    view = frame.copy()
    w = view.shape[1]
    scale = max(0.5, w / 1600)
    line_h = int(34 * scale)
    thickness = max(1, int(2 * scale))
    if boxes:
        cv2.polylines(view, boxes, True, (0, 220, 0) if text_found else (0, 200, 255), thickness)
    cv2.rectangle(view, (0, 0), (w, line_h * 3 + int(8 * scale)), (0, 0, 0), -1)
    # putText só desenha ASCII; o texto reconhecido completo vai para o terminal.
    label = status.encode("ascii", "replace").decode("ascii")
    if auto:
        label = "[AUTO] " + label
    color = (0, 200, 255) if busy else (255, 255, 255)
    cv2.putText(view, label, (10, int(26 * scale)), cv2.FONT_HERSHEY_SIMPLEX, 0.65 * scale, color, thickness)
    live = check.short().encode("ascii", "replace").decode("ascii")
    live_color = (0, 220, 0) if check.ok else (0, 0, 255)
    cv2.putText(view, live, (10, int(26 * scale) + line_h), cv2.FONT_HERSHEY_SIMPLEX, 0.65 * scale, live_color, thickness)
    text_color = (0, 220, 0) if text_found else (0, 200, 255)
    cv2.putText(view, text_line, (10, int(26 * scale) + 2 * line_h), cv2.FONT_HERSHEY_SIMPLEX, 0.65 * scale, text_color, thickness)
    if not check.ok:
        h = view.shape[0]
        cv2.rectangle(view, (0, 0), (w - 1, h - 1), (0, 0, 255), max(2, int(6 * scale)))
    return view


def fit_to_screen(frame, max_w: int = 1280, max_h: int = 720):
    h, w = frame.shape[:2]
    scale = min(max_w / w, max_h / h, 1.0)
    if scale < 1.0:
        frame = cv2.resize(frame, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return frame


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    configure_logging(args.log_level)

    print("Carregando motor OCR...", flush=True)
    engine = OCREngine(build_config(args))
    speaker = None
    if not args.no_voice:
        from ocr_engine.tts import Speaker

        speaker = Speaker()
        if args.voice:
            speaker.voice = args.voice
        print(f"Leitura em voz alta: voz {speaker.voice} do Windows (offline)", flush=True)
    worker = CameraOCR(engine, Path(args.out), save_history=not args.no_history, speaker=speaker)
    gate = LegibilityGate(min_sharpness=args.min_sharpness)
    loaded = engine.warmup()  # carrega o modelo agora, não no primeiro frame
    print(f"Motor principal: {loaded}", flush=True)
    detect_fn, detector_name = engine.text_presence_detector()
    get_reader = None
    if detect_fn is None:
        get_reader = engine.recognizer.backend._get_reader
        get_reader()
    presence = TextPresence(
        get_reader,
        worker.reader_lock,
        pause=worker.busy,
        width=args.detect_width,
        min_regions=args.text_min_regions,
        detect_fn=detect_fn,
        detector_name=detector_name,
    )

    try:
        cap = open_camera(args.camera, args.width, args.height)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    presence.start()

    auto = args.auto
    last_auto = 0.0
    last_frame_at = time.time()
    lost = False
    print(f"Capturas em: {Path(args.out).resolve()}")
    print("ESPACO = capturar | F = forcar | A = automatico | Q/ESC = sair", flush=True)
    try:
        while True:
            ok, frame = cap.read()
            now = time.time()
            if not ok or frame is None:
                if not lost and now - last_frame_at > CAMERA_LOST_S:
                    lost = True
                    worker.camera_events.append(
                        {"code": "CAMERA_LOST", "message": f"Camera sem imagem as {datetime.now():%H:%M:%S}."}
                    )
                    print("Camera interrompida - tentando reconectar...", flush=True)
                if lost:
                    worker.status = "CAMERA INTERROMPIDA - reconectando..."
                    cap.release()
                    try:
                        cap = open_camera(args.camera, args.width, args.height)
                    except RuntimeError:
                        time.sleep(1.0)
                if cv2.waitKey(30) & 0xFF in (ord("q"), ord("Q"), 27):
                    break
                continue
            if lost:
                lost = False
                worker.camera_events.append({"code": "CAMERA_RECOVERED", "message": "Camera voltou."})
                worker.status = "Camera reconectada"
                print("Camera reconectada.", flush=True)
            last_frame_at = now

            check = gate.check(frame)
            if check.ok:
                presence.feed(frame)
            text_found = check.ok and presence.found(gate.ok_since)
            text_info = presence.info(gate.ok_since)
            if (
                auto
                and text_found
                and check.stable_for >= args.stable_seconds
                and now - last_auto >= args.interval
                and worker.submit(frame, check, text_info=text_info)
            ):
                last_auto = now

            if worker.busy.is_set():
                text_line, boxes = "TEXTO: deteccao pausada durante o OCR", []
            elif text_found:
                text_line, boxes = f"TEXTO IDENTIFICADO: {presence.last.count} regioes", presence.last.boxes
            elif not check.ok:
                text_line, boxes = "TEXTO: aguardando frame legivel", []
            else:
                text_line, boxes = "PROCURANDO TEXTO...", []
            view = draw_overlay(frame, worker.status, check, auto, worker.busy.is_set(), text_line, text_found, boxes)
            cv2.imshow(WINDOW, fit_to_screen(view))
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), ord("Q"), 27):
                break
            if key == ord(" "):
                if not check.ok:
                    print(f"Frame ilegivel ({', '.join(check.reasons)}). Ajuste ou pressione F para forcar.", flush=True)
                elif not text_found:
                    print("Nenhum texto identificado no quadro ainda. Aguarde, aproxime o texto ou pressione F para forcar.", flush=True)
                elif not worker.submit(frame, check, text_info=text_info):
                    print("OCR ainda processando a captura anterior.", flush=True)
            elif key in (ord("f"), ord("F")):
                if not worker.submit(frame, check, forced=not text_found, text_info=text_info):
                    print("OCR ainda processando a captura anterior.", flush=True)
            elif key in (ord("a"), ord("A")):
                auto = not auto
                last_auto = 0.0
                print(f"Captura automatica: {'ligada' if auto else 'desligada'}", flush=True)
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        presence.stop()
        if speaker is not None:
            speaker.close()
        cap.release()
        cv2.destroyAllWindows()
        # Não descarta a leitura em andamento ao sair; Ctrl+C abandona.
        if worker.busy.is_set():
            print("Aguardando o OCR em andamento terminar (Ctrl+C para abandonar)...", flush=True)
            try:
                while worker.busy.is_set():
                    time.sleep(0.2)
            except KeyboardInterrupt:
                print("OCR em andamento abandonado.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
