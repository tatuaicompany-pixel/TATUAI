# R-001 — Lições do LEGACY (LENS ZERO e tatuai-ocr(3))

- **Autor:** Agente 3 — Pesquisa e Reconhecimento
- **Data:** 2026-10-31
- **Escopo:** leitura (somente leitura) de relatórios do projeto anterior. Nenhum script do LEGACY foi executado,
  nenhum arquivo dele foi alterado, nenhum código foi copiado.
- **Natureza:** este documento **resume e cita** números já publicados pelo LEGACY. Nenhum número aqui foi
  reproduzido pelo LENS NEXT. Toda conclusão de engenharia para o NEXT está marcada como **[lição]**; toda
  afirmação que não consegui conferir na fonte está marcada como **não verificado**.

## 0. Convenções de citação

| Prefixo | Caminho real |
|---|---|
| `L:` | `C:\Users\sandr\OneDrive\Documentos\OCR_LENS_R6_TRAINING_BENCHMARK_20261027\OCR\LENS_ZERO` |
| `T:` | `C:\Users\sandr\OneDrive\Documentos\tatuai-ocr(3)` |

Abreviações usadas pelo LEGACY e mantidas aqui:
- **`lz-m1`**: versão da métrica do LENS ZERO (CER/WER/EM; normalização "fiel" = NFC + espaços colapsados).
- **alvo**: recorte da validação sem itens de escrita não latina (`ood`).
- **e1**: manifest com a errata 1 aplicada (n alvo = 292; antes da errata, n = 294).
- **val**: partição de desenvolvimento; **test**: partição de confirmação final (nunca executada no LEGACY).
- **p.p.**: pontos percentuais.

Ressalva geral, válida para **todos** os números de OCR do LEGACY: os conjuntos de avaliação eram
**sintéticos ou renderizados** (`lz-synthetic-1`, `tatuai-leens-bench-2`, P2 multiescrita). O LEGACY nunca teve
fotografias ou digitalizações reais com ground truth humano para texto impresso, nem manuscrito liberado
(`L:\docs\MODELS_AND_DATA.md`, seção "Dados de avaliação"; `L:\results\encerramento_fase_lens_20261029\RELATORIO.md` §1:
corpus real com 0 imagens). A partição `test` nunca foi executada (`L:\docs\AVALIACAO_TREINAMENTO.md` §2).
Portanto, **nenhum número abaixo é evidência de desempenho em documentos reais**.

---

## 1. Motores e modelos avaliados, com números

### 1.1 Texto impresso latino — linhas de base na validação (CPU i7-1355U, imagem original, sem pré-processamento)

**Antes da errata e1 (alvo, n = 294)** — fonte: `L:\docs\STAGE_REPORTS.md`, "Etapa 3", tabela "Linhas de base na
validação"; detalhes por categoria em `L:\results\baseline_paddle_v6small_original_val\REPORT.md`,
`L:\results\baseline_paddle_v6medium_original_val\REPORT.md`, `L:\results\baseline_easyocr_original_val_r2\REPORT.md`.

| Motor | CER (fiel) | IC 95% | WER | Exact Match | Latência mediana / p95 | Piso de CER por charset |
|---|---|---|---|---|---|---|
| EasyOCR 1.7.2 `latin_g2` + CRAFT | 9,55% | 8,39–10,70% | 36,57% | 20,7% | 0,59 s / 2,44 s | 1,41% |
| PaddleOCR PP-OCRv6 **medium** (det+rec) | 4,87% | 3,78–6,01% | 24,22% | 60,5% | 6,42 s / 27,59 s | 0,07% |
| PaddleOCR PP-OCRv6 **small** (det+rec) | 4,28% | 3,45–5,18% | 17,24% | 57,1% | 0,56 s / 2,18 s | 0,07% |

**Depois da errata e1 (alvo, n = 292)** — fonte: `L:\docs\PRIORIDADE_A.md`, "Antes: errata e1 reexecutada".

| Motor | CER | IC 95% | WER | Exact Match |
|---|---|---|---|---|
| EasyOCR | 9,28% | 8,15–10,45% | 36,43% | 20,9% |
| PP-OCRv6 small | **3,98%** | 3,18–4,87% | 16,89% | 58,9% |
| PP-OCRv6 medium | 4,59% | 3,49–5,81% | 24,06% | 62,3% |

Determinismo: 0 de 303 itens com texto diferente entre rodadas, nos três motores (mesma fonte).

