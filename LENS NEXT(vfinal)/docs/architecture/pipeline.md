# Pipeline de OCR convencional (pipeline/1 + motor PP-OCRv5 multiescrita)

- **Escopo:** o caminho de um documento, do envio na interface até o resultado. Mostra onde cada responsabilidade
  vive no código.
- **Atualizado em:** 2026-11-04
- **Relacionados:** [registro de modelos](../ai/model-registry.md) · [cobertura medida](../ai/language-coverage.md) ·
  [API](../api/endpoints.md) · [ADR-0007](decisions/ADR-0007-ppocrv5-onnx-multiescrita.md)

## 1. Visão geral

```text
Interface (frontend/, página única)
  │  arquivo · colar (Ctrl+V) · câmera  →  pré-visualização  →  "Extrair texto"  [escrita: Automática | manual]
  ▼
API v1 (api/app.py)  POST /api/v1/jobs (multipart: file, source, script)  → 202 + tarefa
  ▼
JobManager (jobs.py): fila + 1 worker em thread própria; a API nunca bloqueia durante a inferência
  ▼
run_pipeline (orchestrator/pipeline.py)
  1 validating            acquisition/loader.py   formato real por assinatura, limites, PDF → páginas (≤ 20)
  2 analyzing_quality     quality/analysis.py     brilho, contraste, nitidez (somente medição)
                          preprocessing/page.py   orientação da página (0/90/180/270) + autocontraste se preciso
                          orchestrator/detectors  manuscrito, fórmulas, partituras, marcas (sinais de rota)
  3 identifying_script    (registro: a sondagem acontece dentro do motor, sobre as linhas detectadas)
  4 selecting_engines     orchestrator/router.py  motor por capacidade e regiões; dispositivo
  5 recognizing           orchestrator/execution  → PpOcrV5Engine.recognize_page(página, script_hint)
        a. detecção        PP-OCRv5_mobile_det     caixas quadriláteras de linha (independe de escrita)
        b. recorte         crop_line               perspectiva de cada linha (corrige inclinação local)
        c. orientação      PP-LCNet textline_ori   SINAL de 180°: linha marcada é lida nas duas orientações
        d. escrita         script_router (probe-ctc/1) ou escolha manual
        e. reconhecimento  reconhecedor PP-OCRv5 da escrita; páginas mistas: melhor reconhecedor por linha
        f. RTL             bidi.visual_to_logical  ordem visual → ordem lógica Unicode (árabe, persa, urdu)
  6 reconstructing        layout/reading_order    fileiras (RTL da direita p/ esquerda), blocos, texto bruto
                          postprocess/deterministic texto processado (regras determinísticas, rastreadas)
                          language/                escrita pelo texto (Unicode) + idioma por palavras-função
  7 finalizing            persistence/store.py    resultado JSON versionado (lens.result/1; campos aditivos 1.1/1.2), cache, histórico
  ▼
GET /api/v1/jobs/{id} (estado, etapas)  →  GET /api/v1/jobs/{id}/result  →  interface
```

Separação de responsabilidades: aquisição, preparo, detecção, reconhecimento e pós-processamento ficam em módulos
distintos. O motor não conhece a API. A interface conhece só a API.

## 2. Pré-processamento adaptativo (page-prep/1)

Cada ajuste só é aplicado quando a medição indica necessidade (`preprocessing/page.py`):

| Técnica | Quando | Por quê |
|---|---|---|
| Rotação da página 0/90/180/270 | classificador oficial com confiança ≥ 0,85 **e** proporção ≤ 2 | Fora desse domínio, o classificador deu falsos 180° (medido) |
| Autocontraste (corte 1%) | desvio-padrão de luminância < 35 | Só na entrada do reconhecimento; a geometria não muda |
| Inclinação e perspectiva por linha | sempre (é parte da detecção) | Caixas quadriláteras + recorte por perspectiva |
| Redimensionamento | sempre (contrato dos modelos) | Detector: lado mínimo 64, máximo 4000; reconhecedor: altura 48 |

Ficam **fora de propósito**: binarização (Otsu −3,4 p.p. de CER), CLAHE (−1,7 p.p.) e filtros de ruído. Eles
degradaram o reconhecimento na Fase 7 (`reports/htr/PHASE7_FINAL_AUDIT.md`). O desempenamento de página inteira
(UVDoc) não está instalado.

## 3. Identificação de escrita e roteamento (probe-ctc/1)

