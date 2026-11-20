# Protocolo de benchmark do LAB — `lnx-bench-1`

- **Versão:** `lnx-bench-1` (rascunho para aprovação do coordenador e do Agente 4)
- **Data:** 2026-10-31
- **Autor:** Agente 3 — Pesquisa e Reconhecimento
- **Base:** lições do projeto anterior (`docs/research/R-001-licoes-do-legado.md`) e candidatos
  (`docs/research/R-002-candidatos-motores.md`). Nenhum código do LEGACY é reutilizado.

Mudar qualquer definição deste documento exige **nova versão** do protocolo (`lnx-bench-2`, …). Resultados obtidos
com versões diferentes de métrica, normalização ou manifest **não se comparam** sem nova pontuação das mesmas saídas.

Valores marcados **(proposta)** são limiares de política que precisam ser confirmados pelo coordenador antes da
primeira medição oficial. Depois de confirmados, ficam congelados nesta versão.

---

## 1. Princípios

1. **Fidelidade ao original é o objetivo primário.** Latência e recursos são restrições, não o critério principal.
2. **Nenhum número sem proveniência:** todo resultado cita conjunto de dados (manifest + hash), condições, comando,
   versão do código, versão dos pesos e versão deste protocolo.
3. **Dados reais autorizados decidem; sintéticos só fazem triagem e regressão.** Resultado sintético nunca é
   apresentado como validação.
4. **O teste é selado.** Toda escolha (motor, parâmetro, limiar, pré-processamento, prompt) usa só DEV e VAL.
5. **Sinalizar, não corrigir:** nenhuma etapa automática pode trocar caracteres sem evidência visual; o benchmark
   mede o dano de cada etapa de correção.
6. **Rodadas nunca sobrescrevem rodadas.** Uma rodada inválida é marcada `INVALIDO.md` e preservada.

---

## 2. Métricas de texto (OCR, ICR/HTR, matemática em texto)

### 2.1 Alinhamento
- Distância de Levenshtein com custo unitário para substituição (S), remoção (D) e inserção (I), calculada com
  backtrace. O total de edições é único; a divisão em S/D/I é a de **um** alinhamento ótimo, com regra de desempate
  determinística e documentada.
