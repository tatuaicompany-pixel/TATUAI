# R-002 — Candidatos a motores por subsistema

- **Autor:** Agente 3 — Pesquisa e Reconhecimento
- **Data da verificação:** 2026-10-31
- **Escopo:** levantamento de candidatos e **shortlist para benchmark**. Isto **não** é promoção de motor:
  promoção só via coordenador + Agente 4, com o protocolo `lab/PROTOCOLO_BENCHMARK.md`.
- **Método:** páginas oficiais (GitHub, PyPI, cartões do Hugging Face) consultadas nesta data; números do projeto
  anterior citados de `R-001-licoes-do-legado.md` (que cita o arquivo exato). Nada foi instalado, baixado ou executado.

## 0. Legenda e regras de leitura

| Marca | Significado |
|---|---|
| **[V]** | verificado nesta tarefa, na fonte linkada |
| **[V2]** | verificado só em fonte secundária (blog, agregador, notícia); precisa de confirmação na fonte primária |
| **[L]** | número ou fato medido pelo LEGACY (fonte exata em R-001) — em dados **sintéticos/renderizados** |
| **[NV]** | **não verificado** (conhecimento prévio ou inferência; não conferido nesta tarefa) |
| **[est.]** | estimativa **aritmética** (parâmetros × bytes por peso), **não medida** |

- "Licença dos pesos" ≠ "licença do código" ≠ "licença dos dados de treino". "Não declarada" = **bloqueio** para uso
  comercial até esclarecimento jurídico.
- "Cabe na MX550 2 GB" é sempre [est.] ou [NV] neste documento: **nada foi medido**. A medição de RAM/VRAM é parte
  do protocolo.
- Hardware de referência: i7-1355U (2P+8E), 16 GB RAM, NVIDIA MX550 2 GB, Intel Iris Xe, Windows 11, Python 3.12.
  Secundário: RTX 5060 8 GB, 32 GB RAM. Suporte da RTX 5060 (arquitetura Blackwell) por cada runtime: **[NV]**.
- Evidência pública de qualidade quase nunca cobre **pt-BR**: OmniDocBench e olmOCR-Bench são majoritariamente
  chinês/inglês. Para o NEXT, o benchmark próprio em pt-BR é obrigatório; números de fornecedor servem só para
  triagem.

### Critérios eliminatórios (aplicados antes do benchmark)
1. Execução 100% local, sem envio de documento para rede.
2. Licença do código **e** dos pesos declarada; compatível com uso comercial (ou decisão explícita do titular).
3. Charset/repertório cobre o alvo (piso de charset medido, como no LEGACY — R-001 §1.1).
4. Instalável em Python 3.12 / Windows 11 sem compilar toolchain exótica (ou isolável em processo próprio).

---

## 1. Runtimes transversais

