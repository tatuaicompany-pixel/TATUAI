# Changelog

## 5.6.0 — 2026-11-20

Métricas no canto da tela, nos dois modos.

- **Visual**: cartão translúcido no canto superior direito da câmera com latência da última leitura, latência média, precisão estimada (confiança do motor de OCR, 0–100) e número de leituras da sessão (últimas 50). `camera_ocr` passa a gravar `latency_ms` na avaliação.
- **Auditivo**: cartão no canto superior direito com latência do Whisper (última e mediana da última hora), confiança média da revisão das legendas e trechos (total e % incertos), atualizado a cada 2 s pelo novo `GET /api/v1/whisper/metrics` do Tatu_Whisper (só números agregados, sem texto das aulas; sem login, servidor só em 127.0.0.1).
- "Precisão" é uma estimativa (confiança do motor / da revisão): acurácia de verdade exige o texto correto para comparar.
- Testes: `tests/test_launcher_metrics.py`; no Tatu_Whisper, `backend/tests/test_metrics.py`.

## 5.5.2 — 2026-11-19

Preparado para rodar em qualquer Windows 10/11 x64 (repositório + instalador + zip de Release).

- `build-exe.ps1` sem caminhos desta máquina: acha a pasta com `LENS NEXT(vfinal)` subindo pelas pastas, acha o Python 3.12 (LocalAppData, Program Files ou `py -3.12`), reinstala dependências que faltem e usa as versões exatas do build testado (`requirements-build.lock.txt`, torch 2.15.0 CPU). `-InstallModels` baixa os pesos PP-OCRv5 do HuggingFace (SHA256 conferido).
- Corrigido para PCs novos: no PowerShell 5.1, um `import` que falha com stderr redirecionado e `$ErrorActionPreference = "Stop"` interrompia o script (`Invoke-Quiet`).
- `TatuaiOCR.exe --modo visual|auditivo` abre direto num modo.
- `scripts/gerar-release.ps1`: zip do executável para o GitHub Releases, sem a pasta `data` (capturas e histórico), com `.sha256`.
- Fora deste projeto (pasta `publicar` da área de trabalho): `exportar-repo.ps1` monta o repositório único (tatuai-ocr, LENS NEXT, EduTrack, Tatu_Whisper) sem segredos nem dados pessoais e faz um commit local; `raiz\instalar.ps1` instala tudo num Windows novo; `sandbox\` testa o zip num Windows limpo sem rede.

## 5.5.1 — 2026-11-19

Leitura em voz alta **sem ElevenLabs**: vozes do próprio Windows, offline e sem custo (`ocr_engine/tts/windows_voice.py`).

- Vozes pt-BR da Microsoft: **Maria** (feminina) e **Daniel** (masculino). O Daniel só existe no catálogo OneCore; o SAPI usa as duas apontando a categoria de tokens para `Speech_OneCore\Voices`. Um script PowerShell (COM do SAPI, sem biblioteca nova) grava WAV 22 kHz; o texto vai por arquivo temporário e as opções por variáveis de ambiente (nada do texto lido entra no código do script; `SVSFIsNotXML`).
- Sem chave, sem rede, sem cota. Se a voz faltar no Windows, a tela diz onde instalar (Configurações › Hora e idioma › Fala › Adicionar vozes).
- Escolha da voz em `%USERPROFILE%\.tatuai\voz\settings.json`. Removidos o módulo e os testes da ElevenLabs e o link "Chave ElevenLabs".
- O CORAA (pasta `CORAA-main`) foi avaliado e não usado: é um corpus de reconhecimento de fala (ASR, fala espontânea, CC BY-NC-ND 4.0), a pasta só tem o README, e virar voz exigiria treinar um modelo (e a licença não permite distribuí-lo).
- `camera_ocr.py --voice Maria|Daniel`. Testes: `tests/test_tts_windows.py` (dois geram fala real pelo SAPI).

## 5.5.0 — 2026-11-19

Tela inicial de **seleção de modo** antes da câmera.

- **Deficiente visual**: a tela da câmera (OCR, pastas por matéria, voz Helena/Rafael). A câmera liga ao escolher.
- **Deficiente auditivo**: legendas ao vivo do **Tatu_Whisper** dentro do **EduTrack** (pastas irmãs). O TATUAI não reimplementa nada: confere os requisitos (`hearing_mode.py`: pastas, Python do EduTrack, Node.js, chave da Groq como aviso), roda `Tatu_Whisper\launcher\Start-TatuWhisper.ps1 -Silent` e mostra o erro do log dele quando falha. "Encerrar legendas" usa `-Stop` (só o que o lançador iniciou); fechar o TATUAI encerra as legendas que ele abriu.
- O EduTrack e o modo visual usam a mesma porta 8000: a janela nunca deixa os dois ligados (trocar para o visual pede para encerrar as legendas; entrar no auditivo desliga a câmera).
- Botão "Trocar modo" no topo; todas as telas com o tamanho da maior.
- As 12 matérias + Outros aparecem sempre como pastas (vazias em tom apagado), no launcher e na interface web.
- Testes: `tests/test_hearing_mode.py`.

## 5.4.2 — 2026-11-18

Cada leitura é classificada numa **matéria escolar** antes de virar áudio (`ocr_engine/subjects/`).

- Matérias: Biologia, Química, Física, Matemática, História, Geografia, Português, Filosofia, Sociologia, Artes, Educação Física, Inglês e Outros. Classificador local `keywords/1` (vocabulário por matéria, sem rede, sem custo); texto em inglês vai para Inglês; evidência fraca vai para Outros.
- Câmera: a captura (`.png`, `.txt`, `.json`, `.wav`) é salva em `captures\<Matéria>\`; a fala só começa depois da classificação. O launcher mostra a matéria da última leitura.
- Histórico: campo `subject` em cada registro; registros antigos são classificados na leitura. A aba Histórico ganhou pastas por matéria ("Todas", "Biologia 2"...), que filtram a lista; a matéria aparece em cada item, no detalhe e no resultado de "Nova leitura". `/api/history` aceita até 200 itens.
- Testes: `tests/test_subjects.py`.
- Visual moderno: no launcher, formas desenhadas com antisserrilhado (PIL), sombras suaves, faixa do topo em gradiente com marca, fonte Segoe UI Variable, blocos grandes com ícone para pastas por matéria (abrem no Explorer) e para as vozes Helena/Rafael; na web, topo e menu em vidro translúcido, fundo com brilho azul, botões e item ativo em gradiente, cartões sem borda que sobem no hover e pastas em blocos grandes.
- Visual mais claro e arredondado, em azul e branco: o launcher deixou o tema escuro (faixa azul no topo, cartões brancos, botões em pílula, vídeo com cantos arredondados) e a interface web ganhou raios maiores, navegação e botões em pílula e pastas de matéria em azul.

## 5.4.1 — 2026-11-17

Leitura em voz alta dos textos da câmera com a **ElevenLabs** (`ocr_engine/tts/`).

- **Chave da API**: `%USERPROFILE%\.tatuai\elevenlabs\api_key.txt` (uma linha com a chave `sk_...`; linhas com `#` são ignoradas). `ELEVENLABS_API_KEY` tem prioridade. O link "Chave ElevenLabs" do launcher abre esse arquivo no Bloco de Notas. Fica fora do `dist`, então recompilar não apaga a chave.
- **Vozes**: seletor no launcher, "♀ Feminina · Helena" / "♂ Masculina · Rafael", lembrado entre aberturas. O ID de cada voz é achado pelo nome (My Voices, depois Voice Library em português, que é adicionada à conta) e guardado em `voices.json` na mesma pasta; dá para fixar outro `voice_id` lá.
- Cada captura com texto novo gera `camera_*.wav` ao lado do `.txt` e toca na hora (modelo `eleven_multilingual_v2`, WAV 22 kHz). Leitura igual à anterior não é falada de novo; textos acima de 2500 caracteres são cortados no fim de frase. A fala roda numa thread própria: a câmera não espera a rede, e falha da ElevenLabs só aparece na linha de status da voz.
- `camera_ocr.py`: `--voice Helena|Rafael` e `--no-voice`.
- Testes: `tests/test_tts_elevenlabs.py` (servidor HTTP falso local; não gasta cota).

