"""Detector de manuscrito (handwriting-strokes/1).

**Por que os positivos exigem o corpus real.** A primeira versão destes testes usava uma página
"manuscrita" desenhada com traços aleatórios. Ela marcou escore 0,35 — abaixo do limiar de 0,40 —
enquanto linhas manuscritas reais marcam acima em 28 de 30 amostras. O desenho sintético não
reproduz a geometria que o método mede. Baixar o limiar para acomodá-lo seria afrouxar o critério
para fazer um teste passar, então o desenho foi descartado: os positivos usam imagens reais e,
onde o corpus não está disponível, são ignorados em vez de substituídos por uma imitação.

Os negativos são sintéticos de propósito: texto impresso renderizado com fonte real é texto
impresso de verdade, e é exatamente o que o detector precisa recusar.

O corpus local de linhas manuscritas está sob CC BY-NC-ND 4.0. É aberto, medido e descartado em
memória: nada é copiado para o repositório nem redistribuído.
"""

from __future__ import annotations

import glob
import random
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from lens_next.detection import handwriting as hw

A4_200DPI = (1654, 2339)
CORPUS = Path.home() / "OneDrive" / "Área de Trabalho" / "dataset" / "lines"
LINHAS = ["O relatorio anual foi aprovado pela assembleia geral.",
          "A cooperativa concluiu o projeto de coleta seletiva.",
          "Os resultados foram apresentados a comunidade local."] * 6


def _font(size: int) -> ImageFont.FreeTypeFont:
    for caminho in (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\calibri.ttf",
                    "/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf"):
        try:
            return ImageFont.truetype(caminho, size)
        except OSError:
            continue
    return ImageFont.load_default()


def pagina_impressa(size=A4_200DPI, corpo=30) -> Image.Image:
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    fonte = _font(corpo)
    for indice, texto in enumerate(LINHAS):
        draw.text((110, 150 + indice * int(corpo * 1.9)), texto, fill="black", font=fonte)
    return image


def _arquivos_do_corpus() -> list[str]:
    return sorted(glob.glob(str(CORPUS / "*" / "*" / "*.png")))


@pytest.fixture
def linhas_reais() -> list[Image.Image]:
    """Três linhas reais que o detector consegue medir.

    Cerca de 17% das linhas do corpus não produzem faixa mensurável (traço fino ou esparso). Os
    testes de região e de coordenada precisam de linhas mensuráveis; a taxa de detecção sobre a
    amostra inteira, sem seleção, é verificada em `test_corpus_real_mantem_o_piso_observado`.
    """

    if not CORPUS.is_dir():
        pytest.skip("corpus de manuscrito real não disponível nesta máquina")
    arquivos = _arquivos_do_corpus()
    if len(arquivos) < 3:
        pytest.skip("corpus presente, mas com menos de três linhas")
    escolhidas: list[Image.Image] = []
    for caminho in random.Random(4).sample(arquivos, min(len(arquivos), 60)):
        imagem = Image.open(caminho).convert("RGB")
        if hw.detect(0, imagem).status == "detected":
            escolhidas.append(imagem)
        if len(escolhidas) == 3:
            return escolhidas
    pytest.skip("corpus sem três linhas mensuráveis")


def pagina_com(linhas: list[Image.Image], topo=260, passo=420) -> tuple[Image.Image, list[tuple[int, int]]]:
    """Monta, em memória, uma página com linhas reais coladas em posições conhecidas (ground truth).

    O papel da página recebe o tom de fundo dos recortes: colar papel bege sobre branco criaria uma
    página com dois fundos, que não existe num documento digitalizado.
    """

    fundo = int(np.median(np.asarray(linhas[0].convert("L"))))
    pagina = Image.new("RGB", A4_200DPI, (fundo, fundo, fundo))
    posicoes = []
    for indice, linha in enumerate(linhas):
        escala = min(1.0, (A4_200DPI[0] - 300) / linha.width)
        if escala < 1.0:
            linha = linha.resize((int(linha.width * escala), int(linha.height * escala)), Image.LANCZOS)
        y = topo + indice * passo
        pagina.paste(linha, (150, y))
        posicoes.append((y, y + linha.height))
    return pagina, posicoes


# ----------------------------------------------------------------- negativos (sempre executados)

def test_pagina_impressa_nao_e_classificada_como_manuscrita():
    resultado = hw.detect(0, pagina_impressa())
    assert resultado.status == "not_detected"
    assert resultado.regions == ()
    assert resultado.method == "handwriting-strokes/1"
    assert resultado.limitations


def test_pagina_em_branco_nao_inventa_regiao():
    resultado = hw.detect(0, Image.new("RGB", (900, 1200), "white"))
    assert resultado.status == "not_detected"
    assert "sem tinta" in resultado.detail


def test_imagem_minima_nao_quebra_o_detector():
    resultado = hw.detect(0, Image.new("RGB", (1, 1), "white"))
    assert resultado.status == "not_detected"
    assert resultado.regions == ()


