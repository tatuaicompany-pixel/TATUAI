# Arquitetura TATUAI OCR

## Princípio

O baseline v2.3 era um arquivo único de ~2250 linhas (motor + métricas + GUI Tkinter + CLI). A versão 5.0 extrai as mesmas responsabilidades para módulos, sem reescrever o algoritmo de consenso.

O experimento `vision_intelligence_engine` (Área de Trabalho) **não** foi adotado: imports quebrados, ensemble de motores sem evidência, overengineering.

## Módulos

```text
ocr_engine/
├── core/            config, modelos, erros, cache, logging
├── ingestion/       imagem e PDF (até 20 páginas)
├── preprocessing/   análise de qualidade + variantes nomeadas + experimentais
├── lens/            ponte para os motores do LENS NEXT (bridge.py localiza lens_next e os pesos; runtime.py roda o
│                    pipeline de página do LENS, único por processo)
├── recognition/     contrato OCRBackend, LENS NEXT (produção), EasyOCR (reserva), Tesseract (esparso), Paddle/TrOCR (sonda)
├── postprocessing/  normalização, reconstrução espacial, consenso + Levenshtein
├── parsing/         estrutura do texto + validadores
├── quality/         scorer, calibração heurística, features
├── language/        detecção de idioma local (pt/en/es), sem rede
├── history.py       persistência JSONL (texto completo, get/delete/clear)
├── engine.py        orquestrador
└── cli.py           entrada de linha de comando

web/
├── api.py           FastAPI + CORS explícito + contrato de erro
└── static/
    ├── index.html   3 seções reais (#nova, #historico, #configuracoes)
    ├── css/app.css  tokens + tema claro/escuro por [data-theme]
    ├── assets/      logo.svg, document.svg (locais, sem CDN)
    └── js/
        ├── api.js      única fonte da base da API e dos fetch
        ├── app.js      bootstrap e health check
        ├── ocr.js      upload, validação, extração, render
        ├── history.js  lista, abre, exclui
        ├── theme.js    tema persistido
        ├── router.js   hash routing + sidebar
        └── ui.js       DOM, toast, clipboard, formatação
```

## Desenvolvimento cross-origin

```text
VS Code
├── servidor estático  :5500  ->  /web/static/index.html#nova
└── uvicorn            :8000  ->  /api/*  ->  ocr_engine
```

As duas portas são origens diferentes de propósito. Nada finge ser mesma origem: o `api.js` resolve a base do backend e o FastAPI libera as origens de desenvolvimento explicitamente. O HTML usa caminhos relativos, então o mesmo arquivo funciona servido pelo Live Server ou pelo FastAPI.

## Fluxo (5.4 — motores LENS NEXT)

```text
Entrada (imagem|PDF até 20 páginas) → validação → análise de qualidade
↓
LENS NEXT (ocr_engine/lens/runtime.py), por página:
  qualidade quality-heuristic/1
  → preparo page-prep/1: orientação 0/90/180/270 (PP-LCNet, conf ≥ 0,85) + autocontraste se contraste baixo
  → detecção de manuscrito handwriting-strokes/1 (informativa)
  → PP-OCRv5 mobile: detector → orientação de linha → escrita por sondagem → reconhecedor da escrita
     (sem pesos PP-OCRv5: RapidOCR · PP-OCRv6 small)
  → layout-lines/1 (ordem de leitura, parágrafos) → texto processado (NFC, espaços) → escrita + idioma
↓
LENS ok?  sim → texto do LENS (full_analysis também roda EasyOCR, só para comparação)
          não → pipeline legado abaixo, sobre a página já endireitada (aviso LENS_FALLBACK_EASYOCR)
↓
Quality score + parsing + avisos → DiagnosticsReport (com campo `lens`) + histórico
```

Localização: `lens_next` vem do venv, de `LENS_NEXT_SRC` ou da pasta irmã `LENS NEXT(vfinal)/src`; pesos de
`LENS_NEXT_MODELS`, da pasta `lens_models` do executável ou de `%USERPROFILE%\.tatuai\lens-next\models`.
`EngineConfig(ocr_engine="easyocr")` desliga o LENS.

## Fluxo legado (EasyOCR — reserva e `ocr_engine="easyocr"`)

```text
Entrada (imagem|PDF até 20 páginas)
↓
Validação de formato/tamanho
↓
Análise de qualidade (brilho, contraste, blur, ruído, skew)
↓
Seleção de variantes (fast|balanced|accuracy|full_analysis)
↓
Pré-processamento por nome exato
↓
EasyOCR
↓
Reconstrução espacial de linhas
↓
Tesseract apenas se o documento é esparso (text_density < 0.04)
↓
Consenso por evidência ponderada
↓
Detecção de idioma (isolada; falha aqui não falha o OCR)
↓
Quality score + parsing + avisos
↓
DiagnosticsReport (JSON) + histórico em data/history.jsonl
```

## Pipeline inteligente

A seleção **não** aplica todos os filtros. `Preprocessor.get_adaptive_variants()` escolhe um subconjunto. A variante `raw` entra no modo balanceado para o consenso poder preferir a imagem original quando filtros pioram o OCR.

Despacho é por **nome exato**. No baseline, `"contrast" in variant` fazia `deskew_contrast_binarize` executar o pipeline de denoise.

## Consenso

Não escolhe o maior `confidence`. Combina confiança do motor, similaridade entre variantes, estabilidade, estrutura, completeza, plausibilidade, diacríticos, pontuação e consistência espacial.

Tokens são alinhados por distância de edição, não por índice bruto.

## Interface

HTML/CSS/JS puro em módulos ES, sem framework e sem CDN. O Tkinter do baseline permanece apenas no arquivo original, como laboratório.

```text
Upload → POST /api/ocr → status → texto + idioma + qualidade → cópia/exportação/histórico
```

Regra de projeto: todo controle visível tem handler real. `tests/test_frontend_contract.py` falha se um `<button id=...>` do HTML não for referenciado por nenhum módulo JS, se houver `fetch` fora do `api.js`, se aparecer CDN externo ou dado fictício no HTML.
