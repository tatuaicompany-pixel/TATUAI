"""GroqTextPostProcessor de ponta a ponta com a API simulada: decisão, envio, validação, fallback e auditoria."""

from __future__ import annotations

import pytest

from lens_next.postprocess.llm import GroqTextPostProcessor, Segment
from lens_next.postprocess.llm.groq_client import GroqAuthError, GroqTimeoutError, GroqUnavailableError

from .llm_fakes import FakeGroq, chat_response, config, error_response, fixer, processor, sent_segments

EXAMPLES = {
    "manuscrilo": "manuscrito",
    "educaçao": "educação",
    "inteligêncla": "inteligência",
    "reconhecimenlo": "reconhecimento",
    "acessibllidade": "acessibilidade",
}
TEXT = ("O manuscrilo foi digitalizado em 2024 para a educaçao de 35 alunos.\n"
        "O reconhecimenlo da inteligêncla artificial melhora a acessibllidade.\n\n"
        "A fórmula E=mc² e o valor R$1.250,00 continuam iguais. Falei com Marla ontem.\n\n"
        "Este parágrafo está correto e não precisa de revisão.")


def test_exemplos_do_enunciado_sao_corrigidos_e_o_original_preservado():
    fake = FakeGroq(fixer(EXAMPLES))
    result = processor(fake).process(TEXT, language="pt", mode="contextual")
    assert result.correction_status == "applied" and result.correction_applied
    assert result.raw_text == TEXT  # transcrição original intacta
    for wrong, right in EXAMPLES.items():
        assert wrong not in result.final_text and right in result.final_text
    assert result.corrected_text == result.final_text
    assert result.accepted == 5 and result.rejected == 0
    record = result.correction_details[0]
    assert record.engine == "groq" and record.model == "openai/gpt-oss-120b" and record.at and record.reason
    assert TEXT[record.start:record.end] == record.original


def test_seletivo_envia_somente_os_trechos_suspeitos():
    fake = FakeGroq(fixer(EXAMPLES))
    result = processor(fake).process(TEXT, language="pt")  # automático
    assert result.mode_applied == "selective"
    texts = [s["text"] for r in fake.chat_requests for s in sent_segments(r["payload"])]
    assert len(texts) == 1 and texts[0].startswith("O manuscrilo")  # só o 1º parágrafo tem palavras suspeitas
    hints = sent_segments(fake.chat_requests[0]["payload"])[0]["suspicious_words"]
    assert {"educaçao", "reconhecimenlo", "inteligêncla", "acessibllidade"} <= set(hints)
    # "manuscrilo" não tem regra local (sem dicionário), mas o trecho foi enviado e a correção validada
    assert "manuscrito" in result.final_text


def test_contextual_envia_todos_os_trechos_de_ocr():
    fake = FakeGroq()
    result = processor(fake).process(TEXT, language="pt", mode="contextual")
    texts = [s["text"] for r in fake.chat_requests for s in sent_segments(r["payload"])]
    assert len(texts) == 3 and result.correction_status == "no_changes"
    assert result.final_text == TEXT and result.corrected_text is None


def test_texto_adequado_nao_chama_a_api():
    fake = FakeGroq()
    calls: list[dict] = []
    result = processor(fake).process("Este texto está correto.\n\nNada a revisar aqui.", language="pt",
                                     on_before_send=calls.append)
    assert result.correction_status == "not_needed" and not fake.requests and not calls
    assert result.final_text == result.raw_text and result.correction_engine == "none"


def test_protecoes_sobrevivem_a_um_llm_que_tenta_alterar_tudo():
    malicious = {"2024": "2025", "35": "53", "E=mc²": "E=mc", "R$1.250,00": "R$1.520,00", "Marla": "Maria",
                 "digitalizado": "escaneado", "alunos": "estudantes", "melhora a acessibllidade": "melhora muito"}
    fake = FakeGroq(fixer(malicious))
    result = processor(fake).process(TEXT, language="pt", mode="contextual")
    for original in ("2024", "35", "E=mc²", "R$1.250,00", "Marla", "digitalizado", "alunos"):
        assert original in result.final_text
    assert result.accepted == 0 and result.correction_status == "all_rejected"
    assert result.final_text == TEXT


def test_confianca_declarada_pelo_llm_e_ignorada():
    extra = [{"original": "digitalizado", "corrected": "escaneado", "type": "other", "reason": "certeza absoluta",
              "confidence": 1.0}]
    fake = FakeGroq(fixer({}, extra=extra))
    result = processor(fake).process(TEXT, language="pt", mode="contextual")
    assert result.correction_details[0].status == "rejected" and "digitalizado" in result.final_text


def test_itens_fora_do_esquema_e_trechos_inexistentes_sao_rejeitados_individualmente():
    def respond(payload):
        wid = sent_segments(payload)[0]["segment_id"]
        return {"corrections": [
            {"segment_id": wid, "original": "educaçao"},                                       # faltam campos
            {"segment_id": "w999", "original": "educaçao", "corrected": "educação", "type": "accent", "reason": "x"},
            {"segment_id": wid, "original": "educaçao", "corrected": "educação", "type": "inventado", "reason": "x"},
            {"segment_id": wid, "original": "educaçao", "corrected": "educação", "type": "accent", "reason": "til"},
        ]}

    result = processor(FakeGroq(respond)).process(TEXT, language="pt")
    codes = [r.rejection_code for r in result.correction_details]
    assert codes == ["invalid_schema", "unknown_segment", "invalid_schema", None]
    assert "educação" in result.final_text