## 5.4.0 — 2026-11-14

Motores do **TATU'AI LENS NEXT** integrados ao programa inteiro (API web, launcher com câmera, CLI da câmera e exportações).

- **Motor principal = LENS NEXT** (`ocr_engine/lens/`, backend `lens_next`): PP-OCRv5 mobile multiescrita (ONNX oficial, 12 reconhecedores por escrita, identificação de escrita por sondagem, orientação de linha). Se os pesos PP-OCRv5 faltarem, o próprio LENS usa RapidOCR · PP-OCRv6 small; se o LENS faltar, falhar ou não achar texto, o pipeline EasyOCR (variantes + consenso) assume como reserva. `EngineConfig(ocr_engine="easyocr")` volta ao modo legado.
- **Pré-processamento** (`page-prep/1` do LENS): orientação de página 0/90/180/270 pelo classificador PP-LCNet_x1_0_doc_ori (só com confiança ≥ 0,85) e autocontraste só com contraste baixo. A página endireitada vira a página do resultado e também alimenta a reserva EasyOCR. O LENS recebe a página sem binarização (no LENS, Otsu piorou o CER em 3,4 p.p. e CLAHE em 1,7 p.p.).
- **Extração e derivados**: ordem de leitura e parágrafos (`layout-lines/1`), texto processado com proveniência (NFC + espaços, hashes de entrada/saída), escritas por faixas Unicode + identificação visual, idioma por palavras-função em pt/en/es/fr/de/it (o detector legado pt/en/es cobre o que o LENS não decide), detecção de manuscrito (`handwriting-strokes/1`, aviso `HANDWRITING_DETECTED`).
- `DiagnosticsReport.lens` (schema 3.3): motor, modelos, estado frio/quente, qualidade, preparo, escrita, idioma, blocos, linhas com polígonos e incerteza, transformações e tempos por etapa. Em PDF, `lens.pages[]` por página.
- `full_analysis` também roda as variantes EasyOCR só para comparação (`consensus_report.legacy_comparison`); o texto exibido continua sendo o do LENS.
- Câmera: a detecção de presença de texto usa o detector PP-OCRv5 (`lens_ppocrv5_det`) em vez do CRAFT do EasyOCR, sem carregar o torch. `camera_ocr.py` ganhou `--engine`, `--script` e `--compare-legacy`. Avisos de reserva do LENS não rebaixam o veredito de legibilidade.
- `/api/health` e `/api/engines` mostram o motor realmente ativo e o estado do LENS (`lens_next`). A interface exibe motor, escrita identificada e preparo da página.
- O runtime do LENS é único por processo: API, launcher e câmera compartilham os pesos em memória.
- Build: `build-exe.ps1` embute `lens_next`, os pesos PP-OCRv5 (116 MB, SHA256 conferido antes) e o RapidOCR; `requirements-lens.txt` com versões do lock do LENS NEXT.
- Testes: `tests/test_lens_integration.py` (reserva, modo legado, full_analysis, rotação, multipágina, idioma, detector da câmera; dois testes rodam o PP-OCRv5 real e são pulados sem os pesos).

