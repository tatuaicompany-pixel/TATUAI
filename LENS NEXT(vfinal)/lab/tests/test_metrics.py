"""Testes das métricas `lnx-bench-1` (§2.1 exige teste contra implementação ingênua e casos-limite).

Rodar: python -m pytest lab/tests -q
"""

from __future__ import annotations

import random
import sys
import unicodedata
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from metrics import (  # noqa: E402
    METRIC_VERSION,
    ItemResult,
    aggregate,
    align,
    charset_floor,
    normalize,
)


def levenshtein_ingenua(a, b) -> int:
    """Distância de edição recursiva com memo: referência independente do backtrace."""

    from functools import lru_cache

    @lru_cache(maxsize=None)
    def dist(i: int, j: int) -> int:
        if i == 0:
            return j
        if j == 0:
            return i
        custo = 0 if a[i - 1] == b[j - 1] else 1
        return min(dist(i - 1, j - 1) + custo, dist(i - 1, j) + 1, dist(i, j - 1) + 1)

    return dist(len(a), len(b))


# ------------------------------------------------------------------ alinhamento

def test_total_de_edicoes_bate_com_implementacao_ingenua_em_pares_aleatorios():
    rng = random.Random(20261101)
    alfabeto = "abcáçã 0OIl1,.-"
    for _ in range(400):
        a = "".join(rng.choice(alfabeto) for _ in range(rng.randint(0, 14)))
        b = "".join(rng.choice(alfabeto) for _ in range(rng.randint(0, 14)))
        assert align(a, b).total == levenshtein_ingenua(a, b), (a, b)


def test_casos_limite_do_alinhamento():
    assert align("", "").total == 0
    assert align("abc", "").total == 3 and align("abc", "").deletions == 3
    assert align("", "abc").total == 3 and align("", "abc").insertions == 3
    assert align("   ", "   ").total == 0
    assert align("abc", "abc").total == 0


def test_desempate_declarado_prefere_substituicao():
    contagem = align("ab", "cb")
    assert (contagem.substitutions, contagem.deletions, contagem.insertions) == (1, 0, 0)


def test_rtl_e_combinantes_sao_tratados_como_pontos_de_codigo():
    assert align("שלום", "שלום").total == 0
    assert align("مرحبا", "مرحبـا").total == 1
    composto = unicodedata.normalize("NFC", "á")
    decomposto = unicodedata.normalize("NFD", "á")
    assert len(composto) == 1 and len(decomposto) == 2
    # a normalização `fiel` é NFC: as duas formas passam a comparar iguais
    assert normalize(decomposto) == composto


# ------------------------------------------------------------------- CER e WER

def test_cer_e_wer_de_um_item_conhecido():
    item = ItemResult("i1", "o gato preto", "o qato preto")
    assert item.ref_chars == 12 and item.chars.total == 1
    assert item.cer == pytest.approx(1 / 12)
    assert item.ref_words == 3 and item.word_edits.total == 1
    assert item.wer == pytest.approx(1 / 3)
    assert item.exact_match is False


def test_cer_pode_passar_de_cem_por_cento():
    item = ItemResult("i1", "ab", "abcdefghij")
    assert item.cer is not None and item.cer > 1.0


def test_referencia_vazia_torna_cer_indefinido_e_conta_alucinacao():
    item = ItemResult("i1", "", "texto inventado")
    assert item.cer is None
    assert item.hyp_chars_on_empty_reference == len("texto inventado")
    assert item.exact_match is False
    vazio = ItemResult("i2", "", "")
    assert vazio.exact_match is True and vazio.hyp_chars_on_empty_reference == 0


def test_normalizacao_fiel_preserva_acento_pontuacao_e_caixa():
    item = ItemResult("i1", "Ação, não!", "Acao nao")
    assert item.chars.total > 0, "remover acento e pontuação não pode zerar o erro"
    assert normalize("Ação, não!") == "Ação, não!"
    with pytest.raises(ValueError):
        normalize("x", form="agressiva")


def test_pontuacao_fica_colada_ao_token():
    item = ItemResult("i1", "fim.", "fim")
    assert item.ref_words == 1 and item.word_edits.total == 1


# ------------------------------------------------------------------- agregados

def test_all_inputs_conta_falha_como_hipotese_vazia():
    itens = [ItemResult("a", "abcd", "abcd"),
             ItemResult("b", "abcd", "ignorado", status="failed")]
    total = aggregate(itens)
    assert total.items == 2 and total.items_by_status == {"ok": 1, "failed": 1}
    assert total.ref_chars == 8 and total.char_edits.total == 4   # 4 remoções do item que falhou
    assert total.cer_micro == pytest.approx(0.5)
    assert total.metric_version == METRIC_VERSION and total.normalization == "fiel"


def test_successful_e_secundario_e_nao_substitui_o_oficial():
    itens = [ItemResult("a", "abcd", "abcd"),
             ItemResult("b", "abcd", "", status="timeout")]
    oficial = aggregate(itens)
    secundario = aggregate([i for i in itens if i.status == "ok"], scope="successful")
    assert oficial.cer_micro == pytest.approx(0.5)
    assert secundario.cer_micro == pytest.approx(0.0)
    assert oficial.scope == "all_inputs" and secundario.scope == "successful"


def test_micro_e_macro_divergem_quando_os_itens_tem_tamanhos_diferentes():
    itens = [ItemResult("curto", "ab", "xy"), ItemResult("longo", "a" * 100, "a" * 100)]
    total = aggregate(itens)
    assert total.cer_micro == pytest.approx(2 / 102)
    assert total.cer_macro == pytest.approx(0.5)


def test_exact_match_e_proporcao_sobre_todos_os_itens():
    total = aggregate([ItemResult("a", "x", "x"), ItemResult("b", "y", "z")])
    assert total.exact_match_rate == pytest.approx(0.5)


def test_agregado_sem_referencia_declara_motivo():
    total = aggregate([ItemResult("a", "", "ruído")])
    assert total.cer_micro is None and total.undefined_cer_reason
    assert total.items_without_reference == 1 and total.hyp_chars_on_empty_reference == 5


# -------------------------------------------------------------- piso de charset

def test_piso_de_charset_conta_o_que_o_motor_nao_pode_acertar():
    piso, faltantes = charset_floor(["ação"], charset="acao")
    assert piso == pytest.approx(2 / 4)       # 'ç' e 'ã' fora do vocabulário
    assert faltantes == {"ç": 1, "ã": 1}


def test_piso_zero_quando_o_charset_cobre_tudo():
    piso, faltantes = charset_floor(["ação"], charset="ação")
    assert piso == 0.0 and faltantes == {}


def test_piso_indefinido_sem_referencia():
    piso, _ = charset_floor([], charset="abc")
    assert piso is None