**Comparações pareadas** (bootstrap pareado, 2.000 reamostragens, semente 20261022; Holm) — fonte:
`L:\results\analysis\comparacao_baselines_val.md` e `L:\results\analysis\comparacao_paddle_small_vs_medium_val.md`:
- small × EasyOCR: Δ −5,27 p.p. (IC −6,26 a −4,24); medium × EasyOCR: Δ −4,68 p.p. (IC −5,58 a −3,73). Ambos significativos.
- small × medium (alvo): Δ −0,59 p.p. (IC −1,45 a +0,24) — **não significativo**.
- Por categoria, small × medium: small muito melhor em `fontes_variadas` (−13,02 p.p., IC −16,34 a −9,19) e pior em
  `o0_pontuacao` (+3,79 p.p., IC +0,58 a +6,78) e `nao_latino` (+5,97 p.p.).

**Texto natural × estresse de glifos** (PP-OCRv6, alvo) — fonte: `L:\docs\AVALIACAO_TREINAMENTO.md` §3:

| Recorte | n | CER | WER | EM |
|---|---|---|---|---|
| small — texto natural (sintético + A + R latino) | 188 | 1,53% | 8,22% | 70,7% |
| small — estresse (bancos B + C, sequências sem contexto) | 106 | 11,13% | 33,74% | 33,0% |
| medium — texto natural | 188 | 1,25% | 5,40% | 73,9% |
| medium — estresse | 106 | 13,89% | 58,68% | 36,8% |

medium × small no texto natural: CER −0,28 p.p. (IC −0,54 a −0,07) e WER −2,82 p.p. (IC −5,01 a −1,03) — **medium
melhor em texto natural**; no estresse, WER do medium +24,95 p.p. (junta tokens espaçados). Mesma fonte.

**Classes de erro dominantes** (mesma fonte, §2–3):
- Recall de `O` maiúsculo: 64,5% (small), 72,1% (medium), lido como `0`; O/0/o = 28% das edições do small.
- Aspas tipográficas `‘ ’ “ ”` → `' "` e `·` → `.` de forma sistemática nos dois tamanhos, embora os caracteres
  estejam no dicionário.
- ~21% das edições do small em texto natural vinham de **defeito do ground truth** (4 slides com cabeçalho omitido
  na referência).
- 10% dos itens somam 48% das edições do small.

**Charset (piso de erro impossível de remover)** — fonte: `L:\docs\MODELS_AND_DATA.md`:
- EasyOCR `latin_g2`: não contém 25 caracteres críticos (`“ ” ‘ ’ … — – − ° § º © ® ™ £ ¥ ≤ ≥ ≠ ≈ ± × ÷ √ π`);
  piso de CER na val alvo 1,41%.
- Tesseract `tessdata_best` por+eng (`lstm-unicharset`, 136 símbolos): não contém `… – − ^ ª ≤ ≥ ≠ ≈ ± × ÷ √ π ·`;
  piso 1,07% (símbolos 2,38%, matemática 11,29%). O **binário** do Tesseract nunca foi instalado: não há
  baseline medida do Tesseract no LENS ZERO.
- PP-OCRv6 small/medium (18.708 símbolos): contém todos os caracteres críticos da lista do projeto; piso 0,07%.

**Ablações sem treino com PP-OCRv6 small** (val alvo, n = 292) — fonte: `L:\docs\PRIORIDADE_A.md` §A3–A5:
- `enable_mkldnn=True` (oneDNN): **falha em 100% dos itens** (`NotImplementedError ConvertPirAttribute2RuntimeAttribute`,
  Paddle 3.3.1, Windows).
- `cpu_threads=4`: texto idêntico à base.
- Reconhecimento sem detecção (`rec_only`): CER em sintéticos 39,5% contra 1,45% com det+rec → **rejeitado**.
- `unclip_ratio=2.0`: +0,33 p.p. (IC +0,06 a +0,66) → rejeitado; `box_thresh=0.5`: texto idêntico;
  `limit_type=max, side=960`: −0,04 p.p. (IC −0,32 a +0,19), neutro.
- Os limiares do cartão do modelo (0,2 / 0,45 / 1,4) **nunca foram medidos**
  (`L:\results\auditoria_geral_lens_r2\AUDITORIA_GERAL_LENS_R2.md`, brecha A25).

**Calibração da confiança** (352 linhas) — fonte: `L:\docs\PRIORIDADE_A.md` §A2: ECE 0,33 (superconfiante;
faixa 0,9–1,0 com confiança média 0,979 e 69% de linhas corretas); AUROC 0,885 (boa para triagem); abaixo de 0,90,
24 de 24 linhas estavam erradas.

**Latência decomposta** (n = 303 itens quentes, rota do app, bateria) — fonte:
`L:\results\auditoria_geral_lens_r2\AUDITORIA_GERAL_LENS_R2.md` §1 e §8.2:
- ponta a ponta p50 626 ms, p95 2,67 s, p99 13,5 s, máximo 32,7 s;
- detecção = 72,4% da soma do tempo de inferência; ~4,6 s por megapixel porque a configuração efetiva
  (`limit_type=min`, lado mínimo 64, teto 4.000 px) **nunca reduz** a imagem;
