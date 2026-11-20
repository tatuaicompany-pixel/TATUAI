"""Registro dos detectores e ligação com o roteador.

Um detector responde se uma característica (manuscrito, fórmulas, notação musical, marcas) está
presente e **onde** está. Os algoritmos vivem em `lens_next.detection`; aqui ficam o registro, a
conversão para o contrato de roteamento e o tratamento de falhas.

Estados, sem confundi-los:

* `detected` — há regiões com evidência suficiente;
* `not_detected` — o detector examinou a entrada e não encontrou evidência (não é ausência de
  conteúdo);
* `unavailable` — sem implementação, modelo ou dependência;
* `failed` — erro durante a execução. Nunca é convertido em `not_detected`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from PIL import Image

from ..contracts import Region, RoutingSignal
from ..detection import ContentKind, DetectFn, Detection, DetectedRegion
from ..detection import handwriting as handwriting_detection
from ..logging_setup import get_logger

log = get_logger("orchestrator.detectors")


@dataclass(frozen=True)
class Detector:
    id: str
    name: str
    implies_capability: str | None
    content_kind: ContentKind
    unavailable_detail: str
    known_limitations: tuple[str, ...] = field(default_factory=tuple)
    detect: DetectFn | None = None  # None = não instalado


DETECTORS: tuple[Detector, ...] = (
    Detector("handwriting", "Texto manuscrito", "htr", "handwriting",
             "Detector de manuscrito não instalado; presença de manuscrito não verificada.",
             handwriting_detection.LIMITATIONS, handwriting_detection.detect),
    Detector("math", "Expressões matemáticas", "math", "math",
             "Detector de fórmulas não instalado; presença de fórmulas não verificada."),
    Detector("music_notation", "Notação musical", "omr", "music_notation",
             "Detector de partituras não instalado; presença de notação musical não verificada."),
    Detector("marks", "Marcas e gabaritos", "omr", "marks",
             "Detector de marcas/bolhas não instalado; presença de formulários de marcação não verificada."),
)

VISUAL_SCRIPT_DETECTOR = Detector(
    "script_visual", "Escrita (análise visual)", None, "printed_text",
    "Classificador visual de escrita não instalado; a escrita é identificada depois, pelo texto reconhecido.",
)


def _regions(detector: Detector, found: tuple[DetectedRegion, ...], offset: int) -> list[Region]:
    if detector.implies_capability is None:
        return []
    return [
        Region(
            id=f"p{item.page_index + 1}-{detector.id}-{offset + number}",
            page_index=item.page_index,
            bbox=tuple(float(v) for v in item.bbox),  # type: ignore[arg-type]
            content_kind=detector.content_kind,
            capability=detector.implies_capability,
            source="detector",
            detector_id=detector.id,
            confidence=item.confidence,
            evidence=item.evidence,
        )
        for number, item in enumerate(found, start=1)
    ]


def _unavailable(detector: Detector) -> RoutingSignal:
    """Detector que não executou não reporta limitações de método: elas descreveriam um método
    que não rodou e só acrescentariam ruído ao plano de roteamento."""

    return RoutingSignal(detector_id=detector.id, name=detector.name, status="unavailable",
                         detail=detector.unavailable_detail)


def run_detector(detector: Detector, pages: list[Image.Image], *, first_index: int = 0) -> RoutingSignal:
    """Executa um detector sobre as páginas recebidas e devolve um único sinal de roteamento."""

    if detector.detect is None:
        return _unavailable(detector)
    if not pages:
        return RoutingSignal(detector_id=detector.id, name=detector.name, status="unavailable",
                             detail=f"{detector.name}: nenhuma página foi entregue ao detector.")

    regions: list[Region] = []
    details: list[str] = []
    limitations: list[str] = list(detector.known_limitations)
    confidences: list[float] = []
    method = ""
    failures: list[str] = []
    for position, image in enumerate(pages):
        index = first_index + position
        try:
            detection: Detection = detector.detect(index, image)
        except Exception as exc:  # falha do detector nunca vira "não detectado"
            log.warning("detector %s falhou na página %d: %s", detector.id, index + 1, type(exc).__name__)
            failures.append(f"página {index + 1}: {type(exc).__name__}")
            continue
        method = detection.method or method
        for item in detection.limitations:
            if item not in limitations:
                limitations.append(item)
        if detection.status == "failed":
            failures.append(f"página {index + 1}: {detection.detail}")
            continue
        found = _regions(detector, detection.regions, offset=len(regions))
        if detection.status == "detected" and not found:
            # Positivo sem região não aciona motor algum: exigiria varrer a página inteira.
            details.append(f"Página {index + 1}: sinal positivo sem região delimitada, descartado.")
            continue
        regions.extend(found)
        if detection.confidence is not None:
            confidences.append(detection.confidence)
        details.append(f"Página {index + 1}: {detection.detail}")

    if failures and not regions:
        return RoutingSignal(detector_id=detector.id, name=detector.name, status="failed",
                             detail=f"{detector.name} falhou em {len(failures)} página(s): " + "; ".join(failures),
                             limitations=limitations, method=method)
    if failures:
        limitations.append(f"Falha em {len(failures)} página(s): " + "; ".join(failures))
    status = "detected" if regions else "not_detected"
    return RoutingSignal(detector_id=detector.id, name=detector.name, status=status,
                         confidence=max(confidences) if confidences and regions else None,
                         detail=" ".join(details) or f"{detector.name}: nada a relatar.",
                         regions=regions, limitations=limitations, method=method)


def run_detectors(pages: list[Image.Image], detectors: tuple[Detector, ...] = DETECTORS,
                  *, first_index: int = 0) -> list[RoutingSignal]:
    return [run_detector(detector, pages, first_index=first_index) for detector in detectors]


def run_visual_script_detector(pages: list[Image.Image]) -> RoutingSignal:
    return run_detector(VISUAL_SCRIPT_DETECTOR, pages)


def merge_signals(per_page: list[list[RoutingSignal]]) -> list[RoutingSignal]:
    """Funde os sinais de várias páginas num sinal por detector, preservando regiões e estados."""

    order: list[str] = []
    grouped: dict[str, list[RoutingSignal]] = {}
    for signals in per_page:
        for signal in signals:
            if signal.detector_id not in grouped:
                grouped[signal.detector_id] = []
                order.append(signal.detector_id)
            grouped[signal.detector_id].append(signal)

    merged: list[RoutingSignal] = []
    for detector_id in order:
        group = grouped[detector_id]
        regions = [region for signal in group for region in signal.regions]
        limitations: list[str] = []
        for signal in group:
            for item in signal.limitations:
                if item not in limitations:
                    limitations.append(item)
        statuses = {signal.status for signal in group}
        if regions:
            status = "detected"
        elif "failed" in statuses and statuses <= {"failed", "unavailable"}:
            status = "failed"
        elif statuses == {"unavailable"}:
            status = "unavailable"
        else:
            status = "not_detected"
        confidences = [s.confidence for s in group if s.confidence is not None]
        merged.append(RoutingSignal(
            detector_id=detector_id, name=group[0].name, status=status,  # type: ignore[arg-type]
            confidence=max(confidences) if confidences and regions else None,
            detail=" ".join(dict.fromkeys(s.detail for s in group)),
            regions=regions, limitations=limitations,
            method=next((s.method for s in group if s.method), ""),
        ))
    return merged


def full_page_regions(sizes: list[tuple[int, int]], capability: str) -> list[Region]:
    """Regiões implícitas da capacidade base: a página inteira, uma por página."""

    return [
        Region(id=f"p{index + 1}-full", page_index=index, bbox=(0.0, 0.0, float(width), float(height)),
               content_kind="printed_text", capability=capability, source="full_page",
               evidence="Capacidade base: nenhum detector delimita o texto impresso antes do reconhecimento.")
        for index, (width, height) in enumerate(sizes)
    ]


__all__ = ["DETECTORS", "Detection", "DetectedRegion", "Detector", "VISUAL_SCRIPT_DETECTOR",
           "full_page_regions", "merge_signals", "run_detector", "run_detectors",
           "run_visual_script_detector"]
