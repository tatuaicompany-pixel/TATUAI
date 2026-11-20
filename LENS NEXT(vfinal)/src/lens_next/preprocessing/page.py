"""Preparo adaptativo da página antes do reconhecimento (page-prep/1).

Aplica somente o que tem evidência de benefício e somente quando necessário:

* **Orientação da página (0/90/180/270)** — classificador oficial PP-LCNet_x1_0_doc_ori. A rotação só é aplicada
  com confiança ≥ 0,85 E em imagens com proporção de página (lado maior/menor ≤ 2). Medido no LENS NEXT: páginas
  giradas sintéticas → 0,92; no corpus real de 30 fotos em pé, os 3 rótulos não nulos tinham confiança 0,39–0,66
  (falsos); em faixas largas de texto (proporção ~6), o classificador — que vê só o recorte central 224×224 — deu
  falsos 180° com confiança ≥ 0,85 em 14 de 88 imagens da calibração, por isso fica fora desse domínio.
  A página corrigida passa a ser a página do resultado (prévia e coordenadas no mesmo referencial).
* **Autocontraste (corte de 1%)** — só para a entrada do reconhecimento e só quando o contraste medido é baixo
  (desvio-padrão de luminância < 35, mesmo limiar "regular" da análise de qualidade). A geometria não muda.

Não aplicados de propósito (Fase 7, reports/htr/PHASE7_FINAL_AUDIT.md §1): binarização (Otsu −3,4 p.p. de CER),
CLAHE (−1,7 p.p.) e filtros de ruído — degradaram o reconhecimento. A inclinação pequena e a perspectiva de cada
linha são tratadas pelo detector (caixas quadriláteras) e pelo recorte por perspectiva de cada linha;
desempenamento de página inteira (UVDoc) não está instalado.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

from ..contracts import PagePreprocessing, QualityReport
from ..logging_setup import get_logger
from ..recognition.ppocrv5.manifest import DOC_ORI_MODEL
from ..recognition.ppocrv5.store import ModelStore

PREPROCESS_METHOD = "page-prep/1"
ORIENTATION_MIN_CONFIDENCE = 0.85
ORIENTATION_MAX_ASPECT = 2.0  # domínio do classificador: páginas de documento (A4 1,41; foto 4:3 1,33; 16:9 1,78)
LOW_CONTRAST_STD = 35.0
AUTOCONTRAST_CUTOFF = 1

# rótulo do classificador = rotação HORÁRIA presente na imagem; a correção gira no sentido anti-horário
_CORRECTION = {
    90: Image.Transpose.ROTATE_90,    # PIL ROTATE_90 = 90° anti-horário
    180: Image.Transpose.ROTATE_180,
    270: Image.Transpose.ROTATE_270,
}

log = get_logger("preprocessing.page")


@dataclass(frozen=True)
class PagePlan:
    rotation: int        # rotação horária detectada (0 = nenhuma correção)
    autocontrast: bool
    report: PagePreprocessing


class PagePreparer:
    def __init__(self, store: ModelStore | None, *, threads: int | None = 2):
        self._store = store
        self._threads = threads
        self._classifier = None
        self._lock = threading.Lock()

    @property
    def orientation_available(self) -> bool:
        return self._store is not None and self._store.quick_status(DOC_ORI_MODEL).present

    def _orientation(self):
        from ..recognition.ppocrv5.onnx_ops import DocumentOrientation

        if self._classifier is None:
            assert self._store is not None
            self._classifier = DocumentOrientation(self._store.root / DOC_ORI_MODEL, threads=self._threads)
        return self._classifier

    def unload(self) -> None:
        with self._lock:
            self._classifier = None

    def plan(self, image: Image.Image, quality: QualityReport | None) -> PagePlan:
        steps: list[str] = []
        rotation, status, confidence = 0, "unavailable", None
        detail_parts: list[str] = []
        aspect = max(image.size) / max(1, min(image.size))
        if self.orientation_available and aspect > ORIENTATION_MAX_ASPECT:
            status = "not_applicable"
            detail_parts.append(f"Orientação não verificada: proporção {aspect:.1f} fora do domínio do classificador "
                                f"de páginas (≤ {ORIENTATION_MAX_ASPECT:.0f}); linhas invertidas ainda são tratadas "
                                f"linha a linha pelo motor.")
        elif self.orientation_available:
            try:
                with self._lock:
                    bgr = np.ascontiguousarray(np.asarray(image.convert("RGB"))[:, :, ::-1])
                    label, confidence = self._orientation().classify(bgr)
                confidence = round(confidence, 4)
                if label == 0:
                    status = "not_needed"
                    detail_parts.append("Página já está em pé.")
                elif confidence >= ORIENTATION_MIN_CONFIDENCE:
                    rotation, status = label, "applied"
                    steps.append(f"rotação de {label}° corrigida (confiança {confidence:.2f})")
                    detail_parts.append(f"Página girada {label}° no sentido horário foi endireitada.")
                else:
                    status = "low_confidence"
                    detail_parts.append(f"Possível rotação de {label}° com confiança {confidence:.2f} "
                                        f"(< {ORIENTATION_MIN_CONFIDENCE}); página mantida como recebida.")
            except Exception as exc:  # falha do classificador não impede o reconhecimento
                status = "failed"
                log.warning("classificador de orientação falhou: %s", type(exc).__name__)
                detail_parts.append("Classificador de orientação falhou; página mantida como recebida.")
        else:
            detail_parts.append("Classificador de orientação de página não instalado.")
        autocontrast = quality is not None and quality.contrast_std < LOW_CONTRAST_STD
        if autocontrast:
            steps.append(f"autocontraste (corte {AUTOCONTRAST_CUTOFF}%) — contraste baixo "
                         f"({quality.contrast_std:.1f} < {LOW_CONTRAST_STD:.0f})")
            detail_parts.append("Contraste baixo: autocontraste aplicado só à entrada do reconhecimento.")
        report = PagePreprocessing(
            method=PREPROCESS_METHOD, rotation_degrees=rotation, orientation_status=status,  # type: ignore[arg-type]
            orientation_confidence=confidence, steps=steps, detail=" ".join(detail_parts),
        )
        return PagePlan(rotation=rotation, autocontrast=autocontrast, report=report)


def upright(image: Image.Image, plan: PagePlan | None) -> Image.Image:
    """Página no referencial do resultado (prévia, coordenadas e reconhecimento)."""

    if plan is None or plan.rotation not in _CORRECTION:
        return image
    return image.transpose(_CORRECTION[plan.rotation])


def recognition_input(image: Image.Image, plan: PagePlan | None) -> Image.Image:
    """Entrada do reconhecimento: página em pé + ajustes radiométricos (sem mudar a geometria)."""

    image = upright(image, plan)
    if plan is not None and plan.autocontrast:
        image = ImageOps.autocontrast(image.convert("RGB"), cutoff=AUTOCONTRAST_CUTOFF)
    return image
