"""Análise local da transcrição: suspeitas, conteúdo protegido, trechos e proveniência (sem rede)."""

from __future__ import annotations

import pytest

from lens_next.postprocess.llm import Segment, analyze_text, segment_text
from lens_next.postprocess.llm.secret_store import (
    SecretStoreError,
    dpapi_available,
    load_api_key,
    save_api_key,
    validate_api_key,
)
from lens_next.postprocess.llm import GroqConfig

from .llm_fakes import TEST_KEY


def rules_of(text: str, word: str, language: str = "pt") -> list[str]:
    analysis = analyze_text(text, language=language)
    for token in analysis.tokens:
        if token.core == word:
            return token.rules
    raise AssertionError(f"token {word!r} não encontrado")


@pytest.mark.parametrize("word, rule", [
    ("educaçao", "missing_tilde"),
    ("informacoes", "missing_tilde"),
    ("reconhecimenlo", "confusable_suffix"),
    ("inteligêncla", "confusable_suffix"),
    ("rnuito", "confusable_suffix"),
    ("acessibllidade", "rare_double_letter"),
    ("s1stema", "digit_in_word"),
    ("digita1", "digit_at_word_end"),
    ("c0nteúdo", "digit_in_word"),
    ("pa|avra", "stray_symbol"),
    ("reCurso", "case_noise"),
    ("póssível", "multiple_accents"),
    ("açeito", "invalid_cedilla"),
    ("bcdfgh", "no_vowel"),
    ("pаlavra", "mixed_script"),  # "а" cirílico
])
def test_regras_detectam_erros_tipicos_de_ocr(word, rule):
    assert rule in rules_of(f"Uma frase com {word} no meio.", word)


def test_texto_correto_nao_gera_suspeitas():
    text = ("A educação é um direito de todos. O reconhecimento de caracteres melhora a acessibilidade "
            "de documentos para pessoas com deficiência visual.\n\nA inteligência artificial ajuda, mas o caos "
            "das informações exige revisão. Ele foi aos poucos ao mercado.")
    analysis = analyze_text(text, language="pt")
    assert analysis.report.suspicious_count == 0, [t.core for t in analysis.tokens if t.rules]


@pytest.mark.parametrize("word, kind", [
    ("2024", "number"), ("12/05/2026", "number"), ("R$1.250,00", "number"), ("1.250,00", "number"),
    ("10kg", "measure"), ("37°C", "measure"), ("2ª", "measure"), ("45%", "measure"),
    ("https://lens.example/doc", "url"), ("www.tatuai.com.br", "url"), ("contato@tatuai.com.br", "email"),
    ("E=mc²", "formula"), ("f(x)", "formula"), ("a+b", "formula"),
    ("ISO-9001", "code"), ("COVID-19", "code"), ("relatorio.pdf", "code"), ("v2.3", "code"), ("var_nome", "code"),
    ("OCR", "acronym"), ("UFRJ", "acronym"),
])
def test_conteudo_protegido_e_classificado(word, kind):
    analysis = analyze_text(f"Veja {word} aqui.", language="pt")
    token = next(t for t in analysis.tokens if word in t.text)
    assert token.protected == kind and not token.local_rules


def test_nome_proprio_no_meio_da_frase_e_protegido_mas_inicio_de_frase_nao():
    analysis = analyze_text("Ontem Maria viajou. Depois voltou.", language="pt")
    kinds = {t.core: t.protected for t in analysis.tokens}
    assert kinds["Maria"] == "proper_name" and kinds["Ontem"] is None and kinds["Depois"] is None


def test_segmentacao_por_paragrafos_preserva_posicoes():
    text = "  Primeiro parágrafo\ncom duas linhas.\n\n\nSegundo.\n \nTerceiro  "
    segments = segment_text(text)
    assert [s.text for s in segments] == ["Primeiro parágrafo\ncom duas linhas.", "Segundo.", "Terceiro"]
    assert all(text[s.start:s.end] == s.text for s in segments)


def test_trechos_informados_sao_validados():
    text = "abc def"
    with pytest.raises(ValueError):
        analyze_text(text, segments=[Segment(id="s1", text="abc", start=1, end=4)])
    with pytest.raises(ValueError):
        analyze_text(text, segments=[Segment(id="s1", text="abc", start=0, end=3),
                                     Segment(id="s2", text="c d", start=2, end=5)])


def test_baixa_confianca_do_ocr_marca_as_palavras_do_trecho():
    text = "Linha boa.\nLinha duvidosa aqui."
    segment = Segment(id="s1", text=text, start=0, end=len(text), confidence=0.7, low_confidence_spans=[(11, 31)])
    analysis = analyze_text(text, segments=[segment], language="pt")
    low = {t.core for t in analysis.tokens if t.low_confidence}
    assert low == {"Linha", "duvidosa", "aqui"} and analysis.report.low_confidence_segments == 1


def test_trecho_nativo_ou_derivado_nao_e_elegivel():
    text = "educaçao nativa\n\neducaçao ocr"
    segments = [Segment(id="n1", text="educaçao nativa", start=0, end=15, provenance="native"),
                Segment(id="o1", text="educaçao ocr", start=17, end=29, provenance="ocr")]
    analysis = analyze_text(text, segments=segments, language="pt")
    assert analysis.report.eligible_segments == 1 and analysis.report.ineligible_segments == 1
    assert [s.segment_id for s in analysis.report.suspicious] == ["o1"]


def test_regras_do_portugues_nao_se_aplicam_ao_espanhol():
    assert "rare_double_letter" not in rules_of("Vamos a llamar mañana.", "llamar", language="es")


# ---------------------------------------------------------------- cofre local da chave (DPAPI)
@pytest.mark.skipif(not dpapi_available(), reason="DPAPI só existe no Windows")
def test_cofre_dpapi_cifra_e_recupera_a_chave(tmp_path):
    path = tmp_path / "secrets" / "groq.dpapi"
    save_api_key(TEST_KEY, path)
    assert TEST_KEY not in path.read_text(encoding="ascii")  # nunca em texto puro
    assert load_api_key(path) == TEST_KEY
    cfg = GroqConfig.from_env({}, secret_path=path)
    assert cfg.key_configured and cfg.key_source == "local_file"
    # a variável de ambiente tem precedência
    assert GroqConfig.from_env({"GROQ_API_KEY": "outra-chave-de-teste-123456789"}, secret_path=path).key_source == "env"


def test_cofre_corrompido_ou_ausente_devolve_none(tmp_path):
    assert load_api_key(tmp_path / "nao-existe.dpapi") is None
    broken = tmp_path / "quebrado.dpapi"
    broken.write_text("lens-next-dpapi/1\nnão-é-base64!!\n", encoding="utf-8")
    assert load_api_key(broken) is None


@pytest.mark.parametrize("value", ["", "curta", "com espaço no meio da chave 123456", "x" * 400])
def test_chave_invalida_e_recusada(value):
    with pytest.raises(SecretStoreError):
        validate_api_key(value)