| Runtime | Licença | Uso | Observações |
|---|---|---|---|
| ONNX Runtime | MIT [NV] | RapidOCR, OnnxTR, TexTeller (opção) | CPU; provedores CUDA (MX550) e DirectML [NV] |
| OpenVINO | Apache-2.0 [L: `AUDITORIA_GERAL_LENS_R2.md` §10, marcado REF] | RapidOCR, PP-OCRv6 | PaddleOCR 3.7.0 declara 5,2× de ganho com OpenVINO no medium em Xeon [V: [releases](https://github.com/paddlepaddle/PaddleOCR/releases)]; ganho no i7-1355U/Iris Xe [NV] |
| PaddlePaddle 3.3.1 | Apache-2.0 [L] | PaddleOCR nativo, PaddleOCR-VL | oneDNN falhou em 100% dos itens no Windows [L]; serve como referência de **paridade** com o ONNX |
| PyTorch | BSD-3 [NV] | docTR, TrOCR, VLMs, Kokoro | build CUDA para Blackwell (RTX 5060) [NV] |
| llama.cpp | MIT [NV] | LLMs e VLMs quantizados (GGUF) | PaddleOCR 3.4.1 adicionou backend `llama-cpp-server` ao PaddleOCR-VL [V: [releases](https://github.com/paddlepaddle/PaddleOCR/releases)] |
| CTranslate2 | MIT [NV] | Argos Translate, OPUS-MT convertido | CPU/GPU [NV] |

---

## 2. OCR impresso (pt-BR)

| Candidato | Código | Pesos | Comercial | Cobertura | RAM/VRAM; MX550 | Maturidade | Integração Py 3.12/Win | Evidência |
|---|---|---|---|---|---|---|---|---|
| **RapidOCR 3.10.0** + PP-OCRv6 **small** (ONNX) — *provisório atual* | Apache-2.0 [V: [PyPI](https://pypi.org/project/rapidocr/)] | Apache-2.0 [V: [repo, MODEL_LICENSES](https://github.com/RapidAI/RapidOCR)]; dados de treino não divulgados [L] | sim, com risco residual de procedência [L] | modelo único de 50 idiomas [V: [releases](https://github.com/paddlepaddle/PaddleOCR/releases)]; charset 18.708 com todos os caracteres críticos PT [L] | wheel de ~27,2 MB com modelos small embutidos [V: [docs](https://rapidai.github.io/RapidOCRDocs/latest/install_usage/rapidocr/install/)]; RAM do runtime ONNX [NV]; CPU ok; GPU [NV] | lançamentos mensais em 2026 (3.10.0 em 2026-10-08) [V] | `pip install rapidocr onnxruntime`; Python ≥ 3.8 [V] | LEGACY, **runtime Paddle**: CER 3,98% (IC 3,18–4,87), WER 16,89%, n = 292 sintético [L]. Paridade ONNX × Paddle: **[NV]** |
| PP-OCRv6 **medium** (34,5 M parâmetros) via RapidOCR ONNX | idem | Apache-2.0 [V2/L] | idem | idem | maior; [NV] | idem; disponível no RapidOCR [V: [model list](https://rapidai.github.io/RapidOCRDocs/latest/model_list/)] | idem | fornecedor: +5,1% rec. e +4,6% det. sobre PP-OCRv5_server [V: [releases](https://github.com/paddlepaddle/PaddleOCR/releases)]; LEGACY: melhor em texto natural (CER −0,28 p.p., WER −2,82 p.p.), pior em estresse; ~11× mais lento no runtime Paddle CPU [L] |
| PP-OCRv6 **tiny** (1,5 M) | idem | idem | idem | 50 idiomas exceto japonês [V: model list] | menor [NV] | idem | idem | qualidade [NV] — candidato só se latência virar restrição |
| PaddleOCR 3.7.0 nativo (Paddle) | Apache-2.0 [L] | idem | idem | idem | worker 320 MB → pico 1.525 MB [L] | ativo [V] | exige paddlepaddle (sem oneDNN no Windows) [L] | serve de **referência de paridade** para o ONNX |
| **Tesseract 5.5.3** + `tessdata_best` `por` | Apache-2.0 [L] | Apache-2.0 [L] | sim | `por`+`eng` sem `… – − ^ ª ≤ ≥ ≠ ≈ ± × ÷ √ π ·`: piso de CER 1,07% (matemática 11,29%) [L] | CPU apenas; leve [NV] | 5.5.3 de 2026-07-24 [V2: [winget](https://wingetgui.com/apps/tesseract-ocr-tesseract)] | binário externo (instalador) + wrapper | sem baseline medida no LEGACY (binário nunca instalado) [L] |
| docTR 1.1.0 (Mindee) | Apache-2.0 [V: [repo](https://github.com/mindee/doctr)] | [NV] por modelo | [NV] | vocabulário pt-BR dos modelos pré-treinados **[NV]** | PyTorch [V] | ativo [NV] | Python ≥ 3.11, só PyTorch [V] | [NV] |
| EasyOCR 1.7.2 | Apache-2.0 [L] | **não declarada** [L] | **bloqueado** | `latin_g2` sem 25 caracteres críticos [L] | pico 4,35 GB [L] | sem release desde 2024-09 [L] | ok | CER 9,28% [L] — **excluído** (licença dos pesos) |
| Surya 2.5 (Datalab) | Apache-2.0 [V: [repo](https://github.com/datalab-to/surya)] | OpenRAIL-M modificada: grátis para pesquisa, uso pessoal e empresas < US$ 5 M; acima disso, licença paga [V] | **restrito** | 90+ idiomas; layout, ordem, tabelas, LaTeX [V] | ~4,8 GB RSS em M4 Max (bf16) [V] | ativo [V] | torch; llama.cpp [V] | benchmark próprio do fornecedor [V] — **só referência**, não candidato sem decisão de licença |
| **PaddleOCR-VL-1.6** (VLM ~0,9–1,0 B) | Apache-2.0 | Apache-2.0 [V: [cartão HF](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.6)] | sim [NV: procedência dos dados] | fórmulas, tabelas, gráficos, selos [V]; PaddleOCR-VL 1.0 declarava 109 idiomas [V2]; idiomas do 1.6 **[NV]** | pesos BF16 ≈ 2 GB [est.] → **não cabe** na MX550 em BF16; quantizações GGUF da comunidade [V: citadas no cartão] [NV qualidade]; RTX 5060 provável [NV] | 1.5 (jan/2026) → 1.6 (mai/2026) [V] | transformers (CPU/CUDA), vLLM, llama.cpp [V] | OmniDocBench v1.6: 96,33% [V: [releases](https://github.com/paddlepaddle/PaddleOCR/releases)] (chinês/inglês; pt-BR [NV]). **Risco: geração pode inventar texto** |
| Chandra 2 (Datalab) | Apache-2.0 [V: [repo](https://github.com/datalab-to/chandra)] | OpenRAIL-M modificada: grátis < US$ 2 M; proíbe uso competitivo com a API da Datalab [V] | **restrito** | 90+ idiomas; manuscrito; formulários [V] | tamanho não declarado [V]; teste em H100 [V] | 2 (mar/2026) [V] | vLLM / HF [V] | olmOCR-bench 85,8 ± 0,8 [V] — **só referência** |
| dots.ocr, DeepSeek-OCR (1 e 2), olmOCR 2 | MIT / MIT ou Apache / Apache [V2: [comparativo](https://www.spheron.network/blog/best-open-source-ocr-vlm-self-host-gpu-cloud-2026/)] | idem [V2] | [NV] | [NV] | 1,7 B a ~7 B [V2] → fora da MX550; RTX 5060 talvez [NV] | ativos [V2] | vLLM/HF [NV] | olmOCR-bench: dots.ocr 1.5 83,9; olmOCR 2 82,4 [V: tabela do repo Chandra] — fora da shortlist inicial |

**Observações**
- O provisório do NEXT (RapidOCR) carrega também o classificador de orientação de linha
  `ch_ppocr_mobile_v2.0_cls_mobile.onnx` [V: docs RapidOCR]; o LEGACY rodava com orientação **desligada** [L]. O efeito
  dele em CER precisa de ablação.
- O detector com teto 4.000 px foi a principal causa de cauda de latência e pico de memória no LEGACY [L]; o
  adaptador provisório do NEXT usa `max_side_len=4000` — ablação obrigatória (CER e latência).

### Shortlist para benchmark — OCR impresso pt-BR
1. **S1** RapidOCR + PP-OCRv6 small (ONNX, CPU) — linha de base provisória.
2. **S2** PP-OCRv6 medium (ONNX, CPU; e GPU MX550 se o provedor CUDA funcionar).
3. **S3** Tesseract 5.5.3 `tessdata_best` `por` — controle clássico independente (piso de charset conhecido).
4. **S4** PaddleOCR-VL-1.6 — no ambiente RTX 5060 e um teste de viabilidade em CPU; **teste de alucinação obrigatório**.
5. **Controle de paridade:** PP-OCRv6 small no runtime Paddle nativo × ONNX, mesmas imagens (texto idêntico por item).
6. Opcional: docTR, só se o vocabulário pt-BR dos pesos pré-treinados for confirmado.

---

## 3. OCR multiescrita (cirílica, grega, árabe, hebraica, devanágari, CJK, coreana…)

| Candidato | Licença código / pesos | Cobertura real | MX550 / CPU | Evidência |
|---|---|---|---|---|
| **PP-OCRv5 mobile rec por escrita** via RapidOCR (`cyrillic`, `arabic`, `devanagari`, `korean`, `el`, `eslav`, `th`, `ta`, `te`, `latin`) | Apache-2.0 / Apache-2.0 (cartões HF dos 4 usados no LEGACY) [L]; demais [NV] | listados com formatos onnxruntime/openvino/mnn/paddle [V: [model list](https://rapidai.github.io/RapidOCRDocs/latest/model_list/)]; vocabulários incluem A–Z latino e maiúsculas gregas (homóglifos) [L] | leves; CPU [L]; GPU [NV] | P2 sintético com detector compartilhado: ar 4,49%, ko 10,12%, ru 5,59%, hi 0,84% (macro 5,26%) contra 86,93% do PP-OCRv6 [L]; quadros reais n = 1: cirílico 22/33 homóglifos, Hangul 8/40 [L]; grego PP-OCRv5 89,28% de acurácia declarada pelo fornecedor [V2] |
| **PP-OCRv6 multilíngue** (50 idiomas; `japan`, `chinese_cht`) | Apache-2.0 [V2/L] | latim, CJK (Han 74,2% do bloco básico), kana; **sem** cirílico/árabe/hebraico/devanágari/Hangul [L] | idem §2 | japonês: CER fiel 37,7% por espaçamento de grade, "só glifos" 0,80% (medium, n = 1) [L] |
| Tesseract 5.5.3 `tessdata_best` por escrita (`heb`, `ell`, `ara`, `rus`, `hin`, `kor`…) | Apache-2.0 [L para por/eng; demais NV] | pacotes de escrita existem [V: [man page](https://www.mankier.com/1/tesseract)]; lista completa e qualidade [NV] | CPU | **único candidato local e permissivo encontrado para hebraico** [NV qualidade] |
| PaddleOCR-VL-1.6 | Apache-2.0 [V] | 1.0 declarava 109 idiomas [V2]; hebraico/grego no 1.6 [NV] | ver §2 | [NV] para estas escritas |
| Surya 2.5 / Chandra 2 | ver §2 (pesos restritos) | 90+ idiomas [V] | ver §2 | só referência |
| CRNN próprio (abordagem do LEGACY) | — | grego 3,84% / hebraico 11,5% em sintético; hebraico dependente de fonte (Courier New 51,3%) [L] | CPU, 6,9 MB por checkpoint [L] | **não copiar**; reimplementar só com dados autorizados e protocolo aprovado |

**Lacunas sem candidato verificado:** hebraico com niqqud, grego politônico, CJK vertical, escritas que exigem
shaping para dados sintéticos (árabe, índicas, tailandesa) [L]. Nenhum modelo PaddleOCR para hebraico foi
encontrado [V: busca negativa; NV como prova de inexistência].

**Técnicas sem treino a medir (do LEGACY, R-001 §4):** detector compartilhado + reconhecedor por escrita;
**decodificação restrita ao repertório da escrita** (máscara de logits — exige acesso às probabilidades por classe, que
o RapidOCR expõe ou não: [NV]); sinalização UTS #39 de tokens com escrita misturada; ordem lógica RTL (UAX #9).

### Shortlist — multiescrita
1. **M1** PP-OCRv6 det (compartilhado) + PP-OCRv5 rec por escrita (RapidOCR/ONNX), com e sem decodificação restrita.
2. **M2** Tesseract `tessdata_best` por escrita — controle independente; candidato principal para **hebraico**.
3. **M3** PaddleOCR-VL-1.6 como generalista (RTX 5060).
4. PP-OCRv6 multilíngue para CJK (já é o S1/S2).

---

## 4. ICR / HTR (manuscrito)

**Achado principal:** não encontrei **nenhum modelo HTR de português com pesos baixáveis e licença comercial
declarada**. Os modelos de português manuscrito encontrados estão hospedados no Transkribus (nuvem), sem licença de
pesos para uso local [V: [Transkribus Portuguese Handwriting M2](https://www.transkribus.org/models/transkribus-portuguese-handwriting-m2),
[AHP 19th–20th](https://www.transkribus.org/models/ahp-handwritten-portuguese-19th-20th-centuries)]. O LEGACY já
registrava bancos públicos de manuscrito bloqueados por licença [L]. **HTR é `BLOCKED_DATA` até existir corpus próprio
com cessão.**

| Candidato | Licença código / pesos | Cobertura | MX550 / CPU | Evidência / observação |
|---|---|---|---|---|
| PP-OCRv6 medium (sem treino) | Apache-2.0 | impresso; manuscrito [NV] | ver §2 | baseline obrigatória: o LEGACY planejava medir o PP-OCRv6 em manuscrito antes de qualquer outro [L] |
| PaddleOCR-VL-1.6 | Apache-2.0 [V] | manuscrito **não mencionado** no cartão [V] | ver §2 | [NV] |
| Qwen3.5 (0,8B/2B/4B, VLM) | Apache-2.0 [V: [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B)] | 201 idiomas e dialetos [V]; manuscrito [NV] | 4B ≈ 5 B parâmetros com encoder visual [V]; Q4 ≈ 2,5–3 GB [est.] → só RTX 5060 ou CPU lento | VLM generalista; risco de alucinação e de "corrigir" a ortografia original |
| Gemma 4 E2B / E4B (multimodal) | Apache-2.0 [V: [cartão E2B](https://huggingface.co/google/gemma-4-E2B-it)] | 140+ idiomas no pré-treino, 35+ prontos [V] | E2B ≈ 2,3 B efetivos / 5,1 B totais [V] | idem |
| TrOCR-base-handwritten | MIT (tag do cartão) [V: [cartão](https://huggingface.co/microsoft/trocr-base-handwritten)] | inglês; ajustado no **IAM** [V] | 0,3 B parâmetros [V] | IAM bloqueado por licença no projeto [L] → pesos herdam o risco; **só referência de pesquisa** |
| Kraken (framework) | Apache-2.0 [V: [kraken.re](https://kraken.re/5.2/index.html)] | modelos CATMuS: Medieval CC-BY-4.0 sem português [V: [Zenodo](https://zenodo.org/records/10066219)]; McCATMuS: 7 idiomas, sem português [V: [Zenodo](https://zenodo.org/records/13788177)] | CPU [NV] | útil como **framework de treino futuro** com dados próprios (exige autorização) |
| PyLaia (framework) | MIT [NV] | — | — | alternativa de treino [NV] |
| Chandra 2 | pesos restritos [V] | "excellent handwriting support" [V] | — | só referência de estado da arte |
| Transkribus | proprietário, nuvem | português 16th–20th c.; CER de validação própria 2,53% (AHP) e 8% (M2) [V] | — | **excluído** (não local); útil só como referência do que é alcançável |

### Shortlist — HTR (condicionada a corpus próprio pt-BR com cessão e partição por autor)
1. **H1** PP-OCRv6 medium — baseline sem treino.
2. **H2** PaddleOCR-VL-1.6.
3. **H3** um VLM generalista Apache-2.0: Qwen3.5-4B **ou** Gemma 4 E4B (RTX 5060), com teste de alucinação.
4. TrOCR-base-handwritten só como ponto de referência em inglês (não candidato a produção).
5. Fine-tuning (Kraken/PyLaia/PP-OCR) **somente** depois de H1–H3 medidos, com dados autorizados e protocolo aprovado.

---

## 5. OMR — atenção à ambiguidade do termo

No M0 do LEGACY, **OMR = Optical *Mark* Recognition** (bolhas, caixas de seleção, gabaritos)
(`L:\results\ampliacao_arquitetura_20261029\ESPECIFICACAO.md` §4). O usuário também mencionou **partituras**, que é
**Optical *Music* Recognition**. São subsistemas diferentes, com dados, métricas e licenças diferentes. Até decisão do
coordenador, o NEXT deve usar nomes distintos: **OMR-M (marcas)** e **OMR-P (partituras)**.

### 5.1 OMR-M — marcas, bolhas, caixas de seleção

| Candidato | Licença | Cobertura | Hardware | Evidência |
|---|---|---|---|---|
| **Implementação própria com OpenCV** (alinhamento ao gabarito + densidade de preenchimento por célula + morfologia) | OpenCV Apache-2.0 [L] | exige gabarito/modelo do formulário; classes preenchida/vazia/dupla/ambígua/rasura [L: especificação] | CPU, sem modelo | proposta do LEGACY, **não implementada** [L] |
| OMRChecker | **GPL-3.0** [V2: [repo](https://github.com/Udayraj123/OMRChecker)] | folhas OMR em qualquer ângulo/cor | CPU, OpenCV | autodeclarado: "quase 100%" em digitalizações boas, ~90% em fotos de celular [V2] — sem benchmark independente |
| Chandra 2 / VLMs | ver §2 | "reconstrói formulários, inclusive checkboxes" [V] | GPU | só referência (licença) |

**Shortlist OMR-M:** implementação própria OpenCV (P1) × OMRChecker como **régua externa de medição** (não integrar:
copyleft). Métricas: precisão/recall/F1 por célula e matriz de confusão (ver protocolo).

### 5.2 OMR-P — partituras (Optical Music Recognition)

| Candidato | Licença | Entrada / saída | Hardware / integração | Evidência |
|---|---|---|---|---|
| Audiveris 5.10.2 | **AGPL-3.0** [V2: [Wikipedia](https://en.wikipedia.org/wiki/Audiveris)] | digitalizações → MusicXML [NV detalhes] | Java 21+ [V2] (processo separado) | maduro [V2]; precisão [NV] |
| homr | **AGPL-3.0** [V: [repo](https://github.com/liebharc/homr)] | fotos de câmera e PDF → MusicXML [V] | Python 3.11/3.12; CPU ok; CUDA/ROCm opcional [V] | nenhuma métrica quantitativa no README [V] |
| oemer | MIT [V: [repo](https://github.com/BreezeWhite/oemer)] | fotos/digitalizações → MusicXML [V] | ONNX Runtime [V]; "3~5 min com GPU" por página [V] | sem métricas [V]; última versão citada v0.1.7 (2023) → manutenção duvidosa [V]; licenças dos dados de treino (CvcMuscima, DeepScores) [NV] |
| Sheet Music Transformer e afins | [NV] | — | — | não pesquisado a fundo |

**Shortlist OMR-P:** homr, Audiveris, oemer — benchmark só depois da **decisão de licença AGPL** pelo titular
(integração em produto distribuído tem obrigações de copyleft de rede). Métrica a definir (taxa de erro de símbolos /
distância de edição sobre a codificação musical) — **[NV]**, não há métrica estabelecida no projeto.

---

## 6. Reconhecimento matemático

| Candidato | Licença código / pesos | Cobertura | Hardware | Evidência |
|---|---|---|---|---|
| **PP-FormulaNet_plus** (S/M/L) | Apache-2.0 [V: [AI Studio](https://aistudio.baidu.com/modelsdetail/31856)] | L com fórmulas chinesas; máx. 2.560 tokens no L [V2] | Paddle; ONNX [NV] | PP-FormulaNet-L ~6% acima do UniMERNet segundo o artigo [V: [arXiv 2503.18382](https://arxiv.org/abs/2503.18382v1)]; pipeline PaddleOCR declara suporte a manuscrito [V2] |
| UniMERNet (tiny/small/base) | código Apache-2.0; **pesos não declarados** [V: [repo](https://github.com/opendatalab/UniMERNet)] | impresso, complexo, manuscrito (subconjuntos SPE/CPE/SCE/HWE) [V] | downloads 441 MB / 773 MB / 1,3 GB [V] | métricas só em gráfico [V] — licença dos pesos bloqueia até esclarecer |
| TexTeller 3.0 | Apache-2.0 [V: [repo](https://github.com/OleehyO/TexTeller)] | 80 M pares imagem-fórmula; manuscrito declarado no changelog mas ainda "a fazer" no plano [V] | opção ONNX Runtime [V]; CPU [NV] | sem números no README [V] |
| pix2tex / LaTeX-OCR | MIT [V: [repo](https://github.com/lukas-blecher/LaTeX-OCR)] | impresso; manuscrito "meio feito" [V] | PyTorch | BLEU 0,88, distância normalizada 0,10, acurácia de token 0,60 (autodeclarado) [V] — linha de base antiga |
| PaddleOCR-VL-1.6 | Apache-2.0 [V] | fórmulas dentro da página [V] | ver §2 | [NV] |
| Nougat | código MIT, pesos CC-BY-NC [NV] | — | — | **excluído** se a licença NC se confirmar |

**Shortlist — matemática:** PP-FormulaNet_plus-S e -M, TexTeller 3.0, pix2tex (baseline), PaddleOCR-VL-1.6;
UniMERNet só se a licença dos pesos for confirmada. Métricas no protocolo (§ matemática).

---

## 7. Identificação de idioma (texto)

| Candidato | Licença | Cobertura | Recursos | Evidência / observação |
|---|---|---|---|---|
| Baseline atual do NEXT (`function-words/1`) | própria | 6 idiomas latinos | desprezível | controle obrigatório |
| **lingua-py 2.2.0** | Apache-2.0 [V: [repo](https://github.com/pemistahl/lingua-py)] | 75 idiomas; detecção de vários idiomas no mesmo texto (experimental) [V] | Rust compilado; "algumas dezenas de MB" com todos os modelos [V] | comparativos só em gráficos do autor [V] |
| **GlotLID v3** | Apache-2.0 "plus notices" [V: [cartão](https://huggingface.co/cis-lmu/glotlid)] | 2.102 rótulos **com escrita** (ISO 639-3 + script) [V] | arquivo de 1,69 GB (v4 alfa: 783 MB) [V] → pesado para 16 GB? [NV] | fastText [V] |
| fastText `lid.176` | pesos CC-BY-SA-3.0 [NV] | 176 idiomas [NV] | pequeno [NV] | share-alike nos pesos: decisão jurídica |
| CLD3 (`gcld3`) | Apache-2.0 [NV] | ~100 idiomas [NV] | build no Windows difícil [NV] | baixa prioridade |

Distinção pt-BR × pt-PT: nenhum candidato verificado a faz de forma confiável [NV].

**Shortlist — idioma:** lingua-py 2.2.0, GlotLID v3, fastText lid.176 (condicionado à licença), baseline atual.

---

## 8. Identificação de escrita (visual e textual)

| Tipo | Candidato | Licença | Observação |
|---|---|---|---|
| Textual | Propriedade Unicode `Script`/`Script_Extensions` (UAX #24) via módulo `regex` ou `fontTools.unicodedata` | [NV] | determinística; o LEGACY usou aproximação por bloco (declarada) [L] |
| Textual | Detecção de escrita misturada e confusáveis (UTS #39) | dados Unicode [NV] | acharia "Мosсоw" e "rерort.pdf" (cirílico disfarçado) [L: proposta, taxa de acerto não medida] |
| Textual | GlotLID v3 (rótulos idioma+escrita) | Apache-2.0 [V] | ver §7 |
| Visual | Tesseract OSD (`--psm 0`, `osd.traineddata`) | Apache-2.0 [NV] | existe [V: [man page](https://www.mankier.com/1/tesseract)]; lista de escritas e acurácia [NV] |
| Visual | "N reconhecedores por linha + escolha por confiança/consistência" | técnica | o LEGACY implementou com no máximo 2 candidatos [L]; custo ≈ detecção + N × reconhecimento [L] |
| Visual | PaddleOCR-VL-1.6 / VLM generalista | Apache-2.0 [V] | identifica escrita como efeito colateral da transcrição [NV] |

Não encontrei classificador visual de escrita **pré-treinado, aberto e mantido** (2025–2026) [V: busca negativa].
Lição do LEGACY: identificar a escrita **por caractere de saída** não é confiável em letras isoladas (Т e T têm o
mesmo desenho); decidir por linha ou parágrafo com várias letras [L].

**Shortlist — escrita:** textual = UAX #24 + UTS #39 (implementação própria) e GlotLID; visual = Tesseract OSD e
"N reconhecedores + escolha" (M1 da §3).

---

## 9. TTS local em português

| Candidato | Licença código / pesos | pt-BR | Hardware | Observação |
|---|---|---|---|---|
| **Windows SAPI 5 / OneCore** (voz Microsoft Maria pt-BR) | parte do Windows | sim [L] | CPU, sem dependência | LEGACY implementou; áudio **não validado por humano** [L]; vozes "naturais" do Narrador via API [NV] |
| **Piper** — vozes `pt_BR` `faber`, `cadu`, `edresson`, `jeff` | runtime original MIT, **arquivado** em 2025-10-06; continuação `piper1-gpl` em **GPL-3.0** [V2: [rhasspy/piper](https://github.com/rhasspy/piper)] | faber: CC0, dados OHF-Voice [V: [cartão](https://huggingface.co/rhasspy/piper-voices/raw/main/pt/pt_BR/faber/medium/MODEL_CARD)]; cadu: CC0, **ajustado a partir da voz inglesa "lessac"** [V: [cartão](https://huggingface.co/rhasspy/piper-voices/raw/main/pt/pt_BR/cadu/medium/MODEL_CARD)] (termos do dataset lessac [NV]); edresson: CC-BY-4.0, TTS-Portuguese-Corpus [V: [cartão](https://huggingface.co/rhasspy/piper-voices/raw/main/pt/pt_BR/edresson/low/MODEL_CARD)]; jeff [NV] | CPU [NV desempenho] | executar via **sherpa-onnx** (Apache-2.0 [V: [repo](https://github.com/k2-fsa/sherpa-onnx)]) evita o runtime GPL; fonemização por espeak-ng (GPL-3.0) [NV] |
| **Kokoro-82M v1.0** | Apache-2.0 (pesos) [V: [cartão](https://huggingface.co/hexgrad/Kokoro-82M)] | 3 vozes pt-BR (`pf_dora`, `pm_alex`, `pm_santa`), G2P via `misaki` + fallback espeak-ng `pt-br`; "suporte a não inglês pode ser fraco" [V: [VOICES.md](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md)] | 82 M parâmetros [V]; CPU [NV] | dados de treino incluem **áudio sintético de TTS fechados de grandes provedores** [V] → risco de termos de uso [NV] |
| Chatterbox Multilingual V3 (Resemble AI) | código MIT; licença dos pesos **não declarada à parte** [V: [repo](https://github.com/resemble-ai/chatterbox)] | `pt` multilíngue + ajuste dedicado `pt-br` [V] | 500 M parâmetros; CPU listada [V] | **marca d'água neural (Perth) em todo áudio gerado** [V] — decisão de produto |
| XTTS-v2 (Coqui) | Coqui Public Model License [V: [cartão](https://huggingface.co/coqui/XTTS-v2)] | pt [V] | GPU [NV] | CPML restringe uso comercial [NV]; Coqui encerrou atividades [V2] → **excluído** |
| F5-TTS | código MIT; pesos CC-BY-NC (dados Emilia) [V2] | [NV] | GPU | **excluído** |

**Shortlist — TTS pt-BR:** SAPI/OneCore (baseline), Piper `faber` e `edresson` via sherpa-onnx, Kokoro-82M
(condicionado à revisão dos termos dos dados), Chatterbox `pt-br` (RTX 5060; decidir marca d'água). Avaliação:
inteligibilidade por ASR + escuta humana (protocolo §TTS).

---

## 10. Tradução local

| Candidato | Licença código / pesos | Cobertura | Hardware | Evidência |
|---|---|---|---|---|
| **OPUS-MT `opus-mt-tc-big-en-pt`** (Helsinki-NLP) | pesos CC-BY-4.0 [V: [cartão](https://huggingface.co/Helsinki-NLP/opus-mt-tc-big-en-pt)] | en→pt; rótulos `>>por<<` e `>>pob<<` (variante pt-BR não definida no cartão) [V] | 0,2 B parâmetros [V]; CPU via CTranslate2 [NV] | FLORES-101 devtest: chrF 0,717, BLEU 50,4; Tatoeba: chrF 0,693, BLEU 49,6 [V] |
| **Argos Translate** | código MIT ou CC0 [V: [repo](https://github.com/argosopentech/argos-translate)]; licença dos pacotes de modelo **[NV]** | pivô via inglês quando não há par direto [V] | CTranslate2; GPU opcional [V] | [NV] |
| **MADLAD-400-3B-MT** | Apache-2.0 [V: [cartão](https://huggingface.co/google/madlad400-3b-mt)] | 419 idiomas listados; só 204 avaliados; "não avaliado para produção" [V] | 3 B parâmetros [V] → CPU lento [NV]; Q8 ≈ 3 GB [est.] | [V] advertências do próprio cartão |
| TranslateGemma 4B/12B/27B | Gemma Terms of Use [V2: [InfoQ](https://infoq.com/news/2026/01/google-translategemma-models)] | 55 idiomas; português [NV] | 4B em CPU/RTX [NV] | jan/2026 [V2]; termos próprios → revisão jurídica |
| NLLB-200 (600M distilled) | **CC-BY-NC-4.0**; "não destinado a tradução de documentos" [V: [cartão](https://huggingface.co/facebook/nllb-200-distilled-600M)] | 200 idiomas | — | **excluído** |
| LLM generalista (Qwen3.5-4B, Gemma 4 E4B) | Apache-2.0 [V] | ver §11 | ver §11 | [NV] em tradução pt-BR |

**Shortlist — tradução:** OPUS-MT (CTranslate2), Argos (só se a licença de cada pacote for confirmada),
MADLAD-400-3B, Qwen3.5-4B e Gemma 4 E4B como tradutores via LLM. Métricas no protocolo (chrF/COMET + revisão humana).

---

## 11. LLM local de pós-processamento

| Candidato | Licença | Idiomas | Tamanho; MX550 | Observação |
|---|---|---|---|---|
| **Qwen3.5** 0,8B / 2B / 4B | Apache-2.0 [V: 4B] | 201 idiomas e dialetos [V] | tamanhos 0,8/2/4/9 B [V2]; 4B ≈ 5 B com visão [V]; Q4 de 0,8B e 2B cabem em 2 GB [est.]; 4B Q4 não cabe inteiro [est.] | também é VLM (útil em §4) [V]; fev/2026 [V] |
| **Gemma 4** E2B / E4B | Apache-2.0 [V: cartão E2B] (troca da licença Gemma anterior [V2]) | 140+ pré-treino, 35+ prontos [V] | E2B 2,3 B efetivos / 5,1 B totais [V] | texto, imagem e áudio [V] |
| Phi-4-mini-instruct | MIT [V: [cartão](https://huggingface.co/microsoft/Phi-4-mini-instruct)] | português listado [V] | 3,8 B [V]; Q4 ≈ 2–2,5 GB [est.] | 128K de contexto [V] |
| Llama 3.2 1B/3B | Llama Community License [NV] | português oficial [V2] | — | licença com política de uso e atribuição → revisar |
| Modelos de português (Tucano, Gervásio, etc.) | [NV] | pt | [NV] | avaliar via [Open PT LLM Leaderboard](https://huggingface.co/spaces/eduagarcia/open_pt_llm_leaderboard) [NV atualidade] |

**Regra de uso (do LEGACY e da prioridade de fidelidade):** o LLM **não** substitui texto do OCR em silêncio.
Ele só pode propor correções marcadas, cada uma ligada a evidência (caractere de baixa confiança, alternativa top-2
do reconhecedor). O protocolo mede **taxa de dano** (edições introduzidas em trechos que estavam corretos), não só
ganho de CER.

**Shortlist — LLM:** Qwen3.5-2B e -4B, Gemma 4 E2B/E4B, Phi-4-mini, todos em GGUF Q4 via llama.cpp; controle
obrigatório = pós-processamento determinístico atual, sem LLM.

---

## 12. Resumo da shortlist para benchmark (não é promoção)

| Subsistema | Shortlist | Fora (motivo) |
|---|---|---|
| OCR impresso pt-BR | RapidOCR+PP-OCRv6 small (provisório); PP-OCRv6 medium; Tesseract 5.5.3 `por`; PaddleOCR-VL-1.6; controle de paridade ONNX × Paddle | EasyOCR (pesos sem licença); Surya/Chandra (pesos restritos) |
| Multiescrita | PP-OCRv6 det + PP-OCRv5 rec por escrita (± decodificação restrita); Tesseract por escrita (hebraico); PaddleOCR-VL-1.6 | — |
| HTR | PP-OCRv6 medium; PaddleOCR-VL-1.6; Qwen3.5-4B ou Gemma 4 E4B; TrOCR só como referência | Transkribus (nuvem); bancos públicos (licença) — **bloqueado por dados próprios** |
| OMR-M (marcas) | OpenCV próprio; OMRChecker como régua externa | integração do OMRChecker (GPL-3.0) |
| OMR-P (partituras) | homr; Audiveris; oemer — após decisão AGPL | — |
| Matemática | PP-FormulaNet_plus S/M; TexTeller 3.0; pix2tex; PaddleOCR-VL-1.6; UniMERNet se pesos licenciados | Nougat (NC, a confirmar) |
| Idioma | lingua-py; GlotLID v3; fastText lid.176 (licença); baseline atual | — |
| Escrita | UAX #24 + UTS #39; GlotLID; Tesseract OSD; N reconhecedores + escolha | — |
| TTS pt-BR | SAPI/OneCore; Piper faber/edresson via sherpa-onnx; Kokoro-82M; Chatterbox pt-br | XTTS-v2 (CPML); F5-TTS (NC) |
| Tradução | OPUS-MT; Argos (licença dos pacotes); MADLAD-400-3B; Qwen3.5-4B / Gemma 4 E4B | NLLB-200 (NC) |
| LLM pós-processamento | Qwen3.5-2B/4B; Gemma 4 E2B/E4B; Phi-4-mini; controle sem LLM | — |

## 13. Pendências que bloqueiam a execução do benchmark

1. **Corpus real pt-BR autorizado** com GT duplo (R-001 §5, lição 1). Sem ele, todo resultado é só triagem.
2. Decisões jurídicas: procedência dos dados de treino do PP-OCR (risco A17 do LEGACY), share-alike do fastText,
   termos de dados do Kokoro e do "lessac", AGPL para partituras, termos da TranslateGemma.
3. Autorização de download de pesos e criação do venv do LAB (esta tarefa não instalou nada).
4. Verificar na fonte primária tudo que está **[V2]** ou **[NV]** antes de qualquer decisão.