- reconhecimento ~226 ms por linha (p50, itens de uma caixa);
- PDF a 200 dpi: p50 14,7 s (n = 4); página ≥ 0,5 MP: p50 3,8 s, p95 23,9 s (n = 11);
- worker: 320 MB após a carga, pico 1.525 MB; ~9,7 núcleos ocupados com `cpu_threads=10` (padrão) numa CPU 2P+8E;
- partida a frio até o 1º resultado: 5,1–6,7 s (n = 3).
- A mesma configuração variou **2,55×** na mediana entre sessões
  (`L:\results\auditoria_geral_lens\AUDITORIA_GERAL_LENS.md` §1, item 2).

### 1.2 Multiescrita

**Sintético controlado P2, mesmo detector** — fonte:
`L:\results\benchmark_multiescritas_audit\relatorio_auditoria.md`, "Resumo executivo", item 1:
- PP-OCRv6 small (dicionário sem cirílico, árabe, Hangul): CER 82–91% por escrita (macro 86,93%);
- reconhecedores `*_PP-OCRv5_mobile_rec` por escrita: árabe 4,49%, coreano 10,12%, russo 5,59%, hindi 0,84%
  (macro 5,26%).
- Tamanho do P2 por escrita: cirílico 10, árabe 13, devanágari 9, coreano 13 itens
  (`L:\results\truthtime_validacao_modelos_20261029\RELATORIO.md` §3).

**Cobertura de dicionário** (`L:\results\multiscript\LENS_MULTISCRIPT_AUDIT.md` §3): PP-OCRv6 cobre latim 100%,
grego 69,6% (faltam `ς` e todas as vogais com tonos), kana 96,6%/98,9%, Han 74,2%; cirílico, árabe, hebraico,
devanágari e Hangul **0%**. Nenhum reconhecedor disponível cobria **hebraico**.

**CRNN próprio para grego e hebraico** (1,7 M parâmetros, CPU, só dados sintéticos com fontes permissivas; teste
em 10 famílias tipográficas não vistas) — fonte: `L:\results\multiscript\LENS_MULTISCRIPT_REPORT.md` §D1:

| Escrita | Modo | Linhas | CER (IC 95%, bootstrap por fonte) | EM | WER |
|---|---|---|---|---|---|
| Grega | CRNN, linha recortada | 300 | 3,84% (2,33–5,42) | 58,3% | 18,1% |
| Grega | CRNN, ponta a ponta | 60 | 5,59% (3,39–7,84) | 55,0% | 21,3% |
| Grega | produção latina (ponta a ponta) | 300 | 39,2% (34,1–44,4) | 1,7% | 81,0% |
| Hebraica | CRNN, linha recortada | 300 | 11,5% (5,5–20,5) | 33,3% | 42,9% |
| Hebraica | CRNN, ponta a ponta | 60 | 12,4% (6,4–21,2) | 30,0% | 43,3% |
| Hebraica | produção latina | 300 | 91,0% (90,2–91,9) | 0,7% | 98,1% |

- O hebraico foi treinado com **uma única família** (DejaVu Sans) e o dev usava a mesma família: o dev não mede
  generalização. CER por fonte de teste: 2,3% (Arial) a **51,3% (Courier New)** (mesma fonte).
- Portão pré-registrado (CER ≤ 5% e menor que a produção): grego atingido só por linha; hebraico não atingido.
- Nenhuma escrita foi validada em documento real; todas ficaram `TRAINED_NOT_VALIDATED` ou
  `IMPLEMENTED_PRETRAINED_NOT_VALIDATED` (`L:\results\truthtime_validacao_modelos_20261029\RELATORIO.md` §8).

**Quadros reais de alfabeto (n = 1 imagem por escrita, GT não confirmado)** — fonte:
`L:\results\auditoria_forense_multiscript\RELATORIO_AUDITORIA_FORENSE_MULTISCRIPT.md` §B–C:
- cirílico: 33/33 letras detectadas, mas 22/33 trocadas por **homóglifos** latinos/gregos (o vocabulário do
  reconhecedor cirílico inclui A–Z latino e maiúsculas gregas);
- Hangul: 8/40 jamo corretos; 12 jamo **sem caixa** de detecção e 15 em caixas fundidas;
- devanágari: troca de letras raras/quase idênticas e caixas que juntam letras;
- a amostra grega foi processada na rota **latina** por escolha manual errada do usuário.
- Ajustes de detecção que pareciam ajudar (cinza no Hangul; escala 0,75× no árabe) **não se confirmaram** em imagens
  independentes: Hangul +2,85 p.p. de CER, árabe +15,83 p.p.; a escala 0,75× mudou o texto de 90 itens latinos
  (35 melhores, 41 piores) (`L:\results\diag_det_ar_ko_confirm\relatorio_confirmacao.md`, resumo, itens 1 e 4).