## 5.3.0 — 2026-09-03

Frontend real em `http://127.0.0.1:5500/web/static/index.html#nova`, backend em `:8000`.

- **Causa raiz corrigida**: o JS usava `const API_BASE = window.location.origin`, então em `:5500` toda chamada ia para `http://127.0.0.1:5500/api/*` (404 do servidor estático). Base da API agora resolvida em `web/static/js/api.js` (override global → localStorage → origem se porta 8000 → `:8000`).
- CORS explícito no FastAPI para `127.0.0.1/localhost` nas portas 5500/8000/3000, sem `allow_origins=["*"]`; `Content-Disposition` exposto para o download nomear o arquivo.
- HTML reescrito com três seções reais e navegação por hash (`#nova`, `#historico`, `#configuracoes`); sidebar abre/fecha com estado persistido.
- Tailwind CDN e imagens do googleusercontent removidos. CSS próprio com tokens e tema claro/escuro por `[data-theme]`, persistido em `localStorage` (claro/escuro/seguir o sistema). Assets SVG locais.
- JS quebrado em módulos ES: `api.js`, `app.js`, `ocr.js`, `history.js`, `theme.js`, `router.js`, `ui.js`. `fetch` só existe no `api.js`.
- Botões decorativos removidos (traduzir, recortar, melhorar imagem, buscar na web, scanner, notificações, filtros de visualização). O que ficou executa ação real: copiar (com fallback e feedback verdadeiro), baixar TXT, ler em voz alta, exportar DOCX/JSON, remover arquivo, colar imagem, câmera.
- Histórico real: `data/history.jsonl` passa a guardar o texto completo, idioma e motores. Novos endpoints `GET /api/history/{id}`, `DELETE /api/history/{id}`, `DELETE /api/history`. A UI lista, abre, copia, exporta e exclui — exclusão altera o arquivo, não só o DOM.
- Exportação DOCX/JSON aceita `history_id`, então uma leitura antiga pode ser exportada depois do restart.
- Contrato de erro `{error, code, message, status}` em todos os endpoints, sem traceback; o frontend traduz 400/413/415/422/500/503 e falha de rede.
- Detecção de idioma local em `ocr_engine/language/detector.py` (pt/en/es, sem dependência nova, sem rede). Medida em 87,2% de acurácia no ground truth, 0 erro afirmativo, 0,10 ms — empata com langdetect (que erra 5 com convicção e é ~266× mais lento) e ganha do langid. Falha de idioma não derruba o OCR.
- Diagnóstico distingue `selected_motor` (motor do texto exibido) de `motors_used` (executados), evitando creditar motor que não rodou.
- Estáticos também montados na raiz, para os caminhos relativos do HTML funcionarem igual em `:5500` e `:8000`.
- Testes: 38 → 86. Novos arquivos `test_frontend_5500.py` (servidor estático real na 5500 + CORS real), `test_frontend_contract.py` (anti-fachada), `test_history_store.py` (persistência e restart), `test_language_detection.py`, `test_reading_order.py` (linhas e colunas).
- Scripts: `scripts/e2e_5500.py` (fluxo completo com OCR real), `scripts/measure_language.py`, `scripts/compare_language_libs.py`, `run-frontend.ps1/.bat`, tasks do VS Code para subir as duas portas.
- Removidos: `web/static/js/tailwind-config.js` e `scripts/split_static.py` (código morto após a reescrita).