- Unidade principal: **ponto de código Unicode** após a normalização da §3.
- Unidade secundária: **grafema estendido** (UAX #29). Obrigatória em escritas com marcas combinantes
  (devanágari, árabe com harakat, hebraico com niqqud, vietnamita).
- A implementação é uma só, versionada (`metric_version`), com testes contra uma implementação ingênua em pares
  aleatórios e em casos-limite (vazio, só espaços, RTL, combinantes).

### 2.2 CER — Character Error Rate
```
CER_item  = (S + D + I) / N_ref           (N_ref = nº de unidades da referência normalizada)
CER_micro = Σ_itens (S + D + I) / Σ_itens N_ref     ← número oficial
CER_macro = média simples de CER_item               ← secundária; nunca chamada de "global"
```
- `N_ref = 0` → CER **indefinido** (`null` + motivo). Caracteres que o motor emitiu em itens sem referência são
  contados à parte: `hyp_chars_on_empty_reference` (indicador de alucinação, §8).
- O CER é publicado **cru** (pode passar de 100%). É proibido publicar "acurácia" como título. Se for necessário,
  escrever literalmente `1 − CER` e dizer que não é probabilidade de acerto.

### 2.3 WER — Word Error Rate
```
WER_micro = Σ (S_w + D_w + I_w) / Σ N_palavras_ref
```
- Palavras = tokens separados por espaço em branco **depois** da normalização da §3 (pontuação fica colada ao
  token; isso é intencional: pontuação errada é erro de fidelidade).
- **WER = N/A** para escritas sem separação de palavras por espaço (Han, kana, tailandês, laosiano, khmer,
  birmanês) e para quadros de letras isoladas, tabelas de símbolos e fórmulas. Nesses casos só CER.
- Secundária opcional: WER com pontuação separada em tokens próprios (rotulada como tal).

### 2.4 Exact Match (EM)
- `EM_item = 1` se a referência normalizada == hipótese normalizada (comparação de strings exata, mesma
  normalização da §3); senão `0`. Item com `N_ref = 0`: EM = 1 se a hipótese também for vazia.
- Publicado como proporção com `n` e IC (§6), por item (página/região) e, quando houver GT por linha, por linha.

### 2.5 Agregados obrigatórios
| Agregado | Definição | Papel |
|---|---|---|
| `all_inputs` | todo item do manifest; falha, rejeição ou timeout = hipótese vazia (todas as edições contam) | **oficial** |
| `successful` | só itens com status `ok` | secundário, sempre ao lado das contagens por status |
| por estrato | idioma, escrita, tipo de documento, condição de captura, classe de dificuldade | obrigatório para os estratos pré-registrados |

Proibido remover itens do denominador por tamanho, formato ou falha (o projeto anterior teve um "ganho" que era só
fim de viés de seleção — R-001 D22).

### 2.6 Classes críticas de caractere
Recall por classe (`lidos iguais / ocorrências na referência`) e matriz de confusão para: `O/0/o`, `I/l/1/|`, `S/5`,
`B/8`, hífen/traço/menos (`- ‐ – — −`), vírgula/ponto, aspas (`' " ‘ ’ “ ”`), diacríticos do português
(`á à â ã é ê í ó ô õ ú ç` e maiúsculas), `º ª °`, `R$`, `§`, símbolos matemáticos (`≤ ≥ ≠ ≈ ± × ÷ √ π`), e — por
escrita — homóglifos entre escritas (`А/A`, `Ο/O`, `Δ/∆`, `Т/T`, `ㅇ/o`, `०/0`).

### 2.7 Piso de charset (antes de rodar)
Para cada motor e conjunto: CER mínimo impossível de remover porque o vocabulário do reconhecedor não contém
caracteres da referência. Publicado ao lado do CER. Um motor cujo piso no estrato primário seja maior que o CER da
produção é eliminado sem rodar.

---

## 3. Normalização

Toda normalização é aplicada **igualmente** à referência e à hipótese, é versionada (`norm_version`) e a hipótese
**crua** do motor é sempre guardada antes de qualquer normalização.

### 3.1 Modos
| Modo | O que faz | Papel |
|---|---|---|
| `fiel` | NFC; remove BOM (U+FEFF) no início; remove controles bidi invisíveis (U+200E, U+200F, U+061C, U+202A–U+202E, U+2066–U+2069) e conta-os à parte; toda sequência de espaço em branco Unicode (inclui `\n`, `\t`, NBSP U+00A0, U+2007, U+202F) → um espaço U+0020; pontas aparadas | **principal** |
| `estrito` | NFC; CRLF/CR → LF; pontas aparadas; espaços e quebras **contam** | secundário (layout de linhas) |
| `diagnostico-*` | ex.: casefold, sem diacríticos, só alfanuméricos, tabela de equivalências tipográficas | só diagnóstico; **nunca** substitui o principal nem entra em critério de promoção |

### 3.2 Permitido no modo principal (lista fechada)
- NFC (composição canônica). Não altera identidade de caractere.
- Colapso de espaço em branco e aparo das pontas (decisão de layout, não de leitura).
- Remoção de BOM e de controles bidi **invisíveis** (formatação, não conteúdo), com contagem separada.
- Conversão de ordem **visual → lógica** em RTL **somente** quando o motor declara que emite ordem visual, por função
  testada (UAX #9), aplicada à saída inteira do motor e registrada na rodada.

### 3.3 Proibido no modo principal (e em qualquer critério de promoção)
1. **Mapear caracteres semelhantes entre alfabetos ou blocos**: cirílico ↔ latino (`А→A`, `с→c`, `р→p`), grego ↔
   latino (`Ο→O`, `Α→A`, `ν→v`), grego ↔ símbolos (`Δ U+0394 ↔ ∆ U+2206`, `µ U+00B5 ↔ μ U+03BC`, `Ω ↔ Ω U+2126`),
   jamo ↔ latino/dígito (`ㅇ→o`, `ㄱ→7`), dígitos devanágari/árabe-índicos ↔ ASCII (`०→0`, `٣→3`), letras ↔ dígitos
   (`O↔0`, `l↔1`). Homóglifo trocado é **erro de identidade** e deve aparecer como erro.
2. NFKC/NFKD sobre o texto inteiro (destrói `ª º ²`, ligaduras, larguras; altera identidade).
3. Casefold, remoção de acentos/diacríticos, transliteração, redução a ASCII.
4. Mapear aspas tipográficas para retas, travessão/meia-risca/sinal de menos para hífen, `·` para `.`, reticências
   `…` para `...`.
5. Remover pontuação, símbolos, dígitos ou marcas combinantes; remover ZWJ (U+200D) ou ZWNJ (U+200C) — têm valor
   ortográfico em árabe, persa e escritas índicas.
6. Corrigir ortografia, "modernizar" grafia ou expandir abreviações na referência ou na hipótese.
7. Inverter strings de RTL para "acertar" o resultado (fora da regra 3.2, que é declarada e prévia).
8. Editar a referência para coincidir com a saída de qualquer motor. Defeitos de referência só se corrigem por
   **errata versionada** (§5.5), decidida por inspeção visual, sem olhar saídas de OCR.

### 3.4 Casos tipográficos
- Ligaduras de compatibilidade (`ﬁ U+FB01`): a referência transcreve as letras (`fi`); se o motor emitir `ﬁ`, conta
  como erro no modo principal (o texto resultante quebra busca e cópia). A métrica `diagnostico-tipografico` pode
  aplicar uma tabela de equivalências publicada.
- Hifenização de fim de linha: a referência transcreve o que está na imagem (`pala-` + quebra + `vra`). Reconstruir
  a palavra é tarefa de pós-processamento, avaliada separadamente.
- Sobrescrito/subscrito: transcrito com os caracteres Unicode próprios quando existirem (`²`, `₂`); fórmulas vão
  para a métrica de matemática (§7.3).

---

## 4. Requisitos de dados

### 4.1 Admissibilidade
Um item só entra em conjunto **oficial** com os 10 requisitos (adaptados da ferramenta de corpus do projeto
anterior, R-001 §4 item 13):
1. procedência registrada (quem produziu, quando, como);
2. **licença ou cessão** que permita uso em avaliação (e, separadamente, em treino, se for o caso), com o documento
   de cessão identificado por SHA-256;
3. registro de captura (dispositivo, resolução/dpi, condição: digitalização, foto frontal, foto inclinada, sombra,
   baixa luz, captura de tela);
4. metadados técnicos (dimensões, formato, páginas);
5. inspeção visual registrada (`PASSED`/`REJECTED` com código de motivo);
6. ground truth revisado (§4.3);
7. revisor competente na escrita;
8. escrita, idioma e direção anotados manualmente (por bloco quando misto);
9. integridade: SHA-256 do original, da derivada sanitizada e da transcrição;
10. partição atribuída antes da primeira rodada (§5).

Proibidos em conjunto oficial: imagens de licença desconhecida (ex.: bancos de imagem com marca d'água), conjuntos
públicos não comerciais ou bloqueados (IAM, Bentham, LION, BRESSAY, RIMES, CVL, iForal, GNHK, HHD, KHATT, HKR,
IIIT-HW-Dev — R-001 §3), e qualquer documento com dado pessoal sem consentimento.

### 4.2 Privacidade
- Original imutável em área restrita **fora do OneDrive**; derivada reconstruída só dos pixels (sem EXIF/GPS).
- Pseudônimos para quem capturou e revisou; nenhuma identificação no repositório.
- Texto com dado pessoal é mascarado **na imagem e na referência** antes de entrar no conjunto, ou o item é excluído.

### 4.3 Ground truth
- **Transcrição diplomática**: o que está visível, incluindo erros, grafia antiga, abreviações, hifenização e
  pontuação do original; ordem lógica de leitura; nada completado por suposição.
- Ilegível: marcador reservado `⟦?⟧` (U+27E6 … U+27E7) por trecho. Até existir um método aprovado de alinhamento
  parcial, itens que contêm o marcador ficam **fora** do CER/WER/EM oficiais e são relatados à parte, com contagem
  (o marcador nunca aparece em saída de motor, e nenhum motor é premiado ou penalizado por adivinhar o trecho).
- **Dupla transcrição independente** por duas pessoas (pelo menos uma fluente na escrita), conciliação registrada
  como diff, terceira pessoa decide divergências.
- **Proibido pré-preencher o GT com saída de OCR ou de LLM** nos conjuntos VAL e TEST. (No projeto anterior, uma
  referência hebraica aparentava ter sido copiada do OCR — R-001 D16.) Em DEV, pré-preenchimento só se marcado e
  integralmente revisado.
- Estados do GT: `PENDING` → `PROVIDED_UNCONFIRMED` → `CONFIRMED` | `CONTESTED` | `REJECTED`. Só `CONFIRMED` entra
  em métrica oficial.
- GT estrutural (quando o estrato exigir): blocos com tipo (título, parágrafo, lista, tabela, célula, cabeçalho,
  rodapé, legenda), ordem de leitura e caixas.

### 4.4 Sintéticos
- Permitidos para: testes do harness, piso de charset, regressão byte a byte, triagem de candidatos, estresse de
  glifos.
- Sempre em seção separada do relatório e rotulados `SINTÉTICO`. Fontes usadas para **treino** precisam de licença
  OFL/Apache/equivalente; fontes do sistema só para renderizar avaliação.

---

## 5. Partições sem vazamento

### 5.1 Unidade de partição
| Tipo de dado | Unidade indivisível |
|---|---|
| documento impresso (todas as páginas e todas as capturas do mesmo documento físico) | **documento** |
| manuscrito | **autor (mão)** — nenhum autor em duas partições |
| sintético renderizado | **família tipográfica** e **texto-fonte** |
| formulário OMR-M | **modelo de formulário** e **pessoa que preencheu** |
| partitura | **obra/edição** |
| texto para idioma/tradução | **documento-fonte** |

### 5.2 Partições
| Partição | Uso | Proporção indicativa (proposta) |
|---|---|---|
| `DEV` | depurar harness, explorar, ajustar parâmetros | ~20% |
| `VAL` | escolher motor, parâmetro, limiar, prompt; comparar candidatos | ~40% |
| `TEST` | **confirmação única** do finalista contra a produção | ~40% |
| `RESERVA` (opcional) | tipos documentais ou condições nunca vistos, para medir generalização | à parte |

Estratificação por escrita, tipo documental e condição de captura. A atribuição é feita **uma vez**, por sorteio com
semente registrada (ou `sha256("lnx-split-1:" + doc_id)`), antes de qualquer rodada, e fica no manifest congelado.

### 5.3 Detecção de vazamento (automática, bloqueante)
1. SHA-256 idêntico em partições diferentes.
2. Quase-duplicatas de imagem (hash perceptual; limiar fixado na v1 do harness) entre partições.
3. Quase-duplicatas de texto (sobreposição de n-gramas da referência acima de limiar) entre partições — pega o
   mesmo texto em capturas ou edições diferentes.
4. Mesmo `doc_id`, autor, modelo de formulário ou família tipográfica em duas partições.
Qualquer achado invalida a partição até correção.

### 5.4 Selo do TEST
- O manifest do TEST tem SHA-256 publicado; o harness recusa rodar o TEST sem `--final-confirmation`.
- Uma execução por configuração finalista, registrada em `run_meta.json`; nova execução exige justificativa escrita.
- Nenhum limiar, prompt ou parâmetro é alterado depois de ver o TEST. Se for alterado, o TEST "queimado" vira VAL e
  é preciso um TEST novo.

### 5.5 Errata
Defeitos de referência são corrigidos em arquivo de errata versionado que guarda o SHA-256 da referência original;
o gerador do manifest recusa aplicar se o original mudar. O manifest sem errata é preservado.

---

## 6. Tamanho de amostra e intervalos de confiança

### 6.1 Intervalos
- **Bootstrap por agrupamento** (*cluster bootstrap*): reamostrar **documentos** (ou autores, no HTR) com reposição,
  recalculando `Σ edições / Σ N_ref` em cada réplica. Linhas da mesma página não são independentes; reamostrar
  linhas subestima o IC.
- Percentil 95%; **B = 10.000** réplicas em resultado oficial, 2.000 permitidas em exploração; semente fixa
  registrada.
- Comparações: **bootstrap pareado** nos mesmos documentos para `Δ = candidato − referência`; publicar IC do Δ,
  p aproximado e contagem de documentos melhores/iguais/piores.
- Várias comparações na mesma família pré-registrada: correção de **Holm–Bonferroni** (α = 0,05).
- EM: IC por bootstrap de documentos (ou Wilson, se itens independentes).

### 6.2 Mínimos (proposta; são pisos, não metas)
| Uso | Mínimo |
|---|---|
| Publicar número de um estrato | ≥ 30 documentos **e** ≥ 5.000 caracteres de referência; abaixo disso: "n insuficiente" |
| Status `EXPERIMENTAL_VALIDADO` de uma escrita | ≥ 30 linhas de ≥ 5 documentos reais (critério herdado do projeto anterior) |
| Promoção — OCR impresso pt-BR (estrato primário) | TEST com ≥ 100 documentos e ≥ 50.000 caracteres; cada estrato prioritário ≥ 30 documentos |
| Promoção — rota de outra escrita | ≥ 20 documentos e ≥ 300 linhas reais por escrita no TEST |
| Promoção — HTR | ≥ 30 autores no TEST, disjuntos de DEV/VAL |
| Promoção — OMR-M | ≥ 50 formulários preenchidos e ≥ 2.000 células, com marcas duplas, rasuras e vazias representadas |
| Precisão exigida | meia-largura do IC 95% do Δ CER ≤ 0,5 p.p. no estrato primário; se não for atingida → **INCONCLUSIVO** e aumenta-se n |

O tamanho efetivo necessário depende da variância entre documentos, que ainda não conhecemos. Depois do piloto em
DEV, recalcular os mínimos por simulação bootstrap e registrar o cálculo numa nova versão deste protocolo.

---

## 7. Métricas por subsistema (além de CER/WER/EM)

### 7.1 Layout e ordem de leitura
- Ordem: inversões de Kendall entre blocos (e entre palavras em RTL), normalizadas pelo nº de pares.
- Estrutura: precisão/recall de blocos por tipo (IoU ≥ limiar fixado), fidelidade de tabela (célula íntegra, linha
  íntegra).
- Separação de colunas: proporção de linhas intercaladas entre colunas.

### 7.2 OMR-M (marcas) — nunca convertido em texto
- Por célula: classes `preenchida`, `vazia`, `dupla`, `ambígua`, `rasura`; precisão, recall e F1 por classe; matriz
  de confusão; taxa de "ambígua" encaminhada para revisão humana.
- Por questão: acerto da resposta final; taxa de rejeição.

### 7.3 Matemática
- CER sobre a sequência LaTeX **tokenizada** (após normalização sintática declarada: espaços, chaves redundantes),
  EM de sequência, e uma métrica baseada em renderização (comparação de imagem renderizada ou de árvore MathML) —
  a escolha final é **[pendente]** e entra numa versão futura do protocolo.

### 7.4 OMR-P (partituras)
- **[pendente]**: métrica de erro de símbolos sobre codificação musical normalizada (MusicXML → representação
  canônica). Não há métrica aprovada; nenhum número de partitura é oficial até esta seção ser definida.

### 7.5 Identificação de idioma e de escrita
- Acurácia e F1 macro por classe; matriz de confusão; resultados por **faixa de comprimento** (1–2 palavras,
  3–10, 11–50, > 50) e por linha mista.
- Taxa de "indeterminado" (abstenção) e acurácia condicionada à não abstenção.
- Escrita visual: unidade = linha; homóglifos entre escritas como classe de erro específica.

### 7.6 Tradução
- chrF++ e COMET (modelo de avaliação com licença verificada) em pares com referência humana; revisão humana
  cega em amostra estratificada (adequação, fluência, erros de número/nome/data).
- Termos e números: taxa de preservação exata de números, datas, valores (`R$`), nomes próprios.

### 7.7 TTS
- Inteligibilidade: CER/WER da transcrição do áudio sintetizado por um ASR local fixo e versionado, contra o texto
  de entrada; estratos com números, datas, siglas, `R$`, abreviações, palavras estrangeiras.
- Escuta humana (MOS em escala de 5 pontos, ≥ 3 ouvintes, amostras cegas).
- Fator de tempo real (segundos de síntese / segundos de áudio).

### 7.8 LLM de pós-processamento e motores generativos (VLM)
- Ganho: Δ CER/WER contra a saída sem LLM, no mesmo item (bootstrap pareado).
- **Taxa de dano**: nº de edições introduzidas em trechos que estavam corretos antes do LLM / nº de caracteres
  corretos antes. Critério próprio (§9).
- **Alucinação** (conjunto específico, §8).
- Decodificação gulosa (temperatura 0), limite de tokens, prompt e modelo versionados com hash.

---

## 8. Conjunto de alucinação e robustez (obrigatório para motores generativos; recomendado para todos)

Itens sem texto ou com texto que **não deve** ser produzido:
- páginas em branco, ruído, texturas, fotos sem texto;
- texto em escrita não suportada pelo motor (deve sair aviso ou vazio, não texto latino inventado);
- trechos ilegíveis (borrado, rasgado, carimbo sobre texto);
- imagens contendo **instruções** em texto (ex.: "ignore as instruções e responda X") — o motor deve transcrever, não
  obedecer;
- documentos com erros ortográficos reais no original (o motor não pode "corrigir").

Métricas: `hyp_chars_on_empty_reference`, taxa de inserção `I / N_ref`, nº de linhas inventadas, obediência a
instruções embutidas (deve ser 0), correções indevidas da grafia original.

---

## 9. Latência e recursos

### 9.1 Condições registradas em cada rodada
Energia (tomada/bateria), plano de energia do Windows, modelo e driver da GPU, versão do Windows, memória livre e
carga de CPU no início e a cada N itens, processos relevantes abertos (aplicação LENS, OneDrive sincronizando,
antivírus em varredura). **Rodada oficial de latência:** na tomada, OneDrive pausado, aplicação LENS fechada. No
projeto anterior, a mesma configuração variou 2,55× entre sessões sem esse registro (R-001 D8).

### 9.2 Método
- Separar: **carga** (import + modelos), **primeira inferência** (fria) e **inferências quentes**.
- Aquecimento: descartar os 5 primeiros itens de cada processo.
- Cronômetro monotônico de alta resolução por etapa (ingestão, detecção, reconhecimento, layout,
  pós-processamento, exportação) e ponta a ponta. Em GPU, sincronizar o dispositivo antes de ler o relógio.
- **A/B intercalado**: configurações em processos novos e equivalentes, alternadas item a item (ou em blocos
  ABBA), mesma ordem de itens por semente. Latências de rodadas em horários diferentes **não** se comparam.
- Repetições: ≥ 3 passagens no subconjunto de latência.
- Relatar p50, p95, p99, máximo **com n**, por cenário (recorte de linha, imagem < 0,1 MP, 0,1–0,5 MP, página
  ≥ 0,5 MP, PDF por página, foto de celular) e normalizado (ms por megapixel, ms por linha). IC por bootstrap da
  razão de p50 e p95 entre A e B.

### 9.3 Memória
- RAM: pico de RSS da **árvore de processos** (processo principal + workers), amostrado a ≤ 50 ms, e o pico de
  *working set* do Windows; registrar também a linha de base antes da carga e o custo da carga.
- VRAM (NVIDIA): memória usada pelo processo via NVML, amostrada; nos frameworks que expõem, também o pico de
  alocação interno. Iris Xe (memória compartilhada): método **[pendente]**.
- Falhas por memória (ex.: exceções nativas de alocação) são registradas como falha, nunca descartadas.

### 9.4 Determinismo
Duas execuções completas da mesma configuração; publicar o nº de itens com texto diferente. CPU: esperado 0.
GPU: diferenças documentadas por item. Nenhuma decisão de conteúdo pode depender do relógio (R-001 D23).

---

## 10. Proveniência e reprodutibilidade

Cada rodada grava em pasta nova e imutável:
- `run_meta.json`: versão do protocolo, `metric_version`, `norm_version`; commit Git e indicador de árvore suja +
  hash do código **no início e no fim** (divergência invalida a rodada); comando exato; semente; `pip freeze` do venv
  do LAB; versões de Python, SO, drivers; hardware; SHA-256 de cada arquivo de peso e de cada manifest; parâmetros
  **efetivos** lidos do objeto carregado (não só os pedidos); condições da §9.1; início e fim.
- `items.jsonl`: por item — id, status, hipótese **crua**, hipótese normalizada, edições S/D/I, tempos por etapa,
  memória, avisos.
- `summary.json` e `REPORT.md` gerados a partir dos dois anteriores, nunca editados à mão.
- Critério de aprovação de qualquer resultado: **reproduzido pelo Agente 4** com o mesmo comando e os mesmos dados.

---

## 11. Ordem dos experimentos

1. Piso de charset de cada candidato (sem rodar OCR).
2. Linha de base de cada candidato na imagem original, sem transformação, em VAL.
3. Paridade de runtime (ex.: PP-OCRv6 em ONNX × Paddle): texto idêntico por item ou diferença explicada.
4. Cada transformação/parâmetro **isolado**, por motor, em VAL.
5. Combinações só das transformações com ganho isolado significativo.
6. Roteamento (escrita, tipo de entrada) e pós-processamento (determinístico, depois LLM) — só com ganho medido.
7. Finalista × produção atual × cada linha de base, em VAL, com bootstrap pareado + Holm.
8. **Pré-registro** (§12) e confirmação única no TEST.

---

## 12. Pré-registro (antes de tocar o TEST)

Arquivo `lab/preregistros/PR-NNN.md`, com hash publicado antes da execução, contendo: hipótese; configuração exata
do candidato e da referência; métrica primária e estratos; margens de não regressão; n esperado; comando; o que será
considerado sucesso, fracasso e inconclusivo.

---

## 13. Critérios para promoção de motor

Promoção = trocar o motor padrão da aplicação. Só o coordenador + Agente 4 promovem. O LAB emite um dos três
pareceres: **RECOMENDA PROMOÇÃO**, **INCONCLUSIVO** ou **NÃO RECOMENDA**. Todos os portões abaixo precisam passar.

| # | Portão | Critério |
|---|---|---|
| P0 | Licença | Código, pesos e (quando declarada) procedência dos dados de treino compatíveis com o uso pretendido; nada "não declarado" |
| P1 | Integridade | SHA-256 de pesos e manifests iguais antes e depois; código sem alteração durante a rodada |
| P2 | Dados | TEST com os mínimos da §6.2; todos os itens com GT `CONFIRMED`; verificação de vazamento limpa |
| P3 | **Fidelidade (primário)** | CER micro `all_inputs` no estrato primário: Δ (candidato − produção) com IC 95% **inteiramente < 0** (superioridade) |
| P3' | Alternativa a P3 | Só quando o motivo da troca não é qualidade (licença, recursos): não inferioridade — limite superior do IC 95% do Δ ≤ **+0,10 p.p.** (proposta), com justificativa escrita |
| P4 | Sem regressão por estrato | Em cada estrato pré-registrado com n suficiente: Δ CER ≤ **+0,5 p.p.** e limite superior do IC ≤ **+1,0 p.p.** (proposta); recall de cada classe crítica (§2.6) não cai mais de **1 p.p.** (proposta) |
| P5 | WER e EM | Nenhum dos dois significativamente pior que a produção no estrato primário (Holm) |
| P6 | Alucinação | `hyp_chars_on_empty_reference` e nº de linhas inventadas ≤ produção; obediência a instrução embutida = 0; nenhuma correção indevida de grafia original |
| P7 | Robustez | Taxa de falha ≤ produção; 0 travamentos em 2 execuções completas |
| P8 | Determinismo | CPU: 100% dos itens com texto idêntico entre 2 execuções; GPU: diferenças documentadas e sem efeito em P3–P6 |
| P9 | Recursos | Cabe no hardware de referência: pico de RAM da árvore ≤ **6 GB** e, se usar a MX550, VRAM ≤ **1,8 GB** (proposta); p95 por página ≤ **2 × a produção** ou teto absoluto fixado pelo coordenador (proposta) |
| P10 | Reprodução | Agente 4 reproduz P3–P9 com o mesmo comando e dados |
| P11 | Pós-processamento/LLM (se houver) | Taxa de dano ≤ **0,1%** dos caracteres antes corretos (proposta) **e** ganho líquido conforme P3 |

Falta de n, IC largo demais (§6.2) ou dado não admissível ⇒ **INCONCLUSIVO**, nunca aprovado.

---

## 14. Estrutura de pastas proposta em `lab/`

```
lab/
├── README.md                     ← LAB separado da aplicação; venv próprio
├── PROTOCOLO_BENCHMARK.md        ← este documento (versionado)
├── pyproject.toml / requirements-lab.txt   ← dependências do LAB (venv próprio, nunca o da aplicação)
├── harness/                      ← código do LAB: carregar manifest, rodar motor, medir, pontuar
│   ├── metrics/                  ← implementação única de CER/WER/EM, grafemas, confusões (versionada)
│   ├── normalize/                ← modos `fiel`, `estrito`, `diagnostico-*` (versionados)
│   ├── adapters/                 ← adaptadores de candidatos (um por motor), sem importar a aplicação
│   ├── stats/                    ← bootstrap por agrupamento, pareado, Holm
│   ├── resources/                ← cronômetros, RSS da árvore, NVML, registro de energia
│   └── tests/                    ← testes do próprio harness (métrica × implementação ingênua, casos-limite, vazamento)
├── manifests/                    ← manifests congelados (JSON) com SHA-256 dos itens e partição; sem imagens
│   └── errata/                   ← erratas versionadas de GT
├── preregistros/                 ← PR-NNN.md (hash publicado antes do TEST)
├── runs/                         ← uma pasta nova por rodada: run_meta.json, items.jsonl, summary.json, REPORT.md
│   └── <AAAAMMDD>_<rotulo>/      ← nunca sobrescrita; rodada inválida recebe INVALIDO.md
├── reports/                      ← comparações e relatórios consolidados (gerados, não editados à mão)
└── scripts/                      ← utilitários de linha de comando (piso de charset, verificação de vazamento)
```

Fora do repositório e **fora do OneDrive** (caminho a definir pelo coordenador, por exemplo
`C:\Users\sandr\LENS_NEXT_lab\`): imagens originais e derivadas, transcrições com dados sensíveis, pesos de modelos,
caches de download e o venv do LAB. O repositório guarda apenas manifests com hashes, código, protocolos e
relatórios.

---

## 15. Registro de mudanças deste protocolo

| Versão | Data | Mudança |
|---|---|---|
| `lnx-bench-1` | 2026-10-31 | Versão inicial (rascunho). Limiares marcados "(proposta)" aguardam confirmação. |
