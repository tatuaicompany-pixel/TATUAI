# Testes — suítes, comandos e resultados

- **Escopo:** como testar o LENS NEXT e o que foi executado na integração PP-OCRv5 (2026-11-04).
- **Atualizado em:** 2026-11-04
- **Relacionados:** [setup](setup.md) · [cobertura medida](../ai/language-coverage.md) · [LAB PP-OCRv5](../../lab/ppocrv5/README.md)

## 1. Suítes automatizadas (pytest)

```powershell
cd "<raiz do projeto>"
$py = "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe"
& $py -X utf8 -m pytest -q -p no:cacheprovider --basetemp "$env:TEMP\lens_pytest"
& $py -X utf8 -m pytest -q -m "not engine"     # sem os pesos (rápido)
```

| Arquivo | Cobre |
|---|---|
| `tests/test_ppocrv5_units.py` | Roteador (escore, decisão, ambiguidade, páginas mistas); bidi RTL; decodificação CTC; manifesto; armazenamento com SHA256 e escrita atômica; layout RTL; preparo de página; **orientação de linha como sinal** (linha em pé marcada como 180°, linha realmente invertida) — sem pesos, com dublês |
| `tests/test_ppocrv5_engine.py` (`engine`) | Motor real: inicialização e carga dos modelos, latino multilinha com diacríticos, escritas não latinas, coreano, página mista, escolha manual, imagem sem texto, linha invertida, API ponta a ponta com página girada |
| `tests/test_api.py`, `tests/test_api_scripts.py` | Contratos HTTP: fluxo completo, exportações, erros, idempotência, catálogo de escritas, escolha manual inválida, reprocessar |
| `tests/test_llm_groq_client.py` | Revisão por LLM: configuração `GROQ_*` (https, valores inválidos, chave fora de `repr`), requisição, autenticação, 429 com `Retry-After`, 5xx, timeout, prazo total, modelo descontinuado, `/models` — **API Groq simulada, sem rede** |
| `tests/test_llm_text_analyzer.py` | Regras de suspeita, conteúdo protegido, trechos, baixa confiança, proveniência, cofre DPAPI |
| `tests/test_llm_correction_validator.py` | Aceita confusões de OCR; rejeita sinônimos, números, fórmulas, URLs, nomes sem evidência, palavras inventadas/removidas, reescrita, troca de palavras comuns |
| `tests/test_llm_text_corrector.py` | Ponta a ponta: seletivo × contextual, nada a revisar, LLM malicioso, confiança do LLM ignorada, JSON inválido, fallback, limite de tokens e de requisições, troca de modelo |
| `tests/test_llm_api.py` | Integração no LENS NEXT: desligado por padrão, consentimento, registro de transmissão, OCR intacto, exportação `variant=llm`, cache não herda revisão |
| `tests/test_llm_standalone.py` | Executável independente: autoteste (inclui a interface), ausência de chaves no código e autoteste do `.exe` compilado |
| `tests/test_cli_python_guard.py` | `serve` e `check` recusam qualquer runtime que não seja o Python 3.12.10 do venv oficial |
| `tests/test_acquisition.py`, `test_analysis.py`, `test_pipeline_integration.py`, `test_orchestrator_engines.py`, `test_router_config.py`, `test_handwriting_detector.py`, `test_engine_real.py` | Núcleo anterior (aquisição, qualidade, pipeline, roteamento de capacidades, manuscrito, PP-OCRv6) |

## 2. Avaliação multiescrita (LAB)

Ver [lab/ppocrv5/README.md](../../lab/ppocrv5/README.md) e os resultados em
[language-coverage.md](../ai/language-coverage.md).

## 3. E2E da interface (navegador real + backend real)

`tests/e2e/browser_harness.js` é colado no console da interface servida pelo backend. Ele alimenta os caminhos
**reais** da interface: `change` do `<input type=file>`, evento `paste` e `getUserMedia`, com imagens geradas em
canvas. Intercepta só os efeitos colaterais na máquina (área de transferência e downloads) e registra o que seria
copiado ou baixado. A câmera física **não** é usada: o fluxo de captura é exercitado com um stream de canvas.

_Resultados da execução de 2026-11-04 em §4._

## 4. Resultados de 2026-11-04

_Pendente._