## 5.2.0 — 2026-09-03

- CSS e JS extraídos para `web/static/css` e `web/static/js`; a UI deixa de viver só inline no HTML.
- FastAPI continua a servir `GET /` e `/static/*`. Scripts `run.ps1` / `run.bat` e `.vscode/launch.json`.
- Contrato `OCRBackend` (EasyOCR, Tesseract, Paddle, TrOCR). Produção = EasyOCR.
- Tesseract 5.5.3 medido: corrige ordem do recibo (CER 0.024 vs 0.735); falha em tilted. Fallback só em documento esparso.
- PaddleOCR e TrOCR avaliados e **não** colocados em produção (Paddle sem wheel 3.14; TrOCR sem justificativa).
- Variantes experimentais gaussian/median/bilateral registradas, não aplicadas por padrão.
- Diagnóstico JSON: `motors_used`, `variants_used`, `raw_text`, `confidence_type=heuristic`, `cache_status`.
- Outlier `receipt` investigado e mantido no benchmark. `docs/OCR_EXPERIMENTS.md`.

## 5.1.0 — 2026-09-02

- FastAPI validado: health, UI, upload inválido, OCR, PDF de 3 páginas, export DOCX, histórico.
- PDF multipágina (até 20 páginas), com truncamento explícito.
- Validação de conteúdo (magic bytes) para arquivos vazios, disfarçados ou corrompidos.
- Cache devolve cópia e reporta latência real do hit (não a do cálculo original).
- Modo `fast`: uma variante; imagem boa usa só `raw`.
- Câmera, exportação DOCX/JSON, histórico persistente.
- Tesseract não comparado: binário ausente no PATH.


- Extração modular do baseline v2.3 sem apagar o arquivo original.
- Correção do despacho de pré-processamento (match exato; `deskew_contrast_binarize` deixa de cair em denoise).
- Correção do WER (`token_alignment` não era unpackable no baseline).
- Variante `raw` no pipeline inteligente e no A/B.
- Consenso de tokens por alinhamento, não por índice.
- Quality scores 0–100: image, OCR, consensus, parsing, final.
- Diagnóstico JSON estruturado e exportação TXT/JSON/CSV.
- Logging por níveis, sem `except: pass`.
- FastAPI + interface Stitch (botão Extrair texto agora tem `id` e dispara `/api/ocr`).
- Dataset sintético, testes unitários e runner de benchmark CER/WER.

## 4.1.0 — baseline

- Arquivo único `[ocr]_teste_easy_openv2.3.py`: EasyOCR, variantes, consenso, Tkinter, self-test.
