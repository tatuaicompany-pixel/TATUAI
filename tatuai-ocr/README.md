# TATUAI OCR

Ferramenta profissional de OCR a partir do baseline `[ocr]_teste_easy_openv2.3.py`.

O motor v2.3 permanece **intacto** em `baseline/ocr_teste_easy_openv2.3.py` (SHA-256 `e8a81fcc066ecc529669822d07d7d94389cbfcba719f9817c4c25579d4d0d828`). A evolução vive neste repositório.

## Arquitetura de desenvolvimento local

```text
Frontend (servidor estático)          Backend (FastAPI)
http://127.0.0.1:5500                 http://127.0.0.1:8000
        │                                     │
        └── web/static/index.html ── fetch ───┘  (cross-origin, CORS explícito)
                                              │
                                        ocr_engine/
```

URL oficial da interface:

```text
http://127.0.0.1:5500/web/static/index.html#nova
```

A interface também funciona servida pelo próprio FastAPI em `http://127.0.0.1:8000` — o HTML usa caminhos relativos e o JS resolve a base da API sozinho. Não abra o HTML via `file://`.

## Desenvolvimento local

### Backend

```powershell
cd "C:\Users\sandr\OneDrive\Documentos\tatuai-ocr"
$env:PYTHONPATH = (Get-Location).Path
python -m uvicorn web.api:app --host 127.0.0.1 --port 8000
```

Atalhos: `.\run.ps1`, `run.bat`, a configuração **TATUAI OCR (uvicorn)** de `.vscode/launch.json` ou a task **Backend :8000 (uvicorn)**.

### Frontend

Qualquer servidor estático apontado para a **raiz do projeto** (não para `web/static`), para que o caminho `/web/static/index.html` exista:

```powershell
.\run-frontend.ps1     # python -m http.server 5500 --bind 127.0.0.1
```

Com a extensão Live Server do VS Code: clique em *Go Live* com o projeto aberto na raiz. Depois abra `http://127.0.0.1:5500/web/static/index.html#nova`.

Task pronta para subir os dois: **Dev completo (:8000 + :5500)**.

### Backend em outra porta

A base da API é resolvida em um único lugar (`web/static/js/api.js`) nesta ordem:

1. `window.__TATUAI_API_BASE__`, se definido;
2. `localStorage["tatuai.apiBase"]`, que a tela **Configurações** grava;
3. a própria origem, quando a página já está na porta 8000;
4. `http://<host>:8000` como padrão.

Para mudar sem editar código: **Configurações → URL da API FastAPI → Salvar e testar**.

## CORS

`web/api.py` libera origens explícitas (sem `allow_origins=["*"]`): `127.0.0.1:5500`, `localhost:5500`, `127.0.0.1:8000`, `localhost:8000`, `127.0.0.1:3000`, `localhost:3000`. `Content-Disposition` é exposto para o JS ler o nome do arquivo exportado. Outra origem recebe resposta sem cabeçalho CORS e é bloqueada pelo navegador.

## Câmera local

`camera/camera_ocr.py` abre a webcam e envia cada captura direto ao `OCREngine`, sem passar pela API. Por isso não há limite de upload, orçamento de latência nem timeout: roda todas as variantes até o fim (`full_analysis`, sem early stop, sem redução de resolução).

```powershell
.\run-camera.ps1                      # ou run-camera.bat
.\run-camera.ps1 --auto --interval 5  # captura automática a cada 5 s
.\run-camera.ps1 --camera 1 --gpu     # outra câmera, com GPU
```

A captura só começa quando há **texto identificado** no quadro (`camera/text_presence.py`): o detector CRAFT do próprio EasyOCR roda numa thread sobre o frame mais recente (~300 ms a 640 px na CPU, pausado durante o OCR) e as regiões achadas aparecem em verde no preview. A detecção só vale se foi feita depois que a cena ficou legível e parada; mexeu, ela é descartada. Ajustes: `--text-min-regions` (padrão 1) e `--detect-width` (maior acha texto menor, mais lento).

Teclas: `ESPAÇO` captura (só com frame legível e texto identificado), `F` força a captura, `A` liga/desliga o automático, `Q`/`ESC` sai. O texto sai no terminal; imagem, `.txt` e `.json` ficam em `camera/captures/`, e o registro entra no histórico da interface (`--no-history` desliga).

Avaliação de legibilidade (`camera/legibility.py`), em três pontos:

1. **Antes do OCR, em todo frame:** nitidez (borda relativa ao contraste do traço, imune à granulação da webcam), contraste local do traço, luz (escuro/lavado), reflexo (só aviso) e movimento/obstrução entre frames. Frame reprovado deixa a borda vermelha e mostra o motivo; o automático só dispara com frame legível e parado por `--stable-seconds`.
2. **Depois do OCR:** veredito `LEGIVEL` / `DUVIDOSO` / `ILEGIVEL` / `SEM_TEXTO` / `INTERROMPIDO`, a partir da nota do motor, confiança, consenso entre variantes e avisos.
3. **Entre leituras:** compara com o texto anterior (`IGUAL` / `PARECIDO` / `DIFERENTE` + similaridade).

