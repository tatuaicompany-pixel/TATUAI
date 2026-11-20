"""Pure caption logic: overlap reconciliation, hallucination filter, correction guards, key handling."""
from tatu_whisper import config
from tatu_whisper.pedagogy import clean_classification, judge_correction
from tatu_whisper.reconcile import is_hallucination, overlap_cut, word_changes


def test_overlap_cut_removes_repeated_words():
    prev = "As funções são relações entre dois conjuntos"
    assert overlap_cut(prev, "entre dois conjuntos, onde cada elemento") == "onde cada elemento"


def test_overlap_cut_skips_fragment_of_split_word():
    prev = "cada elemento do primeiro conjunto corresponde"
    assert overlap_cut(prev, "ponde a exatamente um elemento") == "ponde a exatamente um elemento"
    assert overlap_cut(prev, "junto corresponde a exatamente um") == "a exatamente um"


def test_overlap_cut_tolerates_accent_and_case_differences():
    prev = "a mitocôndria produz energia"
    assert overlap_cut(prev, "Mitocondria produz energia para a célula") == "para a célula"


def test_overlap_cut_keeps_text_without_overlap_and_ignores_short_words():
    assert overlap_cut("estudamos a reta", "de novo o gráfico") == "de novo o gráfico"
    assert overlap_cut("", "texto novo") == "texto novo"


def test_hallucinations_dropped_but_real_speech_kept():
    seg = {"text": " Obrigado.", "no_speech_prob": 0.5, "avg_logprob": -0.9, "compression_ratio": 1.0}
    assert is_hallucination(seg, voiced_ms=600)
    real = {"text": " Obrigado pela atenção, turma.", "no_speech_prob": 0.01, "avg_logprob": -0.2}
    assert not is_hallucination(real, voiced_ms=3000)
    said = {"text": "Obrigado.", "no_speech_prob": 0.02, "avg_logprob": -0.1}
    assert not is_hallucination(said, voiced_ms=2500)  # actually said, clearly voiced
    assert is_hallucination({"text": " o", "no_speech_prob": 0.05, "avg_logprob": -0.4}, 380)  # real Groq tail
    assert not is_hallucination({"text": " é", "no_speech_prob": 0.05, "avg_logprob": -0.4}, 1500)  # real answer
    assert is_hallucination({"text": "a a a a a a a", "compression_ratio": 3.1}, 4000)
    assert is_hallucination({"text": "...", "no_speech_prob": 0.9, "avg_logprob": -1.5}, 4000)


def test_correction_guards_accept_fixes_and_reject_invention_or_summary():
    original = "a mitocondria e a usina de energia da celula"
    state, text, changes = judge_correction(original, "A mitocôndria é a usina de energia da célula.", 0.92, 2)
    assert state == "corrected" and text.startswith("A mitocôndria") and changes

    invented = original + " e ela também participa da apoptose e da sinalização de cálcio em neurônios"
    assert judge_correction(original, invented, 0.95, 2)[:2] == ("uncertain", original)

    assert judge_correction(original, "Mitocôndria: energia.", 0.95, 2)[:2] == ("uncertain", original)
    assert judge_correction(original, "A mitocôndria é a usina de energia da célula.", 0.4, 2)[:2] == \
        ("uncertain", original)
    assert judge_correction(original, original, 0.99, 1)[0] == "unchanged"


def test_level_one_is_stricter_than_level_three():
    original = "a gente vai ver as equação do segundo grau hoje né"
    reworded = "Hoje vamos ver as equações do segundo grau."
    assert judge_correction(original, reworded, 0.9, 1)[0] == "uncertain"
    assert judge_correction(original, reworded, 0.9, 3)[0] == "corrected"


def test_word_changes_lists_modified_parts():
    assert word_changes("a celula tem dna", "a célula tem DNA") == [{"from": "celula", "to": "célula"},
                                                                  {"from": "dna", "to": "DNA"}]


def test_clean_classification_bounds_and_unknown_subject():
    out = clean_classification({"subject": "Astrologia", "keywords": [str(i) for i in range(30)],
                                "confidence": 7, "classification_status": "classified"})
    assert out["subject"] == "Outras / Não identificado"
    assert out["classification_status"] == "insufficient_evidence"
    assert len(out["keywords"]) == 10 and out["confidence"] == 1.0


def test_env_store_preserves_other_lines_and_masks(env):
    env.write_text("# comentário\nOUTRA=1\nGROQ_API_KEY=gsk_old\n", encoding="utf-8")
    config.write_env({"GROQ_API_KEY": "gsk_novaChave1234567890abcdefXYZ9", "TATU_WHISPER_CORRECTION_LEVEL": "3"})
    text = env.read_text(encoding="utf-8")
    assert "# comentário" in text and "OUTRA=1" in text and "gsk_old" not in text
    assert config.api_key() == ("gsk_novaChave1234567890abcdefXYZ9", "tatu_whisper")
    assert config.setting("TATU_WHISPER_CORRECTION_LEVEL") == "3"
    masked = config.mask("gsk_novaChave1234567890abcdefXYZ9")
    assert masked.startswith("gsk_") and masked.endswith("XYZ9") and "nova" not in masked
    assert "novaChave" not in config.redact("erro com gsk_novaChave1234567890abcdefXYZ9 no texto")


def test_env_variable_fallback(env, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_fromEnvironment1234567890abc")
    assert config.api_key() == ("gsk_fromEnvironment1234567890abc", "ambiente")
