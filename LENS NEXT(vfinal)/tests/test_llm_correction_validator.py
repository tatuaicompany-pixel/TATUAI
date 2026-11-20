"""Validador independente: aceita só correções pontuais com evidência; rejeita alucinação e reescrita."""

from __future__ import annotations

import pytest

from lens_next.postprocess.llm import Segment, analyze_text
from lens_next.postprocess.llm.correction_strategy import Window
from lens_next.postprocess.llm.correction_validator import (
    CorrectionValidator,
    edit_class,
    global_integrity,
    visual_skeleton,
)
from lens_next.postprocess.llm.schemas import LlmProposal

from .llm_fakes import config


def make(text: str, *, segments: list[Segment] | None = None, language: str = "pt", **overrides):
    analysis = analyze_text(text, segments=segments, language=language)
    segment = next(s for s in analysis.segments if s.provenance == "ocr") if segments else analysis.segments[0]
    window = Window(id="w1", segment_id=segment.id, start=segment.start, end=segment.end, text=segment.text)
    return CorrectionValidator(analysis, config(**overrides)), window


def judge(text: str, original: str, corrected: str, **kwargs):
    validator, window = make(text, **kwargs)
    proposal = LlmProposal(segment_id="w1", original=original, corrected=corrected, type="other", reason="teste")
    return validator.validate(proposal, window)


# ---------------------------------------------------------------- aceitas
@pytest.mark.parametrize("text, original, corrected, klass", [
    ("O manuscrilo foi lido.", "manuscrilo", "manuscrito", "visual_confusion"),
    ("A educaçao pública.", "educaçao", "educação", "diacritic_only"),
    ("O reconhecimenlo funciona.", "reconhecimenlo", "reconhecimento", "visual_confusion"),
    ("A inteligêncla artificial.", "inteligêncla", "inteligência", "visual_confusion"),
    ("Mais acessibllidade já.", "acessibllidade", "acessibilidade", "visual_confusion"),
    ("O s1stema caiu.", "s1stema", "sistema", "visual_confusion"),
    ("Ele foi rnuito bem.", "rnuito", "muito", "visual_confusion"),
    ("Isso dc fato ocorreu.", "dc", "de", "visual_confusion"),
    ("Um texto sobre recon hecimento óptico.", "recon hecimento", "reconhecimento", "whitespace_only"),
    ("Estudo da Universidade Federa1 publicado.", "Federa1", "Federal", "visual_confusion"),
])
def test_correcoes_plausiveis_de_ocr_sao_aceitas(text, original, corrected, klass):
    verdict = judge(text, original, corrected)
    assert verdict.accepted, verdict.reason
    assert verdict.edit_class == klass and verdict.evidence


# ---------------------------------------------------------------- rejeitadas
@pytest.mark.parametrize("text, original, corrected, code", [
    ("O carro rápido passou.", "rápido", "veloz", "edit_too_large"),                 # sinônimo
    ("O gato preto dormiu.", "gato", "pato", "implausible_without_evidence"),        # outra palavra válida
    ("Em 2024 houve eleição.", "2024", "2025", "protected_number"),
    ("Pague R$1.250,00 hoje.", "R$1.250,00", "R$1.250,50", "protected_number"),
    ("A massa é 10kg exatos.", "10kg", "10g", "protected_measure"),
    ("A fórmula E=mc² vale.", "E=mc²", "E=mc", "protected_formula"),
    ("Acesse www.tatuai.com.br agora.", "www.tatuai.com.br", "www.tatui.com.br", "protected_url"),
    ("Norma ISO-9001 aplicada.", "ISO-9001", "ISO-9002", "protected_code"),
    ("Falei com Marla ontem.", "Marla", "Maria", "protected_name_without_evidence"),
    ("O relatório foi aprovado.", "relatorio final", "relatório final", "original_not_found"),  # alucinação
    ("Ele mora na casa azul.", "casa", "casa nova", "edit_too_large"),               # inventa palavra
    ("Ele foi muito bem.", "muito bem", "bem", "edit_too_large"),                     # remove palavra
    ("Ele foi muito bem.", "muito", "", "removes_content"),
    ("Ele foi muito bem embora cansado.", "foi muito bem embora", "foi bem", "span_too_long"),
    ("O s1stema caiu.", "s1stema", "s1stema 2", "adds_digits"),
    ("O manuscrilo foi lido.", "manuscrilo", "Manuscrito", "case_change"),
    ("Um texto sobre agente comunitário.", "agente", "a gente", "segmentation_without_evidence"),
    ("Ela disse a gente vai.", "a gente", "agente", "segmentation_without_evidence"),
    ("Linha um.", "Linha um.", "Linha\num.", "structure_change"),
    ("O gato dormiu.", "gato", "gato", "no_change"),
    ("Conforme a nota explicativa1 do anexo.", "explicativa1", "explicativa", "changes_number"),  # nota de rodapé
    ("A lei foi aprovada.", "lei", "lci", "common_word_without_evidence"),
    ("O resultado final saiu.", "final", "finai", "common_word_without_evidence"),
])
def test_correcoes_indevidas_sao_rejeitadas(text, original, corrected, code):
    verdict = judge(text, original, corrected)
    assert not verdict.accepted and verdict.code == code, (verdict.code, verdict.reason)