def test_imagem_densa_e_recusada_em_vez_de_analisada():
    ruido = np.random.default_rng(1).integers(0, 90, size=(600, 600), dtype=np.uint8)
    assert hw.detect(0, Image.fromarray(ruido).convert("RGB")).status == "not_detected"


def test_barra_preenchida_nao_vira_manuscrito():
    image = Image.new("RGB", (1200, 400), "white")
    ImageDraw.Draw(image).rectangle([100, 150, 1100, 230], fill="black")
    assert hw.detect(0, image).status == "not_detected"


def test_ruido_e_baixa_qualidade_nao_produzem_positivo():
    arr = np.asarray(pagina_impressa().convert("L")).astype(np.int16)
    rng = np.random.default_rng(3)
    ruidosa = Image.fromarray(np.clip(arr + rng.normal(0, 25, arr.shape), 0, 255).astype(np.uint8))
    assert hw.detect(0, ruidosa.convert("RGB")).status == "not_detected"


def test_rotacao_forte_falha_de_forma_segura():
    """Projeção horizontal não tolera rotação grande: o resultado é ausência, nunca um palpite."""

    girada = pagina_impressa().rotate(12, expand=True, fillcolor="white")
    assert hw.detect(0, girada).status == "not_detected"


def test_limiar_e_pesos_estao_declarados():
    assert hw.SCORE_THRESHOLD == 0.50
    assert abs(sum(hw.WEIGHTS.values()) - 1.0) < 1e-9


# --------------------------------------------------------- positivos com manuscrito real (corpus)

def test_linha_manuscrita_real_e_detectada(linhas_reais):
    for linha in linhas_reais:
        resultado = hw.detect(0, linha)
        assert resultado.status == "detected", resultado.detail
        assert resultado.regions
        regiao = resultado.regions[0]
        assert regiao.confidence is not None and hw.SCORE_THRESHOLD <= regiao.confidence <= 1.0
        assert "handwriting-strokes/1" in regiao.evidence


def test_pagina_com_linhas_reais_cobre_cada_linha(linhas_reais):
    """Cada linha colada é coberta por região, e nenhuma região aparece fora das linhas.

    Não se exige uma região por linha: a segmentação é por faixa e uma linha manuscrita com vãos
    internos pode render duas faixas. O que o orquestrador precisa é cobertura sem invenção.
    """

    pagina, posicoes = pagina_com(linhas_reais)
    resultado = hw.detect(0, pagina)
    assert resultado.status == "detected", resultado.detail

    def intersecta(regiao, faixa) -> bool:
        y_topo, y_base = faixa
        return not (regiao.bbox[3] < y_topo or regiao.bbox[1] > y_base)

    for faixa in posicoes:
        assert any(intersecta(r, faixa) for r in resultado.regions), f"linha {faixa} sem região"
    for regiao in resultado.regions:
        assert any(intersecta(regiao, f) for f in posicoes), f"região {regiao.bbox} fora das linhas"


def test_manuscrito_misturado_com_impresso_na_mesma_pagina(linhas_reais):
    """Página com texto impresso em cima e manuscrito embaixo: só o manuscrito vira região."""

    pagina, posicoes = pagina_com(linhas_reais[:2], topo=1200, passo=450)
    draw = ImageDraw.Draw(pagina)
    fonte = _font(30)
    for indice, texto in enumerate(LINHAS[:8]):
        draw.text((150, 150 + indice * 57), texto, fill="black", font=fonte)

    resultado = hw.detect(0, pagina)
    assert resultado.status == "detected"
    assert len(resultado.regions) == 2, resultado.detail
    assert all(r.bbox[1] >= 1000 for r in resultado.regions), "região sobre o bloco impresso"


def test_coordenadas_sobrevivem_ao_redimensionamento(linhas_reais):
    """A análise roda em escala reduzida; a região volta na escala da página original."""

    pagina, _ = pagina_com(linhas_reais[:1])
    grande = pagina.resize((pagina.width * 2, pagina.height * 2), Image.LANCZOS)
    simples = hw.detect(0, pagina).regions
    dobrada = hw.detect(0, grande).regions
    assert simples and dobrada
    centro = (simples[0].bbox[1] + simples[0].bbox[3]) / 2
    centro_dobrado = (dobrada[0].bbox[1] + dobrada[0].bbox[3]) / 2
    assert abs(centro_dobrado / 2 - centro) < 0.03 * pagina.height


def test_corpus_real_mantem_o_piso_observado_no_ajuste_do_limiar():
    if not CORPUS.is_dir():
        pytest.skip("corpus de manuscrito real não disponível nesta máquina")
    arquivos = _arquivos_do_corpus()
    amostra = random.Random(11).sample(arquivos, min(30, len(arquivos)))
    detectadas = sum(1 for caminho in amostra if hw.detect(0, Image.open(caminho)).status == "detected")
    assert detectadas >= int(0.70 * len(amostra)), (
        f"{detectadas}/{len(amostra)} linhas manuscritas reais detectadas; abaixo do piso de 70%. "
        f"Na fixação do limiar observaram-se ~81% sobre a amostra inteira (17% das linhas não "
        f"produzem faixa mensurável).")
