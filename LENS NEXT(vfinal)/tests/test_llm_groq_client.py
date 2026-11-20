"""Cliente e configuração da API Groq — sempre com transporte simulado (sem rede, sem créditos)."""

from __future__ import annotations

import socket

import pytest

from lens_next.postprocess.llm import ConfigError, GroqConfig
from lens_next.postprocess.llm.groq_client import (
    GroqAuthError,
    GroqClient,
    GroqModelNotFoundError,
    GroqRateLimitError,
    GroqTimeoutError,
    GroqUnavailableError,
    urllib_transport,
)
from .llm_fakes import TEST_KEY, FakeGroq, chat_response, config, error_response

MESSAGES = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]


# ---------------------------------------------------------------- configuração
def test_config_sem_chave_fica_indisponivel_com_motivo_claro():
    cfg = GroqConfig.from_env({}, use_local_secret=False)
    assert cfg.enabled and not cfg.key_configured and not cfg.available
    assert "GROQ_API_KEY" in cfg.unavailable_reason()
    assert cfg.base_url == "https://api.groq.com/openai/v1"


def test_config_le_variaveis_de_ambiente():
    env = {"GROQ_API_KEY": TEST_KEY, "GROQ_MODEL": "llama-3.3-70b-versatile", "GROQ_TIMEOUT": "12",
           "GROQ_MAX_RETRIES": "4", "GROQ_ENABLED": "true", "GROQ_MAX_INPUT_TOKENS": "900"}
    cfg = GroqConfig.from_env(env, use_local_secret=False)
    assert cfg.available and cfg.key_source == "env"
    assert cfg.model == "llama-3.3-70b-versatile" and cfg.model_from_env
    assert cfg.timeout_s == 12 and cfg.max_retries == 4 and cfg.max_input_tokens == 900
    assert not cfg.uses_strict_schema()  # llama: json_object (sem esquema estrito)


def test_groq_enabled_false_desliga_tudo():
    cfg = GroqConfig.from_env({"GROQ_API_KEY": TEST_KEY, "GROQ_ENABLED": "false"}, use_local_secret=False)
    assert not cfg.available and "GROQ_ENABLED" in cfg.unavailable_reason()


@pytest.mark.parametrize("env, name", [
    ({"GROQ_BASE_URL": "http://api.groq.com/openai/v1"}, "GROQ_BASE_URL"),
    ({"GROQ_TIMEOUT": "abc"}, "GROQ_TIMEOUT"),
    ({"GROQ_TIMEOUT": "0"}, "GROQ_TIMEOUT"),
    ({"GROQ_ENABLED": "talvez"}, "GROQ_ENABLED"),
    ({"GROQ_RESPONSE_FORMAT": "xml"}, "GROQ_RESPONSE_FORMAT"),
])
def test_config_invalida_cita_a_variavel(env, name):
    with pytest.raises(ConfigError, match=name):
        GroqConfig.from_env(env, use_local_secret=False)


def test_versao_do_prompt_configuravel_e_validada():
    from lens_next.postprocess.llm.prompts import DEFAULT_PROMPT_VERSION, PROMPTS

    assert GroqConfig.from_env({}, use_local_secret=False).effective_prompt_version == DEFAULT_PROMPT_VERSION
    cfg = GroqConfig.from_env({"GROQ_PROMPT_VERSION": "ocr-review-prompt/1"}, use_local_secret=False)
    assert cfg.effective_prompt_version == "ocr-review-prompt/1" and cfg.describe()["prompt_version"] in PROMPTS
    with pytest.raises(ConfigError, match="GROQ_PROMPT_VERSION"):
        GroqConfig.from_env({"GROQ_PROMPT_VERSION": "inventado/9"}, use_local_secret=False)


def test_chave_nunca_aparece_em_repr_ou_describe():
    cfg = config()
    client = GroqClient(cfg, transport=FakeGroq())
    assert TEST_KEY not in repr(cfg) and TEST_KEY not in repr(client)
    assert TEST_KEY not in str(cfg.describe()) and cfg.describe()["key_configured"] is True