Interrupções registradas: câmera sem imagem (com reconexão automática), variantes cortadas por tempo, timeout, cancelamento e erro de variante. Tudo vai para `camera_evaluation` no `.json` da captura.

## Onde está cada parte

| Peça | Caminho no Explorer |
|---|---|
| HTML | `web/static/index.html` |
| CSS (tokens + tema escuro) | `web/static/css/app.css` |
| Cliente da API | `web/static/js/api.js` |
| Bootstrap da UI | `web/static/js/app.js` |
| Fluxo de OCR | `web/static/js/ocr.js` |
| Histórico | `web/static/js/history.js` |
| Tema | `web/static/js/theme.js` |
| Navegação por hash | `web/static/js/router.js` |
| Helpers de DOM/feedback | `web/static/js/ui.js` |
| Assets locais (SVG) | `web/static/assets/` |
| FastAPI | `web/api.py` |
| Motor OCR | `ocr_engine/` |
| Detecção de idioma | `ocr_engine/language/detector.py` |
| Histórico persistido | `data/history.jsonl` |
| Testes | `tests/` |
| Baseline v2.3 | `baseline/ocr_teste_easy_openv2.3.py` |

Sem CDN: não há Tailwind remoto, fonte externa nem imagem hospedada fora. A interface abre offline.

## Instalação

```powershell
cd "C:\Users\sandr\OneDrive\Documentos\tatuai-ocr"
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements-web.txt
```

EasyOCR baixa modelos na primeira execução (~100 MB). Nenhuma dependência nova foi adicionada nesta fase.

## Endpoints

| Método | Caminho | Função |
|---|---|---|
| GET | `/` | `index.html` |
| GET | `/css/app.css`, `/js/*.js`, `/assets/*` | estáticos (caminhos relativos do HTML) |
| GET | `/static/...` | mesmos estáticos, prefixo legado |
| GET | `/api/health` | status, motores, limites, origens permitidas |
| GET | `/api/engines` | sonda de backends |
| POST | `/api/ocr` | OCR (multipart: `file`, `strategy`, `languages`, `gpu`) |
| GET | `/api/history?limit=N` | lista (sem o texto completo) |
| GET | `/api/history/{id}` | registro completo, com texto |
| DELETE | `/api/history/{id}` | remove do arquivo |
| DELETE | `/api/history` | limpa tudo |
| POST/GET | `/api/export/docx` | DOCX do último OCR ou de `history_id` |
| POST/GET | `/api/export/json` | JSON do último OCR ou de `history_id` |

Erros seguem contrato fixo, sem traceback:

```json
{ "error": true, "code": "INVALID_FILE", "message": "Arquivo vazio.", "status": 400 }
```

Códigos: `INVALID_FILE` (400), `NOT_FOUND` (404), `FILE_TOO_LARGE` (413), `UNSUPPORTED_FORMAT` (415), `INVALID_CONTENT` (422), `INTERNAL_ERROR` (500), `ENGINE_UNAVAILABLE` (503).

## Motor em produção

**EasyOCR** (`pt`+`en`, CPU). Confiança é **heurística**, nunca probabilidade calibrada — a UI mostra `Tipo de confiança: heuristic` de propósito.

Tesseract entra **somente** em documentos esparsos (`text_density < 0.04`) quando o binário está disponível, para corrigir ordem de leitura (evidência no recibo). Não substitui EasyOCR. O diagnóstico separa `Motor do texto exibido` de `Motores executados`, então nenhum motor aparece como usado sem ter rodado.

PaddleOCR e TrOCR **não** estão em produção (Paddle sem wheel para Python 3.14; TrOCR não justificado — o outlier do recibo era ordem de linhas, não reconhecimento).

Motores opcionais: `requirements-optional.txt`.

## Detecção de idioma

Local, sem rede e sem dependência nova: `ocr_engine/language/detector.py` (pt/en/es por palavras funcionais, marcadores e sinais de caractere). Falha de idioma nunca derruba o OCR; o pior caso é `Idioma: desconhecido`.

Quando não há sinal suficiente (textos de tabela/números quase sem palavras funcionais), retorna `unknown` em vez de chutar.

## Testes

```powershell
$env:PYTHONPATH = (Get-Location).Path
python -m pytest -q                       # suíte completa
python -m pytest tests/test_frontend_5500.py -q   # origem :5500 -> :8000
python scripts/e2e_5500.py                # fluxo real com OCR, exportação e histórico
```

`tests/test_frontend_5500.py` sobe um servidor estático na 5500 (ou usa o Live Server que já estiver lá) e valida a comunicação cross-origin real. `tests/test_frontend_contract.py` reprova botão sem handler, dado fictício no HTML, CDN externo e `fetch` fora do `api.js`.

## Documentos

`ARCHITECTURE.md`, `CHANGELOG.md`.
