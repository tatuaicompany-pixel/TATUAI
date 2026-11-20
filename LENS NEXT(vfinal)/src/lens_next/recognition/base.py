"""Protocolo comum de motores de reconhecimento (locais ou remotos).

Todo motor — OCR impresso, HTR, matemática, OMR — implementa esta interface. O orquestrador nunca
conhece detalhes internos do motor; a interface (frontend) nunca acessa motores diretamente.
Motores remotos deverão declarar `remote=True` e só podem ser usados com consentimento registrado.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from PIL import Image


@dataclass(frozen=True)
class EngineInfo:
    id: str
    name: str
    version: str
    capability: str
    maturity: str  # "provisional" (não promovido) | "approved" (aprovado por benchmark + auditoria)
    license: str
    model_ids: tuple[str, ...]
    languages: tuple[str, ...]
    devices: tuple[str, ...]
    memory_estimate_mb: int
    remote: bool = False
    priority: int = 100  # menor = preferido quando há mais de um motor para a mesma capacidade
    script_options: tuple[str, ...] = ()  # escritas que aceitam escolha manual (recognize_page(script_hint=...))


@dataclass(frozen=True)
class RawLine:
    text: str
    confidence: float | None
    polygon: tuple[tuple[float, float], ...]
    script: str | None = None         # chave do reconhecedor por escrita que leu a linha (ex.: "latin")
    recognizer_id: str | None = None  # modelo que leu a linha (ex.: "latin_PP-OCRv5_mobile_rec")
    direction: str = "ltr"            # "rtl" quando o texto foi convertido para a ordem lógica


@dataclass(frozen=True)
class ScriptCandidateScore:
    script: str
    score: float
    lines_won: int


@dataclass(frozen=True)
class PageScriptAnalysis:
    """Identificação visual de escrita feita pelo motor numa página (antes de reconhecer todas as linhas)."""

    method: str
    mode: str                 # "auto" | "manual"
    status: str               # identified | ambiguous | undetermined | no_text | manual
    script: str | None        # reconhecedor principal da página
    secondary: tuple[str, ...]
    candidates: tuple[ScriptCandidateScore, ...]
    margin: float | None
    probe_lines: int
    informative_lines: int
    detail: str
    lines_flipped: int = 0    # linhas giradas 180° pelo classificador de orientação de linha


@dataclass(frozen=True)
class RecognitionOutput:
    lines: list[RawLine]
    script: PageScriptAnalysis | None = None
    model_ids: tuple[str, ...] = field(default_factory=tuple)  # modelos efetivamente usados nesta página


class RecognitionEngine(ABC):
    info: EngineInfo

    @abstractmethod
    def installed(self) -> tuple[bool, str]:
        """(instalado?, detalhe legível)."""

    @property
    @abstractmethod
    def loaded(self) -> bool: ...

    @abstractmethod
    def load(self, device: str) -> None: ...

    @abstractmethod
    def unload(self) -> None: ...

    @abstractmethod
    def recognize(self, image: Image.Image) -> list[RawLine]:
        """Reconhece uma página RGB. Não pode alterar a imagem recebida."""

    def recognize_page(self, image: Image.Image, *, script_hint: str | None = None) -> RecognitionOutput:
        """Reconhece uma página e devolve linhas + diagnóstico. Motores sem roteamento por escrita ignoram o
        `script_hint` (que o roteador só envia a motores que o declaram em `info.script_options`)."""

        return RecognitionOutput(lines=self.recognize(image))
