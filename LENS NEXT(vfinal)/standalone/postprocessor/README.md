# TATUAI LENS — Intelligent Text Post-Processor

Aplicativo Windows independente para revisar texto **já reconhecido por OCR** com a API Groq, sem abrir o
LENS NEXT inteiro. Usa o mesmo módulo do LENS NEXT (`src/lens_next/postprocess/llm/`): **não há segundo motor de
OCR** e nenhuma imagem é enviada. Documentação completa da camada: [docs/ai/llm-postprocessing.md](../../docs/ai/llm-postprocessing.md).

## Usar

1. Configure a chave (uma das duas formas):
   - variável de ambiente do Windows `GROQ_API_KEY` (tem precedência), ou
   - botão **Configurar chave…** no aplicativo: a chave é cifrada com a DPAPI do Windows em
     `%USERPROFILE%\.tatuai\lens-next\secrets\groq_api_key.dpapi` (só a sua conta consegue ler).
2. Abra `dist\TATUAI_LENS_PostProcessor.exe`.
3. Cole o texto do OCR (ou **Abrir TXT…**), escolha idioma e modo e clique **Analisar (F5)** — análise local, sem rede.
4. **Corrigir com Groq (Ctrl+Enter)**: só os trechos necessários são enviados; cada correção é validada localmente.
5. **Copiar**, **Exportar TXT** ou **Exportar auditoria JSON** (todas as propostas, aceitas e rejeitadas, com motivo).

A tela da esquerda mostra o original (palavras suspeitas em amarelo, leituras corrigidas riscadas); a da direita, o
texto final com as correções aceitas em verde. Desmarque **Correção inteligente ativada** para não enviar nada.

| Atalho | Ação |
|---|---|
| F5 | Analisar (local) |
| Ctrl+Enter | Corrigir com Groq |
| Ctrl+O / Ctrl+S | Abrir TXT / Exportar TXT |
| Ctrl+Shift+C | Copiar texto corrigido |

## Compilar

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File standalone\postprocessor\build.ps1
```

O script exige o Python oficial (3.12.10 do venv `%USERPROFILE%\.tatuai\lens-next\venv`), instala as dependências de
compilação fixadas em `requirements-build.txt`, roda os testes da camada (API simulada), compila com PyInstaller
(`--clean`, `PYTHONHASHSEED=0`), **verifica que nenhuma chave foi embutida**, executa o autoteste do `.exe` e grava
SHA-256 e resultado em `dist\postprocessor-build.json`. Saída: `dist\TATUAI_LENS_PostProcessor.exe` (arquivo único,
sem console; não exige Python instalado).

Autoteste do executável (sem rede, não usa a chave real):

```powershell
dist\TATUAI_LENS_PostProcessor.exe --selftest --selftest-out "$env:TEMP\selftest.json"
```

Logs técnicos (sem texto e sem a chave): `%USERPROFILE%\.tatuai\lens-next\logs\postprocessor.log`.

## Configuração (variáveis de ambiente)

`GROQ_API_KEY`, `GROQ_MODEL` (padrão `openai/gpt-oss-120b`), `GROQ_BASE_URL` (padrão
`https://api.groq.com/openai/v1`, só https), `GROQ_TIMEOUT` (30 s), `GROQ_ENABLED` (true), `GROQ_MAX_RETRIES`,
`GROQ_MAX_TOTAL_SECONDS`, `GROQ_MAX_INPUT_TOKENS`, `GROQ_MAX_COMPLETION_TOKENS`, `GROQ_MAX_REQUESTS`,
`GROQ_MAX_SEGMENT_CHARS`, `GROQ_MIN_SUSPICIOUS`, `GROQ_CONTEXTUAL_RATIO`, `GROQ_LOW_CONFIDENCE`,
`GROQ_REQUIRE_LOCAL_EVIDENCE`, `GROQ_FALLBACK` (`original`|`error`), `GROQ_PRICE_INPUT_PER_MTOK`,
`GROQ_PRICE_OUTPUT_PER_MTOK`. Detalhes em [docs/ai/llm-postprocessing.md](../../docs/ai/llm-postprocessing.md).
