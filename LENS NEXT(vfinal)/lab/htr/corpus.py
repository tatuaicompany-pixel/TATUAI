"""Auditoria e manifesto do corpus HTR (Fase 2).

O corpus fica **fora do repositório**: este módulo recebe o caminho por parâmetro, lê, confere e
emite `manifest.csv` + relatório. Não renomeia, não move e não altera arquivo algum — o ground
truth é referência imutável.

Pareamento pelo **identificador numérico** do nome, nunca por comparação literal: os nomes têm
extensões duplicadas e grafias diferentes (`IMG_0001.JPG.jpeg`, `IMG_005.JPG.jpg`,
`IMG_010.JPG.jpeg`), e a descompactação pode ainda mutilar acentos do nome da transcrição.
"""

from __future__ import annotations

import csv
import hashlib
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PIL import Image

MANIFEST_VERSION = "htr-corpus/1"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
_ID = re.compile(r"(\d+)")


def sample_id(name: str) -> int | None:
    """Primeiro número do nome do arquivo. `IMG_005.JPG.jpg` e `IMG_0005_x.txt` → 5."""

    match = _ID.search(name)
    return int(match.group(1)) if match else None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for bloco in iter(lambda: handle.read(1 << 20), b""):
            digest.update(bloco)
    return digest.hexdigest()


def read_reference(path: Path) -> tuple[str, str, list[str]]:
    """Lê a transcrição preservando o conteúdo. Devolve (texto, codificação, avisos).

    Só CRLF→LF é uniformizado (permitido pelo protocolo): é representação técnica de quebra de
    linha, não conteúdo. Nada mais é tocado — acento, pontuação, caixa e espaço ficam como estão.
    """

    avisos: list[str] = []
    bruto = path.read_bytes()
    codificacao = "utf-8"
    if bruto.startswith(b"\xef\xbb\xbf"):
        codificacao = "utf-8-sig"
    try:
        texto = bruto.decode(codificacao)
    except UnicodeDecodeError:
        codificacao = "cp1252"
        texto = bruto.decode(codificacao, errors="replace")
        avisos.append("não é UTF-8; lido como cp1252 com substituição — revisar")
    if "\r\n" in texto:
        avisos.append("CRLF uniformizado para LF (apenas representação de quebra de linha)")
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    if texto != unicodedata.normalize("NFC", texto):
        avisos.append("transcrição não está em NFC; a métrica normaliza para NFC na comparação")
    if not texto.strip():
        avisos.append("referência vazia")
    return texto, codificacao, avisos


@dataclass
class SampleRow:
    sample_id: int
    image_path: str
    ground_truth_path: str
    width: int | None
    height: int | None
    format: str
    color_mode: str
    image_hash: str
    ground_truth_hash: str
    character_count: int
    non_space_character_count: int
    word_count: int
    line_count: int
    encoding: str
    language: str
    handwriting_style: str
    document_category: str
    annotation_notes: str


@dataclass
class CorpusAudit:
    manifest_version: str
    corpus_root: str
    images: int
    references: int
    pairs: int
    rows: list[SampleRow] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)

    @property
    def approved(self) -> bool:
        """Critério da Fase 2: 30 imagens, 30 transcrições e 30 associações válidas."""

        return self.images == self.references == self.pairs and not self.blocking_issues

    @property
    def blocking_issues(self) -> list[str]:
        return [i for i in self.issues if i.startswith("BLOQUEIO")]


def _language_of(text: str) -> tuple[str, str]:
    """Idioma pelo texto da referência, com o identificador já existente na aplicação.

    Não inventa: abaixo do limiar do próprio identificador devolve `unknown` e pede revisão.
    """

    try:
        import sys

        raiz = Path(__file__).resolve().parents[2] / "src"
        if str(raiz) not in sys.path:
            sys.path.insert(0, str(raiz))
        from lens_next.language import identify_language, identify_scripts
    except Exception:
        return "unknown", "identificador de idioma indisponível — revisar"

    scripts = identify_scripts(text)
    relatorio = identify_language(text, ["pt", "en", "es", "fr", "de", "it"], scripts)
    if relatorio.status != "identified" or not relatorio.language:
        return "unknown", f"idioma não identificado pelo texto ({relatorio.status}) — revisar"
    return relatorio.language, ""