def test_nome_proprio_com_evidencia_local_pode_ser_corrigido():
    verdict = judge("Moro no Bras1l desde cedo.", "Bras1l", "Brasil")
    assert verdict.accepted and "regra:digit_in_word" in verdict.evidence


def test_edicao_minima_com_baixa_confianca_do_ocr_e_aceita():
    text = "O gato dormiu cedo."
    segment = Segment(id="s1", text=text, start=0, end=len(text), confidence=0.55, low_confidence_spans=[(0, len(text))])
    validator, window = make(text, segments=[segment])
    verdict = validator.validate(LlmProposal(segment_id="w1", original="gato", corrected="gata", type="other",
                                             reason="x"), window)
    # "gato"→"gata" não é confusão visual; só passa porque o OCR marcou a linha como incerta
    assert verdict.accepted and "confianca_ocr_baixa" in verdict.evidence


def test_modo_estrito_exige_evidencia_local():
    verdict = judge("O manuscrilo foi lido.", "manuscrilo", "manuscrito", require_local_evidence=True)
    assert not verdict.accepted and verdict.code == "missing_local_evidence"


def test_trecho_de_proveniencia_nativa_nao_e_alterado():
    text = "manuscrilo nativo"
    segments = [Segment(id="n1", text=text, start=0, end=len(text), provenance="native")]
    analysis = analyze_text(text, segments=segments, language="pt")
    window = Window(id="w1", segment_id="n1", start=0, end=len(text), text=text)
    verdict = CorrectionValidator(analysis, config()).validate(
        LlmProposal(segment_id="w1", original="manuscrilo", corrected="manuscrito", type="other", reason="x"), window)
    assert not verdict.accepted and verdict.code == "ineligible_provenance"


def test_correcoes_sobrepostas_sao_rejeitadas_e_repeticoes_corrigidas_juntas():
    validator, window = make("A educaçao e a educaçao.")
    first = validator.validate(LlmProposal(segment_id="w1", original="educaçao", corrected="educação",
                                           type="accent", reason="x"), window)
    assert first.accepted and len(first.spans) == 2  # mesma palavra errada, mesmas duas ocorrências
    again = validator.validate(LlmProposal(segment_id="w1", original="a educaçao", corrected="a educação",
                                           type="accent", reason="x"), window)
    assert not again.accepted and again.code == "overlapping_edit"


def test_original_precisa_estar_em_limite_de_palavra():
    verdict = judge("O transporte chegou.", "porte", "parte")
    assert not verdict.accepted and verdict.code == "original_not_found"


def test_classes_de_edicao_e_esqueleto_visual():
    assert visual_skeleton("rnodelo") == visual_skeleton("modelo")
    assert edit_class("a gente", "agente") == "whitespace_only"
    assert edit_class("Casa", "casa") == "case_only"
    assert edit_class("rápido", "veloz") == "implausible"
    assert edit_class("elo", "do") != "visual_confusion"  # e→c não pode criar "cl"→"d" artificial


def test_verificacao_global_de_integridade():
    analysis = analyze_text("Em 2024 a educaçao.\nLinha 2.", language="pt")
    assert global_integrity(analysis.text, "Em 2024 a educação.\nLinha 2.", 1, analysis) is None
    assert global_integrity(analysis.text, "Em 2024 a educação. Linha 2.", 1, analysis)  # quebra de linha perdida
    assert global_integrity(analysis.text, "Em 2025 a educação.\nLinha 2.", 1, analysis)  # número alterado