# ---------------------------------------------------------------- requisição
def test_chat_envia_requisicao_correta_e_le_uso():
    fake = FakeGroq(responses=[chat_response({"corrections": []}, usage={"prompt_tokens": 10, "completion_tokens": 3,
                                                                         "total_tokens": 13})])
    client = GroqClient(config(timeout_s=7), transport=fake)
    result = client.chat(MESSAGES, response_format={"type": "json_object"}, max_completion_tokens=321)
    request = fake.requests[0]
    assert request["method"] == "POST" and request["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert request["headers"]["Authorization"] == f"Bearer {TEST_KEY}"
    assert request["timeout"] == 7
    payload = request["payload"]
    assert payload["model"] == "openai/gpt-oss-120b" and payload["temperature"] == 0
    assert payload["max_completion_tokens"] == 321 and payload["stream"] is False
    assert payload["reasoning_effort"] == "low"  # só para gpt-oss
    assert result.usage["total_tokens"] == 13 and result.attempts == 1 and result.request_id == "req_test"


def test_reasoning_effort_so_para_gpt_oss():
    fake = FakeGroq()
    GroqClient(config(model="llama-3.1-8b-instant"), transport=fake).chat(MESSAGES)
    assert "reasoning_effort" not in fake.requests[0]["payload"]


def test_falha_de_autenticacao_nao_repete_e_nao_vaza_a_chave():
    fake = FakeGroq(responses=[error_response(401, f"Invalid API Key {TEST_KEY}", code="invalid_api_key")] * 3)
    client = GroqClient(config(max_retries=2), transport=fake)
    with pytest.raises(GroqAuthError) as info:
        client.chat(MESSAGES)
    assert len(fake.requests) == 1
    assert TEST_KEY not in str(info.value) and TEST_KEY not in info.value.message


def test_limite_de_requisicoes_respeita_retry_after_e_repete():
    sleeps: list[float] = []
    fake = FakeGroq(responses=[error_response(429, "rate limit", headers={"retry-after": "2"}),
                               chat_response({"corrections": []})])
    result = GroqClient(config(max_retries=2), transport=fake, sleep=sleeps.append).chat(MESSAGES)
    assert result.attempts == 2 and sleeps == [2.0]


def test_limite_persistente_vira_erro_de_limite():
    fake = FakeGroq(responses=[error_response(429, "rate limit")] * 5)
    with pytest.raises(GroqRateLimitError):
        GroqClient(config(max_retries=1), transport=fake, sleep=lambda s: None).chat(MESSAGES)
    assert len(fake.requests) == 2


def test_indisponibilidade_5xx_esgota_tentativas():
    fake = FakeGroq(responses=[error_response(503, "over capacity")] * 5)
    sleeps: list[float] = []
    with pytest.raises(GroqUnavailableError):
        GroqClient(config(max_retries=2), transport=fake, sleep=sleeps.append).chat(MESSAGES)
    assert len(fake.requests) == 3 and sleeps == [0.5, 1.0]


def test_timeout_e_repetido_e_depois_relatado():
    fake = FakeGroq(responses=[GroqTimeoutError("t"), GroqTimeoutError("t"), GroqTimeoutError("t")])
    with pytest.raises(GroqTimeoutError):
        GroqClient(config(max_retries=2), transport=fake, sleep=lambda s: None).chat(MESSAGES)
    assert len(fake.requests) == 3


def test_prazo_total_interrompe_novas_tentativas():
    now = [0.0]
    fake = FakeGroq(responses=[error_response(503, "x")] * 5)
    client = GroqClient(config(max_retries=5), transport=fake, sleep=lambda s: now.__setitem__(0, now[0] + s),
                        clock=lambda: now[0])
    with pytest.raises(GroqUnavailableError):
        client.chat(MESSAGES, deadline=1.2)
    assert len(fake.requests) < 6


def test_modelo_descontinuado_e_identificado():
    fake = FakeGroq(responses=[error_response(404, "The model `x` does not exist", code="model_not_found")])
    with pytest.raises(GroqModelNotFoundError):
        GroqClient(config(), transport=fake).chat(MESSAGES)


def test_lista_modelos_disponiveis():
    fake = FakeGroq(models=("openai/gpt-oss-20b", "llama-3.1-8b-instant"))
    models = GroqClient(config(), transport=fake).list_models()
    assert models == ["llama-3.1-8b-instant", "openai/gpt-oss-20b"]
    assert fake.requests[0]["method"] == "GET" and fake.requests[0]["url"].endswith("/models")


def test_resposta_sem_conteudo_e_invalida():
    from lens_next.postprocess.llm.groq_client import GroqResponseError

    fake = FakeGroq(responses=[chat_response("   ")])
    with pytest.raises(GroqResponseError):
        GroqClient(config(), transport=fake).chat(MESSAGES)


def test_transporte_real_sem_servidor_vira_indisponivel():
    # porta local fechada: falha imediata de conexão, sem internet e sem a API real
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with pytest.raises(GroqUnavailableError):
        urllib_transport("GET", f"http://127.0.0.1:{port}/models", {}, None, 2.0)