Não existe classificador visual de escrita pré-treinado, aberto e mantido para estas escritas. Por isso a
identificação usa os próprios reconhecedores (`recognition/ppocrv5/script_router.py`):

1. **Aceite antecipado latino:** se o reconhecedor latino lê as 4 maiores linhas com escore ≥ 0,75 por linha e
   ≥ 0,90 na página, a escrita é latina e as demais não são sondadas (caso mais comum, custo mínimo).
2. **Sondagem:** as 4 maiores linhas são lidas por todos os reconhecedores automáticos instalados. O escore de cada
   leitura é `confiança × fração das letras emitidas que pertencem às escritas nativas do reconhecedor`. Letras
   latinas emitidas por um reconhecedor não latino não contam, porque todos os dicionários incluem A–Z. Linha
   marcada como 180° é lida nas duas orientações e vale a melhor.
3. **Refinamento:** se a margem for < 0,30, até 12 linhas são relidas pelos 3 melhores candidatos.
4. **Decisão:** `identified` quando a cobertura atinge a evidência mínima do reconhecedor e a margem ≥ 0,10;
   `ambiguous` quando a margem é pequena; `undetermined` quando falta evidência (ex.: só números, ou escrita sem
   reconhecedor). Ambiguidade não esconde o resultado: o vencedor é usado, a incerteza é declarada e a interface
   oferece a escolha manual.
5. **Páginas mistas:** reconhecedores secundários (linhas vencidas com folga) entram na rota, e cada linha fica com
   o de maior escore. Linhas fracas (escore < 0,50) são reexaminadas por todos os reconhecedores e só trocam de
   reconhecedor com escore ≥ 0,80 e ganho ≥ 0,25.

A decisão é sempre por linha ou página, nunca por caractere isolado (Т/T e Р/P têm o mesmo desenho). Os limiares
são heurísticos e não são probabilidades calibradas.

**Rastreabilidade:** cada linha do resultado guarda `script`, `recognizer_id` (modelo que a leu), `direction`,
`confidence`, `bbox` e `polygon`. Cada página guarda `script_detection` (método, modo, status, candidatos e
escores, margem, linhas sondadas, linhas giradas) e `preprocessing`. `engine_runs[].model_ids` lista os modelos
efetivamente consultados na página.

## 4. Texto bruto e processado

`text.raw` é a saída do OCR, sem alteração além da ordem de leitura. `text.processed` aplica só regras
determinísticas e registradas em `transformations`. Nenhum LLM é usado no pipeline: `llm_corrected` e `translated`
saem `null`. Nada é descartado por baixa confiança; linhas abaixo do limiar são marcadas como `uncertain`.

**Revisão por LLM (Groq), fora do pipeline:** depois do resultado pronto, o usuário pode pedir a revisão de um
documento (`POST /api/v1/jobs/{id}/llm-review`, desligada por padrão, com consentimento por documento). Ela lê
`text.processed` e a confiança das linhas, envia só o texto dos trechos necessários, valida cada correção localmente
e grava `text.llm_corrected` + `llm_correction`, sem tocar `raw`, `processed`, páginas ou linhas. Ver
[llm-postprocessing.md](../ai/llm-postprocessing.md) e [ADR-0008](decisions/ADR-0008-revisao-llm-groq-sob-demanda.md).

## 5. Desempenho e memória

- Um worker processa uma tarefa por vez; a API e a interface continuam respondendo.
- O motor é carregado uma vez e reutilizado (`warm`). Os reconhecedores carregam sob demanda, só os que a página
  usa. A política LRU mantém no máximo 1 motor carregado, e os motores ociosos são descarregados após
  `model_idle_unload_minutes`.
- ONNX Runtime CPU com 2 threads, medido no i7-1355U como 3–4× mais rápido que o padrão. As latências medidas estão
  em [language-coverage.md](../ai/language-coverage.md).
- Resultado em cache por SHA256 do documento + impressão digital do pipeline (versões, modelos, escrita escolhida).

## 6. Extensão

Para um novo reconhecedor oficial: incluir o modelo em `MODELS` (revisão + SHA256) e um `RecognizerSpec` em
`RECOGNIZERS` (escritas nativas, direção, evidência mínima). O pipeline, a API (`GET /api/v1/ocr/scripts`) e a
interface passam a oferecê-lo sem outras mudanças. Ele só deve ser marcado como validado depois da medição
([language-coverage.md](../ai/language-coverage.md)).
