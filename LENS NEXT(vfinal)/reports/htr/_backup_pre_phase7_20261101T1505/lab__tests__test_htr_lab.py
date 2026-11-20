"""Testes do laboratório HTR: alinhamento com operações, corpus, erros e pré-processamento."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "htr"))

from metrics import align, align_ops, normalize  # noqa: E402
import errors as errors_module  # noqa: E402
import preprocessing as prep  # noqa: E402
from corpus import audit, read_reference, sample_id  # noqa: E402


# -------------------------------------------------------------- alinhamento com operações

def test_align_ops_conta_o_mesmo_que_align():
    import random

    rng = random.Random(7)
    alfabeto = "abcáç 0O1l,."
    for _ in range(200):
        a = "".join(rng.choice(alfabeto) for _ in range(rng.randint(0, 12)))
        b = "".join(rng.choice(alfabeto) for _ in range(rng.randint(0, 12)))
        operacoes = align_ops(a, b)
        contagem = align(a, b)
        assert sum(1 for o, _, _ in operacoes if o == "sub") == contagem.substitutions
        assert sum(1 for o, _, _ in operacoes if o == "del") == contagem.deletions
        assert sum(1 for o, _, _ in operacoes if o == "ins") == contagem.insertions


def test_align_ops_reconstroi_a_referencia_e_a_hipotese():
    a, b = "ação", "acao!"
    operacoes = align_ops(a, b)
    assert "".join(o for _, o, _ in operacoes if o is not None) == a
    assert "".join(h for _, _, h in operacoes if h is not None) == b


# ----------------------------------------------------------------------- classificação de erros

def test_perda_de_acento_e_classificada():
    perfil = errors_module.profile("ação", "acao")
    assert perfil.accent_lost == 2 and perfil.substitutions == 2
    assert perfil.case_errors == 0


def test_acento_inventado_e_classificado():
    assert errors_module.profile("acao", "ação").accent_added == 2


def test_erro_de_caixa_e_separado_do_acento():
    perfil = errors_module.profile("Rio", "rio")
    assert perfil.case_errors == 1 and perfil.accent_lost == 0


def test_pontuacao_e_digito_sao_contados():
    perfil = errors_module.profile("total: 42.", "total 48")
    assert perfil.punctuation_errors >= 1
    assert perfil.digit_errors >= 1


def test_fusao_e_separacao_de_palavras_contam_como_erro_de_espaco():
    assert errors_module.profile("boa noite", "boanoite").space_errors == 1
    assert errors_module.profile("boanoite", "boa noite").space_errors == 1


def test_caracteres_perdidos_e_inventados_sao_registrados():
    perfil = errors_module.profile("ab", "axb")
    assert perfil.invented_characters["x"] == 1
    perfil2 = errors_module.profile("axb", "ab")
    assert perfil2.lost_characters["x"] == 1


def test_texto_identico_nao_produz_erro():
    perfil = errors_module.profile("Ação, não!", "Ação, não!")
    assert perfil.total == 0


# --------------------------------------------------------------------------------- corpus

def test_identificador_vem_do_primeiro_numero_do_nome():
    assert sample_id("IMG_0001.JPG.jpeg") == 1
    assert sample_id("IMG_005.JPG.jpg") == 5
    assert sample_id("IMG_010.JPG.jpeg") == 10
    assert sample_id("IMG_0010_transcrição.txt") == 10
    assert sample_id("sem_numero.txt") is None


def _corpus_falso(raiz: Path, pares: int = 3, *, com_crlf: bool = True) -> Path:
    (raiz / "images").mkdir(parents=True)
    (raiz / "ground_truth").mkdir(parents=True)
    for indice in range(1, pares + 1):
        imagem = Image.new("RGB", (120, 60), "white")
        ImageDraw.Draw(imagem).text((5, 20), f"linha {indice}", fill="black")
        imagem.save(raiz / "images" / f"IMG_{indice:04d}.JPG.jpeg")
        quebra = "\r\n" if com_crlf else "\n"
        (raiz / "ground_truth" / f"IMG_{indice:04d}_transcrição.txt").write_text(
            f"linha {indice}{quebra}segunda{quebra}", encoding="utf-8")
    return raiz


def test_auditoria_aprova_corpus_integro(tmp_path):
    resultado = audit(_corpus_falso(tmp_path / "c"), detect_language=False)
    assert resultado.pairs == 3 and resultado.approved
    assert all(linha.image_hash and linha.ground_truth_hash for linha in resultado.rows)
    assert all(len(linha.image_hash) == 64 for linha in resultado.rows)


def test_auditoria_bloqueia_quando_falta_transcricao(tmp_path):
    raiz = _corpus_falso(tmp_path / "c")
    next((raiz / "ground_truth").iterdir()).unlink()
    resultado = audit(raiz, detect_language=False)
    assert not resultado.approved
    assert any("sem transcrição" in item for item in resultado.blocking_issues)


def test_auditoria_bloqueia_referencia_vazia(tmp_path):
    raiz = _corpus_falso(tmp_path / "c")
    alvo = sorted((raiz / "ground_truth").iterdir())[0]
    alvo.write_text("   \n", encoding="utf-8")
    resultado = audit(raiz, detect_language=False)
    assert not resultado.approved
    assert any("referência vazia" in item for item in resultado.blocking_issues)


def test_auditoria_bloqueia_imagem_corrompida(tmp_path):
    raiz = _corpus_falso(tmp_path / "c")
    alvo = sorted((raiz / "images").iterdir())[0]
    alvo.write_bytes(b"isto nao e uma imagem")
    resultado = audit(raiz, detect_language=False)
    assert not resultado.approved
    assert any("corrompida" in item for item in resultado.blocking_issues)


def test_leitura_uniformiza_crlf_mas_preserva_o_resto(tmp_path):
    caminho = tmp_path / "ref.txt"
    caminho.write_bytes("Ação, não!\r\nSegunda  linha \r\n".encode("utf-8"))
    texto, codificacao, avisos = read_reference(caminho)
    assert "\r" not in texto
    assert texto == "Ação, não!\nSegunda  linha \n"   # espaços e pontuação intactos
    assert codificacao == "utf-8" and any("CRLF" in a for a in avisos)


def test_ground_truth_nao_e_modificado_no_disco(tmp_path):
    raiz = _corpus_falso(tmp_path / "c")
    antes = {p: p.read_bytes() for p in sorted((raiz / "ground_truth").iterdir())}
    audit(raiz, detect_language=False)
    assert {p: p.read_bytes() for p in sorted((raiz / "ground_truth").iterdir())} == antes


# ------------------------------------------------------------------------- pré-processamento

def test_variantes_nao_alteram_a_imagem_recebida():
    original = Image.new("RGB", (80, 50), "white")
    ImageDraw.Draw(original).text((5, 10), "ação", fill="black")
    copia = original.copy()
    for nome, funcao in prep.VARIANTS.items():
        funcao(original)
        assert original.tobytes() == copia.tobytes(), f"{nome} alterou a entrada"


def test_rgba_e_composta_sobre_branco_sem_virar_preto():
    rgba = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    ImageDraw.Draw(rgba).line([(5, 20), (35, 20)], fill=(0, 0, 0, 255), width=2)
    variante = prep.original(rgba)
    assert variante.image.mode == "RGB"
    assert variante.image.getpixel((0, 0)) == (255, 255, 255)


def test_geometria_da_ampliacao_permite_voltar_a_coordenada_original():
    imagem = Image.new("RGB", (100, 60), "white")
    variante = prep.upscale(imagem, 2)
    assert variante.image.size == (200, 120)
    assert variante.geometry.to_original(50, 30) == (25.0, 15.0)


def test_variantes_declaram_nome_e_geometria():
    imagem = Image.new("RGB", (120, 80), "white")
    ImageDraw.Draw(imagem).text((10, 20), "teste", fill="black")
    for nome, funcao in prep.VARIANTS.items():
        variante = funcao(imagem)
        assert variante.name and isinstance(variante.geometry, prep.Geometry)
        assert variante.image.mode == "RGB"


# ------------------------------------------------------- Fase 7: candidatos e modos de métrica

import paddle_engines  # noqa: E402
import engines as engines_module  # noqa: E402
from metrics import ItemResult  # noqa: E402


def test_catalogo_cobre_os_candidatos_exigidos():
    catalogo = paddle_engines.catalog()
    for identificador in ("ppocr-v5-server", "ppocr-v5-mobile", "ppocr-v5-latin-mobile",
                          "ppocr-v6-medium", "ppocr-v5-server-rec-only"):
        assert identificador in catalogo, identificador


def test_cada_candidato_declara_idiomas_e_evidencia_de_manuscrito_separadamente():
    """A distinção central da Fase F: idioma suportado não é manuscrito suportado."""

    for identificador, entrada in paddle_engines.catalog().items():
        motor = entrada["factory"]()
        assert motor.card.documented_languages.strip()
        assert motor.card.documented_handwriting.strip()
        assert motor.card.documented_languages != motor.card.documented_handwriting


def test_candidato_latino_nao_declara_manuscrito():
    motor = paddle_engines.build("ppocr-v5-latin-mobile")
    assert "NÃO DOCUMENTADO" in motor.card.documented_handwriting
    assert "47 idiomas" in motor.card.documented_languages


def test_candidatos_registram_o_runtime():
    assert paddle_engines.build("ppocr-v5-server").runtime == "paddlepaddle"
    assert engines_module.PpOcrCurrent.runtime == "onnxruntime"


def test_candidato_sem_paddleocr_fica_indisponivel_com_motivo():
    disponivel, detalhe = paddle_engines.build("ppocr-v5-server").available()
    if not disponivel:
        assert "paddleocr" in detalhe.lower() or "paddlepaddle" in detalhe.lower()


def test_build_resolve_candidatos_e_envelope_de_recortes():
    assert engines_module.build("ppocr-v5-server").id == "ppocr-v5-server"
    envelope = engines_module.build("ppocr-v5-server+linecrops")
    assert envelope.id == "ppocr-v5-server+linecrops"
    with pytest.raises(ValueError):
        engines_module.build("inexistente")


def test_modo_normalizado_so_ajusta_espaco():
    assert normalize("a  b \n c ", form="normalizado") == "a b\nc"
    assert normalize("Ação, não!", form="normalizado") == "Ação, não!"
    with pytest.raises(ValueError):
        normalize("x", form="sem_acento")


def test_modo_estrito_e_normalizado_divergem_so_no_espacamento():
    estrito = ItemResult("i", "a  b", "a b")
    normalizado = ItemResult("i", "a  b", "a b", form="normalizado")
    assert estrito.chars.total == 1 and normalizado.chars.total == 0
    acento_estrito = ItemResult("i", "ação", "acao")
    acento_normalizado = ItemResult("i", "ação", "acao", form="normalizado")
    assert acento_estrito.chars.total == acento_normalizado.chars.total == 2


def test_otsu_e_variante_registrada_e_binaria():
    imagem = Image.new("RGB", (120, 60), "white")
    ImageDraw.Draw(imagem).text((10, 20), "teste", fill="black")
    variante = prep.VARIANTS["otsu"](imagem)
    assert variante.name == "otsu"
    tons = set(variante.image.convert("L").getdata())
    assert tons <= {0, 255}, "Otsu deve produzir imagem binária"