def test_json_invalido_cai_no_texto_original():
    fake = FakeGroq(responses=[chat_response("isto não é json")])
    result = processor(fake).process(TEXT, language="pt")
    assert result.correction_status == "unavailable" and result.final_text == TEXT
    assert result.requests[0].status == "invalid_response"


@pytest.mark.parametrize("failure, code", [
    (GroqUnavailableError("sem rede"), "unavailable"),
    (GroqTimeoutError("tempo"), "timeout"),
])
def test_fallback_quando_a_api_esta_indisponivel(failure, code):
    fake = FakeGroq(responses=[failure] * 10)
    result = processor(fake, max_retries=1).process(TEXT, language="pt")
    assert result.correction_status == "unavailable" and result.final_text == TEXT and not result.correction_applied
    assert result.requests[0].error_code == code and "mantido" in result.status_detail


def test_falha_de_autenticacao_e_fallback_sem_repetir():
    fake = FakeGroq(responses=[error_response(401, "Invalid API Key")] * 3)
    result = processor(fake).process(TEXT, language="pt")
    assert result.correction_status == "unavailable" and len(fake.chat_requests) == 1


def test_politica_de_fallback_error_propaga_a_falha():
    fake = FakeGroq(responses=[error_response(401, "Invalid API Key")])
    with pytest.raises(GroqAuthError):
        processor(fake, fallback_policy="error").process(TEXT, language="pt")


def test_desativado_e_sem_chave_nao_fazem_requisicoes():
    fake = FakeGroq()
    disabled = processor(fake, enabled=False).process(TEXT, language="pt")
    assert disabled.correction_status == "disabled" and disabled.final_text == TEXT
    no_key = GroqTextPostProcessor(config(api_key=None, key_source=None), transport=fake).process(TEXT, language="pt")
    assert no_key.correction_status == "not_configured" and no_key.final_text == TEXT
    assert not fake.requests


def test_limite_de_tokens_divide_em_lotes_e_limita_requisicoes():
    paragraph = "A educaçao de qualidade depende de muitos fatores sociais e econômicos importantes."
    text = "\n\n".join(f"{paragraph} Parte {i}." for i in range(12))
    fake = FakeGroq(fixer({"educaçao": "educação"}))
    result = processor(fake, max_input_tokens=600, max_requests=3, max_completion_tokens=512).process(text, language="pt")
    assert len(fake.chat_requests) == 3
    for request in fake.chat_requests:
        assert request["payload"]["max_completion_tokens"] == 512
    assert all(r.estimated_input_tokens <= 600 for r in result.requests)
    assert result.correction_status == "partial" and result.windows_skipped
    assert result.final_text.count("educação") == len(result.windows_sent)  # só trechos revisados mudam


def test_modelo_indisponivel_troca_pelo_proximo_preferido():
    fake = FakeGroq(responses=[error_response(404, "The model does not exist", code="model_not_found"),
                               chat_response({"corrections": []})], models=("openai/gpt-oss-20b",))
    result = processor(fake, model="openai/gpt-oss-120b").process(TEXT, language="pt")
    assert result.model == "openai/gpt-oss-20b" and result.correction_status == "no_changes"
    assert fake.chat_requests[-1]["payload"]["model"] == "openai/gpt-oss-20b"
    assert any("indisponível" in e for e in result.errors)


def test_formato_de_resposta_estrito_ou_json_object_conforme_o_modelo():
    strict = FakeGroq()
    processor(strict).process(TEXT, language="pt")
    rf = strict.chat_requests[0]["payload"]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    loose = FakeGroq()
    processor(loose, model="llama-3.3-70b-versatile").process(TEXT, language="pt")
    assert loose.chat_requests[0]["payload"]["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize("version", ["ocr-review-prompt/1", "ocr-review-prompt/2"])
def test_versao_do_prompt_enviada_e_registrada(version):
    from lens_next.postprocess.llm.prompts import PROMPTS

    fake = FakeGroq()
    result = processor(fake, prompt_version=version).process(TEXT, language="pt")
    assert fake.chat_requests[0]["payload"]["messages"][0]["content"] == PROMPTS[version]
    assert result.versions["prompt"] == version


def test_trecho_nativo_nunca_e_enviado_nem_alterado():
    native = "Texto nativo com educaçao."
    ocr = "Texto de OCR com educaçao."
    text = f"{native}\n\n{ocr}"
    segments = [Segment(id="n1", text=native, start=0, end=len(native), provenance="native"),
                Segment(id="o1", text=ocr, start=len(native) + 2, end=len(text), provenance="ocr")]
    fake = FakeGroq(fixer({"educaçao": "educação"}))
    result = processor(fake).process(text, segments=segments, language="pt", mode="contextual")
    texts = [s["text"] for r in fake.chat_requests for s in sent_segments(r["payload"])]
    assert texts == [ocr]
    assert result.final_text == f"{native}\n\nTexto de OCR com educação."


def test_registro_de_envio_antes_da_primeira_requisicao_e_uso_agregado():
    fake = FakeGroq(fixer(EXAMPLES))
    seen: list[dict] = []

    def before(info):
        seen.append({"info": info, "requests_so_far": len(fake.requests)})

    result = processor(fake, price_input_per_mtok=0.15, price_output_per_mtok=0.60).process(
        TEXT, language="pt", on_before_send=before)
    assert len(seen) == 1 and seen[0]["requests_so_far"] == 0 and seen[0]["info"]["provider"] == "groq"
    assert result.usage.requests == 1 and result.usage.total_tokens == 460
    assert result.usage.estimated_cost_usd == pytest.approx(400 / 1e6 * 0.15 + 60 / 1e6 * 0.60)
    audit = result.audit(include_texts=False)
    assert "raw_text" not in audit and audit["correction_details"]