### 1.3 Projeto anterior `tatuai-ocr(3)` (EasyOCR + camada própria "LEENS")

Fonte: `T:\docs\BENCHMARK.md` (versão 6.1.0, CER `m1` micro, `all_inputs`):

| Grupo | n | EasyOCR nativo | LEENS 6.1.0 | Natureza |
|---|---|---|---|---|
| A (documentos digitais sintéticos) | 41 | 5,57% | 2,80% | sintético |
| B (diversidade de fontes, recortes) | 77 | 22,66% | 22,45% | renderizado |
| C (O/o/0 + pontuação) | 109 | 16,02% | 15,90% | renderizado |
| R latino | 53 | 9,79% | 8,15% | renderizado |
| R não latino | 24 | 66,53% | 65,43% | renderizado |
| **E — manuscrito real (LION + Bentham)** | 80 | **83,46%** | **80,07%** | **real** |

- **Manuscrito não era suportado** (CER ~80%) e o Banco E foi depois **bloqueado por licença** (ver §3).
- Estrutura (métrica própria `s1`, 35 documentos sintéticos `STRUCTURE_V1`): Document Structural Fidelity 0,962;
  **tabela (linha íntegra) 0,295** — tabelas não resolvidas (mesma fonte).
- Ablação 6.0.0: "variantes múltiplas + consenso" **piorou** o CER (A +1,36 p.p., B +0,56, C +0,27, R +4,08) e
  custou ~1 s a mais por imagem; foi removido (mesma fonte, "Ablação").
- Classificador de glifo "FOFS": declarava 98,69%; em fontes nunca vistas caiu para ~72–76% (O/o/0 60,8–73,0%) —
  o número alto vinha de avaliação nas mesmas fontes do treino (mesma fonte, seção "FOFS").
- Reconhecedor CRNN próprio da "linha nova": CER real 0,38–0,54 contra 0,196–0,330 do `latin_g2`, não integrado
  (`T:\audit\TRAINING_INTEGRATION_AUDIT.md` §2). **Não verificado** independentemente: o próprio LEGACY registra que
  esse número não foi reverificado
  (`L:\results\auditoria_forense_multiscript\RELATORIO_AUDITORIA_FORENSE_MULTISCRIPT.md` §A).
- Latência API 6.0.0, A4 a 150 dpi com 18 linhas: p50 30,4 s; A4 300 dpi denso: p50 74,8 s; gargalo na detecção CRAFT
  em CPU (`T:\docs\BENCHMARK.md`, "Latência da API").
- A 6.0.0 devolvia **textos diferentes** em 13 documentos dependendo da velocidade da máquina (orçamentos de tempo no
  caminho de decisão); a 6.1.0 corrigiu (mesma fonte, "Medição controlada").
- Números históricos **descartados pelo próprio projeto** por não serem reproduzíveis ou por erro de método:
  98,28% / 91,47% / 101 ms; 99,27% (1 imagem); FOFS 98,69%; qualquer "accuracy" = 1 − CER macro sem normalização
  de espaços (mesma fonte, "Números históricos descartados").

### 1.4 Outros resultados

- Texto impresso em páginas embutidas num .docx (4 imagens, licença desconhecida, só uso interno): CER 0,18% (small),
  0,08% (medium); símbolos e fórmulas ~20,5%; alfabetos não latinos 66–69% com PP-OCRv6
  (`L:\docs\AVALIACAO_DOCX_RELATORIO.md`, "Por grupo").
- HTR: **nunca medido** no LENS ZERO, em nenhuma escrita
  (`L:\results\auditoria_geral_lens\AUDITORIA_GERAL_LENS.md` §3, "HTR").
- OMR, matemática estruturada (LaTeX), tradução, LLM local: **sem avaliação** no LENS ZERO
  (`L:\results\ampliacao_arquitetura_20261029\ESPECIFICACAO.md`: ICR e OMR "AUSENTE").
- TTS: Windows SAPI 5 local (vozes Microsoft Maria pt-BR e Zira en-US) implementado, mas **áudio não validado por
  ouvinte humano** (`L:\results\fase12_relatorio_consolidado_20261029\RELATORIO_FINAL.md`, fase 7).

---

## 2. Defeitos arquiteturais e problemas registrados (o que o NEXT deve evitar)