def audit(corpus_root: Path, *, detect_language: bool = True) -> CorpusAudit:
    images_dir, refs_dir = corpus_root / "images", corpus_root / "ground_truth"
    if not images_dir.is_dir() or not refs_dir.is_dir():
        raise FileNotFoundError(f"esperado {corpus_root}/images e {corpus_root}/ground_truth")

    imagens: dict[int, list[Path]] = {}
    for caminho in sorted(images_dir.iterdir()):
        if caminho.is_file() and caminho.suffix.lower() in IMAGE_SUFFIXES:
            identificador = sample_id(caminho.name)
            if identificador is None:
                continue
            imagens.setdefault(identificador, []).append(caminho)
    referencias: dict[int, list[Path]] = {}
    for caminho in sorted(refs_dir.iterdir()):
        if caminho.is_file() and caminho.suffix.lower() == ".txt":
            identificador = sample_id(caminho.name)
            if identificador is None:
                continue
            referencias.setdefault(identificador, []).append(caminho)

    total_imagens = sum(len(v) for v in imagens.values())
    total_refs = sum(len(v) for v in referencias.values())
    resultado = CorpusAudit(MANIFEST_VERSION, str(corpus_root), total_imagens, total_refs, 0)

    for identificador, caminhos in sorted(imagens.items()):
        if len(caminhos) > 1:
            resultado.issues.append(
                f"BLOQUEIO id {identificador}: {len(caminhos)} imagens com o mesmo identificador "
                f"({', '.join(p.name for p in caminhos)})")
    for identificador, caminhos in sorted(referencias.items()):
        if len(caminhos) > 1:
            resultado.issues.append(
                f"BLOQUEIO id {identificador}: {len(caminhos)} transcrições com o mesmo identificador")
    for identificador in sorted(set(imagens) - set(referencias)):
        resultado.issues.append(f"BLOQUEIO id {identificador}: imagem sem transcrição")
    for identificador in sorted(set(referencias) - set(imagens)):
        resultado.issues.append(f"BLOQUEIO id {identificador}: transcrição sem imagem")

    for identificador in sorted(set(imagens) & set(referencias)):
        imagem, referencia = imagens[identificador][0], referencias[identificador][0]
        notas: list[str] = []
        largura = altura = None
        formato = color_mode = "ilegível"
        try:
            with Image.open(imagem) as handle:
                handle.verify()
            with Image.open(imagem) as handle:
                largura, altura = handle.size
                formato = handle.format or "desconhecido"
                color_mode = handle.mode
        except Exception as exc:
            notas.append(f"imagem ilegível: {type(exc).__name__}")
            resultado.issues.append(f"BLOQUEIO id {identificador}: imagem corrompida ({imagem.name})")

        texto, codificacao, avisos = read_reference(referencia)
        notas.extend(avisos)
        if not texto.strip():
            resultado.issues.append(f"BLOQUEIO id {identificador}: referência vazia")
        idioma, nota_idioma = _language_of(texto) if detect_language else ("unknown", "detecção desligada")
        if nota_idioma:
            notas.append(nota_idioma)

        resultado.rows.append(SampleRow(
            sample_id=identificador,
            image_path=imagem.name,
            ground_truth_path=referencia.name,
            width=largura, height=altura, format=formato, color_mode=color_mode,
            image_hash=sha256(imagem), ground_truth_hash=sha256(referencia),
            character_count=len(texto),
            non_space_character_count=sum(1 for c in texto if not c.isspace()),
            word_count=len(texto.split()),
            line_count=len([linha for linha in texto.split("\n") if linha.strip()]),
            encoding=codificacao,
            language=idioma,
            handwriting_style="unknown",      # não é determinável automaticamente — revisão humana
            document_category="unknown",      # idem
            annotation_notes="; ".join(notas),
        ))
        resultado.pairs += 1

    if color_modes := {r.color_mode for r in resultado.rows} - {"RGB", "L"}:
        resultado.issues.append(f"atenção: modos de cor que exigem tratamento: {sorted(color_modes)}")
    return resultado


def write_manifest(resultado: CorpusAudit, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    campos = list(asdict(resultado.rows[0]).keys()) if resultado.rows else []
    with destino.open("w", encoding="utf-8", newline="") as handle:
        escritor = csv.DictWriter(handle, fieldnames=campos)
        escritor.writeheader()
        for linha in resultado.rows:
            escritor.writerow(asdict(linha))
    return destino


__all__ = ["CorpusAudit", "MANIFEST_VERSION", "SampleRow", "audit", "read_reference", "sample_id",
           "sha256", "write_manifest"]