| # | Problema registrado | Evidência | [lição] para o NEXT |
|---|---|---|---|
| D1 | Escritas não latinas saíam **erradas e com status `ok`**, sem aviso (brecha P0 A01) | `L:\results\auditoria_geral_lens\AUDITORIA_GERAL_LENS.md` §5 P0 | Todo resultado declara a cobertura do motor; escrita fora do charset gera aviso explícito, nunca texto silencioso |
| D2 | Seleção **manual** de escrita errava na prática (grego na rota latina, Hangul na rota árabe, cirílico na devanágari) | relatório forense §B | Identificação de escrita por linha/bloco com evidência de várias letras, mais aviso de rota provável |
| D3 | Vocabulários com **classes gêmeas** (А/A, Ο/O, Δ/∆) → erros de identidade invisíveis | relatório forense §C2, §D | Restringir a decodificação ao repertório da escrita escolhida (máscara de logits) e sinalizar tokens com escrita misturada (UTS #39) |
| D4 | Confiança da linha = **média** das probabilidades; ECE 0,33; limiar do app 0,5 quase nunca disparava; percentual exibido podia ser lido como acurácia | `AUDITORIA_GERAL_LENS.md` A05; `AUDITORIA_GERAL_LENS_R2.md` A26 | Expor probabilidade mínima e margem top-2 por caractere; limiar escolhido na validação; rótulo "confiança do motor ≠ acurácia" |
| D5 | Detector **sem teto de redução** (`max_side 4000`, `limit_type=min`) → cauda de dezenas de segundos e pico de 1,5 GB | `AUDITORIA_GERAL_LENS_R2.md` A22 | Medir no LAB o teto de lado (o adaptador provisório do NEXT usa `max_side_len=4000`: precisa de ablação) |
| D6 | `cpu_threads=10` padrão numa CPU híbrida 2P+8E saturava a CPU e disputava com a interface | `AUDITORIA_GERAL_LENS_R2.md` A23 | Threads como parâmetro medido (A/B intercalado), não padrão de biblioteca |
| D7 | Runtime Paddle sem oneDNN no Windows (falha 100%); sem GPU utilizável; **dois Pythons** (3.14 no núcleo, 3.12 no worker) com IPC | `PRIORIDADE_A.md` A3; `MODELS_AND_DATA.md` | Um único Python (3.12) e runtime ONNX/OpenVINO medido; paridade ONNX × Paddle precisa ser **medida**, não presumida |
| D8 | Latência **não reprodutível** entre sessões (2,55×); medições na bateria, sem registro de energia; OneDrive sincronizando | `AUDITORIA_GERAL_LENS.md` A03; `AUDITORIA_GERAL_LENS_R2.md` §1 item 3; `T:\docs\BENCHMARK.md` | Protocolo com registro de energia/plano/carga e A/B **intercalado** (ver `lab/PROTOCOLO_BENCHMARK.md`) |
| D9 | Falhas intermitentes `cv2.error: Unknown C++ exception` em 95/303 itens com ~1,8 GB livres; o worker não tentava de novo | `PRIORIDADE_A.md`, "Robustez" | Reinício do worker + **uma** nova tentativa, com registro; falha vira status explícito, nunca texto vazio |
| D10 | PDF digital **sempre rasterizado** (camada de texto ignorada) | `AUDITORIA_GERAL_LENS.md` A12 | Extrair camada de texto com proveniência; OCR só quando não houver |
| D11 | Multicoluna saía **intercalada** linha a linha; sem hierarquia de parágrafos/tabelas; sem métrica de estrutura | `ESPECIFICACAO.md` §1; `AUDITORIA_GERAL_LENS.md` A13 | Layout e ordem de leitura como subsistema próprio, com GT estrutural e métrica de ordem |
| D12 | Fila do app **sem limite** (cada job até 25 MB em memória) | `AUDITORIA_GERAL_LENS_R2.md` A29 | Fila limitada com rejeição explícita |
| D13 | **Proliferação de aplicações e atalhos** (`lens_app`, `lens_ms_app`, `lens_learning`, `lens_orchestrator`, 4 `.bat`, atalho trocado entre eles); instância antiga em execução servia código novo e respondia 404 | `L:\README.md`; `encerramento_fase_lens_20261029\RELATORIO.md` §1, §9 | Uma única aplicação; experimentos só no LAB; versão do código exposta em `/health` |
| D14 | **Sem controle de versão** no início; depois 113 entradas não commitadas na pasta do OneDrive | `AUDITORIA_GERAL_LENS.md` A16; `encerramento...\RELATORIO.md` §2, §9 | Git desde o dia 1; dados e pesos fora do OneDrive |
| D15 | Console HTTP capaz de **disparar treino real** e orquestrador que **envia texto a provedores externos** de LLM | `L:\README.md`; `L:\docs\ENGINEERING_GUARDRAILS.md` | NEXT é local-first: nenhum endpoint de treino na aplicação; nenhum envio de texto para nuvem por padrão |
| D16 | **Defeitos de ground truth**: cabeçalho omitido em slides (~21% das edições do small em texto natural); itens CJK com □ na imagem; itens árabe/hebraico desenhados LTR (espelhados); referência hebraica provavelmente **copiada da saída do OCR** | `AVALIACAO_TREINAMENTO.md` §3; `PROTOCOL.md` "Erratas"; `truthtime...\RELATORIO.md` §4; relatório forense §C5 | GT com dupla transcrição independente; proibido pré-preencher GT de teste com saída de OCR; errata versionada |
| D17 | **Imagens de evidência não preservadas** (4 de 7 amostras só tinham hash) | relatório forense, resumo item 8 | Original imutável + SHA-256 no registro do item, antes de qualquer análise |
| D18 | Rodada invalidada porque o manifest perdeu `page_index` (PDF inteiro comparado com GT de 1 página; CER 146,6% no recorte PDF) | `L:\results\baseline_easyocr_original_val\INVALIDO.md` | Teste de regressão do próprio harness; rodadas nunca sobrescritas |
| D19 | Código editado **durante** uma rodada de benchmark | `STAGE_REPORTS.md`, Etapa 3, "Limitações" | Impressão digital do código registrada no início e conferida no fim |
| D20 | Memória do worker não somada (só processo principal: 111–124 MB contra ~320 MB reais) | `STAGE_REPORTS.md`, Etapa 3 | Medir RSS da **árvore** de processos |
| D21 | Métricas inconsistentes no projeto anterior: "character_accuracy" = 1 − CER sem piso e às vezes macro; indefinido devolvido como 0,0; "quality_score" heurístico; números não reproduzíveis | `AVALIACAO_TREINAMENTO.md` §4; `T:\docs\BENCHMARK.md` "Números históricos descartados" | Uma única implementação de métrica, versionada; micro oficial; N = 0 → indefinido |
| D22 | **Viés de seleção**: recortes < 50 px eram rejeitados e saíam do denominador; a "melhora" de 65,95% → 27,22% no banco B era em grande parte o fim desse viés | `T:\docs\BENCHMARK.md`, "Antes × depois da remediação" | Agregado oficial `all_inputs` (falha = hipótese vazia) |
| D23 | Dependência de tempo no caminho de decisão (orçamento de 1,7 s) tornava o texto **não determinístico** | `T:\docs\BENCHMARK.md`, "Medição controlada" | Nenhuma decisão de conteúdo dependente de relógio |
| D24 | Script legado: nunca usava a imagem original; `cv2.imread` falhava em caminho acentuado; falha do motor virava texto vazio; benchmark lia cada imagem duas vezes no Windows (`*.png` e `*.PNG`) | `L:\README.md`, "Por que não portar..." | Leitura de arquivos por bytes (caminhos com acento: este projeto mora em "Área de Trabalho"); glob sem duplicar por caixa |
| D25 | Pré-processamento "adaptativo" piorou o EasyOCR (+0,021 CER na val, +0,047 na val_ood); a fonte desse número **não foi localizada** pelo próprio LEGACY | `L:\docs\PROTOCOL.md`, "O que já se sabe" | Pré-processamento desligado por padrão; só entra com ablação isolada (**número não verificado**) |
| D26 | Super-resolução generativa e restauração aprendida podem **inventar traços** (O/0, diacríticos) | `AUDITORIA_GERAL_LENS_R2.md` §9 | Fidelidade acima de estética: nenhuma restauração generativa sem ablação e teste de alucinação |

---

## 3. Achados de licença e de dados

| Item | Situação registrada | Fonte |
|---|---|---|
| EasyOCR 1.7.2 | Código Apache-2.0; **licença dos pesos não declarada** pelo fornecedor (CRAFT credita clovaai) → bloqueia uso comercial até esclarecer | `L:\docs\MODELS_AND_DATA.md`; `L:\results\truthtime_validacao_modelos_20261029\RELATORIO.md` §2 |
| PP-OCRv6 small/medium e PP-OCRv5 mobile por escrita | Pesos Apache-2.0 (cartões do Hugging Face); **dados de treino não divulgados** → risco residual A17 | mesmas fontes; `AUDITORIA_GERAL_LENS.md` A17 |
| tessdata_best por/eng | Apache-2.0 (LICENSE verificada) | `MODELS_AND_DATA.md` |
| python-bidi | LGPL → manter como biblioteca separável | `AVALIACAO_TREINAMENTO.md` §5 |
| Bancos de manuscrito IAM, Bentham, LION, BRESSAY, RIMES, CVL, iForal, GNHK | **Bloqueados** por licença/regra do projeto | `MODELS_AND_DATA.md`; `ESPECIFICACAO.md` §3 |
| LION | NC-ND (não pode gerar produto); Bentham `license_unclear` | `T:\audit\TRAINING_INTEGRATION_AUDIT.md` §3 |
| HHD, KHATT, HKR, IIIT-HW-Dev (manuscrito não latino) | Licença não confirmada ou não comercial → `BLOCKED_LICENSE` | `L:\results\multiscript\LENS_MULTISCRIPT_REPORT.md` §E.6 |
| Imagens do .docx de avaliação (14) | Licença desconhecida (marcas d'água de bancos de imagem) → só avaliação interna, excluídas do corpus | `AVALIACAO_DOCX_RELATORIO.md`; `corpus_real_preparacao_20261029\RELATORIO.md` §7 |
| Fontes do Windows | Usadas só para renderizar avaliação; para **treino**, preferir fontes OFL/Apache; revisar EULA Microsoft | `AVALIACAO_TREINAMENTO.md` §5 |
| Pesos públicos de HTR | A maioria foi treinada em IAM/RIMES/Bentham, frequentemente não comerciais; os pesos herdam o risco | `AUDITORIA_GERAL_LENS_R2.md` §6.2 (marcado [INF] pelo próprio LEGACY) |
| Shaping para dados sintéticos (árabe, índicas, tailandês) | Pillow local sem `raqm` → geração sintética com formas erradas; escritas `BLOCKED_ARCHITECTURE` para treino sintético | `LENS_MULTISCRIPT_AUDIT.md` §4 |
| Armênio, georgiano, etíope | Sem fonte permissiva com ≥ 99% do núcleo → `BLOCKED_LICENSE` | `LENS_MULTISCRIPT_REPORT.md`, classificação |
| Corpus real | Processo de coleta pronto (cessão, SHA-256, remoção de GPS, 2 revisores, partição por documento), **0 imagens** capturadas | `L:\results\corpus_real_preparacao_20261029\RELATORIO.md` §3, §5 |

[lição] Licença do código ≠ licença dos pesos ≠ licença dos dados de treino. O NEXT deve registrar as três
separadamente para cada motor, e tratar "não declarada" como **bloqueio** para uso comercial.

---

## 4. Componentes e ideias que demonstraram qualidade (referência, não cópia)

Nada abaixo deve ser copiado; são padrões de projeto que o LEGACY mostrou funcionar e que o NEXT pode
reimplementar do zero.

1. **Métrica única versionada** (`L:\docs\METRICS.md`): CER/WER por Levenshtein com backtrace; micro oficial;
   macro secundária e nunca chamada de "global"; N = 0 → indefinido com motivo; caracteres emitidos em itens sem
   referência contados à parte; modos de normalização "fiel" (principal), "estrito" e "alnum" (secundária, nunca
   substitui a principal). Testada contra implementação ingênua em 300 pares aleatórios
   (`AVALIACAO_TREINAMENTO.md` §2).
2. **Agregado `all_inputs`** (falha/rejeição = hipótese vazia) como número oficial, `successful` ao lado com as
   contagens por status (`METRICS.md`).
3. **Protocolo de partição pré-registrado** (`L:\docs\PROTOCOL.md`): partição por fonte tipográfica e por hash do id;
   `test` só com `--final-confirmation`, uma vez por finalista; nenhum limiar escolhido olhando o teste; rodadas nunca
   sobrescrevem rodadas; ordem de experimentos (baseline → transformação isolada → combinações com ganho → roteamento
   → finalista × baselines).
4. **Errata versionada de GT** com SHA-256 da referência original e recusa de aplicar se o original mudar
   (`PROTOCOL.md`, "Erratas de referência").
5. **Análise de piso de charset** antes de rodar OCR: barata e decisiva (mostrou que EasyOCR e Tesseract por+eng
   **não conseguem** emitir caracteres que o pt-BR técnico usa) (`MODELS_AND_DATA.md`).
6. **Classes de confusão críticas** (O/0/o, I/l/1/|, S/5, B/8, hífens, vírgula/ponto, aspas, matemática, símbolos,
   acentos) com recall por caractere (`METRICS.md`, `lz-c1`).
7. **Comparação pareada** por bootstrap com correção de Holm e contagem "melhores/piores" por item
   (`results/analysis/*.md`).
8. **Proveniência completa por rodada**: `run_meta.json` com SHA-256 dos pesos, commit do Hugging Face fixado,
   impressão digital do código no início, parâmetros efetivos lidos do objeto em memória
   (`MODELS_AND_DATA.md`; `AUDITORIA_GERAL_LENS_R2.md` §2).
9. **Detecção compartilhada + reconhecedor por escrita**: arquitetura medida (P2 macro 86,93% → 5,26%) que não
   exige treino para cirílico, árabe, devanágari e Hangul (`benchmark_multiescritas_audit\relatorio_auditoria.md`).
10. **Política Unicode**: NFC sempre; NFKC nunca no texto inteiro; ZWJ/ZWNJ preservados; CER por grafema (UAX #29)
    como secundária; conversão visual ↔ lógica de RTL (UAX #9) testada em ida e volta
    (`LENS_MULTISCRIPT_REPORT.md` §B).
11. **"Sinalizar, não corrigir"**: correções contextuais automáticas de O/0 ou de aspas alterariam o texto sem
    evidência visual; a confiança serve para triagem (AUROC 0,885), não para trocar caracteres
    (`AVALIACAO_TREINAMENTO.md` §6B; `AUDITORIA_GERAL_LENS_R2.md` §6.0).
12. **Recuperação do worker**: classificar erro interno × erro de entrada; reiniciar e tentar **uma** vez; registrar
    o evento na página (`PRIORIDADE_A.md`, "Robustez do worker — corrigida").
13. **Ferramenta de corpus real** (`corpus_real_preparacao_20261029\RELATORIO.md` §5–10): cessão assinada com hash,
    remoção de GPS na derivada, original restrito, inspeção visual, dois revisores (um fluente na escrita), partição
    **por documento**, congelamento; "a saída do próprio LENS nunca é GT; LLM não substitui revisão humana";
    catálogo de 23 tipos documentais e roteiro com 8 condições de captura.
14. **Protocolo de validação com 12 critérios fixados antes dos dados** (CER por escrita com IC do Δ < 0, nenhuma
    escrita piora além de margem, latim byte-idêntico em ≥ 99%, ordem RTL, latência intercalada, memória, integridade
    de hashes, reprodutibilidade) (`L:\results\auditoria_viabilidade_roteamento\protocolo_validacao_real.md` §4).
15. **Taxonomia de estado por escrita/motor**: `BASELINE_PRODUCAO`, `IMPLEMENTED_PRETRAINED_NOT_VALIDATED`,
    `TRAINED_NOT_VALIDATED`, `BLOCKED_DATA`, `BLOCKED_LICENSE`, `BLOCKED_ARCHITECTURE` (`LENS_MULTISCRIPT_REPORT.md`).
16. **Treino com orçamento e avaliador pré-registrados** (hash do avaliador antes do treino; fontes de teste
    disjuntas e conferidas) (`LENS_MULTISCRIPT_REPORT.md` §C–D).
17. **Medição de latência intercalada** em processos novos, versões alternadas por documento
    (`T:\docs\BENCHMARK.md`, "Medição controlada de latência").
18. **Métrica estrutural** (fidelidade por componente: linha, parágrafo, ordem de leitura, tabela) e inversões de
    Kendall para ordem de leitura (`T:\docs\BENCHMARK.md`, STRUCTURE_V1; `protocolo_validacao_real.md` §3).

---

## 5. Lições mais importantes (síntese)

1. **Sem dados reais, nenhuma conclusão de produção é possível.** Todo o LEGACY mediu em sintético/renderizado;
   o corpus real terminou com 0 imagens. O primeiro entregável do LAB do NEXT deve ser o **corpus real autorizado
   pt-BR** com GT duplo, não mais um motor.
2. **PP-OCRv6 é a referência impressa a bater**: small CER 3,98% (IC 3,18–4,87; n = 292) contra EasyOCR 9,28% na
   mesma validação sintética; medium ganha em texto natural (CER −0,28 p.p., WER −2,82 p.p.) mas é ~11× mais
   lento na configuração Paddle CPU medida. O provisório do NEXT (RapidOCR + PP-OCRv6 small em ONNX) usa o mesmo
   modelo em outro runtime: a **paridade precisa ser medida**.
3. **Charset e licença eliminam candidatos antes do benchmark**: EasyOCR (pesos sem licença, 25 caracteres críticos
   ausentes) e Tesseract por+eng (sem `… – − ≤ ≥ ±` etc.) têm piso de erro estrutural em pt-BR técnico.
4. **Multiescrita é problema de roteamento, repertório e detecção, não de "treinar mais"**: reconhecedores oficiais
   por escrita levaram o P2 de 86,93% para 5,26%; os erros reais remanescentes foram homóglifos (22/33 no cirílico),
   detecção de letras isoladas (Hangul 8/40) e escolha manual errada da rota.
5. **HTR em português está bloqueado por dados**: o único número real do LEGACY é ~80% de CER (EasyOCR + camada
   própria, inglês/sueco), e os bancos públicos estão bloqueados por licença. HTR exige corpus próprio com cessão.
6. **Engenharia de medição importa tanto quanto o modelo**: metade dos "ganhos" e "acurácias" históricos do
   projeto anterior foram descartados por viés de seleção, avaliação no conjunto de treino, macro × micro e latência
   comparada entre sessões.
