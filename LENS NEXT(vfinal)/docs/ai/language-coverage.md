# Cobertura linguística medida — OCR impresso PP-OCRv5 multiescrita

- **Escopo:** quais idiomas e escritas o LENS NEXT reconhece, com qual modelo, e com que evidência medida.
- **Atualizado em:** 2026-11-04 (resultados da partição C, custo de execução e experimento de pré-processamento)
- **Relacionados:** [registro de modelos](model-registry.md) · [pipeline](../architecture/pipeline.md) ·
  [LAB PP-OCRv5](../../lab/ppocrv5/README.md) · [protocolo lnx-bench-1](../../lab/PROTOCOLO_BENCHMARK.md) ·
  [relatório de 2026-11-04](../reports/audits/2026-11-04-ocr-multilingue.md)

> **Natureza da evidência.** Todas as medições multiescrita abaixo são **triagem sintética**: texto renderizado pelo
> navegador, com GT exato por construção, nas variantes limpa e "foto" (perspectiva, rotação, iluminação, desfoque,
> ruído, JPEG). **Não há corpus impresso real** com ground truth para escritas não latinas no projeto. O único corpus
> real (30 fotos) é manuscrito latino. "Validada" aqui significa **validada em triagem sintética**. A validação com
> documentos reais continua pendente para todas as escritas. As amostras por escrita são pequenas (1 a 22 páginas):
> os intervalos de confiança são largos e, com 1–2 páginas, não têm valor inferencial.

## 1. Critérios (pré-registrados em 2026-11-04, antes de medir a partição C)

Medidos por reconhecedor, na partição **C** (frases novas, nunca usadas para ajuste), modo `auto` (produto), nas
duas variantes:

| Estado | Critério |
|---|---|
| `validated` — validada (triagem sintética) | Escrita identificada corretamente em 100% das páginas **e** CER micro ≤ 2% (limpa) **e** ≤ 5% (foto) |
| `limited` — validação limitada | Escrita identificada em ≥ 75% das páginas **e** CER micro ≤ 15% (limpa); erros sistemáticos documentados |
| `not_validated` — não validada | Fora dos critérios acima, ou não medida (ex.: reconhecedores disponíveis só por escolha manual) |

Os estados ficam em `VALIDATION` (`recognition/ppocrv5/manifest.py`), aparecem na API (`GET /api/v1/ocr/scripts`) e no
seletor de escrita da interface. Nenhum estado é derivado só de o modelo aceitar um código de idioma. Exceções por
idioma ficam em `LANGUAGE_LIMITS` e também saem na API (`language_limits`).

**Política de métricas.** CER micro por ponto de código NFC (oficial, `lab/metrics.py`); CER por grafema
(aproximação: base + marcas combinantes, ZWJ/ZWNJ) para tornar visíveis erros em sinais vocálicos, virama, nukta,
harakat e acentos; WER por espaço, **não reportado** para tailandês, chinês e japonês (sem espaço entre palavras);
exact match por página e por linha; IC 95% por reamostragem de páginas (1000 réplicas). Detecção: o conjunto
sintético não tem caixas anotadas, então só o **proxy** "nº de linhas emitidas = nº de linhas do GT" é medido.

## 2. Matriz idioma × escrita × modelo (estado em 2026-11-04)

Evidência: **D** = documentado pelo fornecedor · **A** = artefato local com SHA256 conferido · **R** = roda no
runtime do produto · **S** = validado em triagem sintética (partição C) · **—** = sem evidência.

| Escrita | Reconhecedor | Idiomas medidos (C) | Direção | Evidência | Estado |
|---|---|---|---|---|---|
| Latina | `latin_PP-OCRv5_mobile_rec` | pt, es, fr, de, it, pl, cs, tr, en | LTR | D A R S | `validated` |
| Latina — vietnamita | `latin_PP-OCRv5_mobile_rec` | vi | LTR | D A R | **sem suporte** (dicionário, §5) |
| Cirílica | `cyrillic_PP-OCRv5_mobile_rec` | ru, uk, bg, sr, kk, mn | LTR | D A R S | `validated` |
| Grega | `el_PP-OCRv5_mobile_rec` | el | LTR | D A R S | `validated` (2 páginas) |
| Tailandesa | `th_PP-OCRv5_mobile_rec` | th | LTR | D A R S | `validated` (4 páginas) |
| Tâmil | `ta_PP-OCRv5_mobile_rec` | ta | LTR | D A R S | `validated` (1 página) |
| Han / kana | `PP-OCRv5_mobile_rec` | ja, zh-Hans, zh-Hant | LTR (horizontal) | D A R S | `limited` |
| Devanágari | `devanagari_PP-OCRv5_mobile_rec` | hi, mr, ne | LTR | D A R S | `limited` |
| Hangul | `korean_PP-OCRv5_mobile_rec` | ko | LTR | D A R S | `limited` |
| Télugo | `te_PP-OCRv5_mobile_rec` | te | LTR | D A R S | `limited` (1 página) |
| Árabe | `arabic_PP-OCRv5_mobile_rec` | ar, fa | RTL | D A R S | `limited` |
| Árabe — urdu | `arabic_PP-OCRv5_mobile_rec` | ur | RTL | D A R | `not_validated` (CER ~30%) |
| Inglês dedicado | `en_PP-OCRv5_mobile_rec` | — (só manual) | LTR | D A R | `not_validated` |
| Eslavo oriental | `eslav_PP-OCRv5_mobile_rec` | — (só manual) | LTR | D A R | `not_validated` |
| Hebraica, armênia, georgiana, etiópica, khmer | nenhum oficial | he, hy, ka, am, km | — | — | sem suporte; página sai `undetermined` |
| Bengali, laosiana | nenhum oficial | bn, lo | — | — | sem suporte; **sai identificada como devanágari / tailandesa** (§5) |

Páginas mistas medidas em C (en+ar, es+ru, hi+en): CER 0%, escrita certa em todas as linhas. Escrita vertical
(CJK vertical, mongol tradicional) não foi medida.

## 3. Resultados (partição C, modo auto = produto)

Fonte: `reports/ppocrv5/triage_C_20261104/report/` (gerado por `lab/ppocrv5/report_cli.py` a partir de
`results.json`; nenhum OCR foi refeito para o relatório). Máquina: Windows 11, Intel família 6 modelo 186, CPU,
Python 3.12.10 oficial. Latência por página sem carga a frio.

| Reconhecedor | Var. | Pág. | CER % [IC95] | CER graf. % | WER % | EM pág. % | EM linha % | Escrita % | p50/p90/p95 ms | Δ vs latina p.p. |
|---|---|---|---|---|---|---|---|---|---|---|
| latin | limpa | 22 | 0,71 [0,00–1,89] | 0,71 | 4,1 | 91 | 93 | 100 | 2214/2753/6223 | 0 |
| latin | foto | 22 | 0,80 [0,00–2,13] | 0,80 | 4,7 | 91 | 93 | 100 | 2243/2680/6465 | 0 |
| cyrillic | limpa | 12 | 0,11 [0,00–0,36] | 0,11 | 0,7 | 92 | 96 | 100 | 2059/6002/6189 | −0,6 |
| cyrillic | foto | 12 | 0,22 [0,00–0,72] | 0,22 | 1,4 | 92 | 96 | 100 | 1925/5045/6589 | −0,6 |
| greek | limpa | 2 | 0,39 | 0,39 | 2,5 | 50 | 83 | 100 | 2055/2098/2103 | −0,3 |
| greek | foto | 2 | 0,00 | 0,00 | 0,0 | 100 | 100 | 100 | 1992/2117/2133 | −0,8 |
| thai | limpa | 4 | 0,92 [0,00–2,17] | 1,16 | — | 50 | 75 | 100 | 3236/4574/4578 | +0,2 |
| thai | foto | 4 | 0,00 | 0,00 | — | 100 | 100 | 100 | 2111/3615/3915 | −0,8 |
| tamil | limpa | 1 | 1,37 | 2,13 | 11,1 | 0 | 50 | 100 | 1550 | +0,7 |
| tamil | foto | 1 | 0,00 | 0,00 | 0,0 | 100 | 100 | 100 | 1813 | −0,8 |
| cjk | limpa | 5 | 2,86 [0,00–7,27] | 2,86 | — | 60 | 80 | 100 | 5999/7091/7399 | +2,2 |
| cjk | foto | 5 | 2,14 [0,00–5,60] | 2,14 | — | 60 | 70 | 100 | 4188/4703/4726 | +1,3 |
| devanagari | limpa | 5 | 2,23 [0,87–3,94] | 3,02 | 12,5 | 20 | 45 | 100 | 1808/4513/5359 | +1,5 |
| devanagari | foto | 5 | 1,27 [0,32–2,46] | 1,72 | 7,1 | 40 | 73 | 100 | 1559/4236/5069 | +0,5 |
| korean | limpa | 2 | 0,00 | 0,00 | 0,0 | 100 | 100 | 100 | 1930/2116/2139 | −0,7 |
| korean | foto | 2 | 8,75 [7,89–9,52] | 8,75 | 81,2 | 0 | 0 | 100 | 3208/4210/4336 | +8,0 |
| telugu | limpa | 1 | 5,06 | 8,33 | 20,0 | 0 | 50 | 100 | 2030 | +4,4 |
| telugu | foto | 1 | 5,06 | 8,33 | 20,0 | 0 | 50 | 100 | 3603 | +4,3 |
| arabic | limpa | 8 | 10,70 [4,07–18,24] | 10,70 | 38,3 | 0 | 12 | 100 | 2017/5026/5083 | +10,0 |
| arabic | foto | 8 | 16,26 [11,26–22,04] | 16,26 | 57,4 | 0 | 0 | 100 | 1955/3157/4137 | +15,5 |

Por idioma (limpa / foto, CER %): árabe 4,7 / 11,8 · persa 4,5 / 11,6 · urdu 29,2 / 30,0 · vietnamita 11,6 / 13,0 ·
chinês simplificado 4,5 / 4,5 · chinês tradicional 9,1 / 4,5 · japonês 0 / 0 · hindi 2,2 / 0,7 · marati 1,8 / 3,5 ·
nepalês 5,5 / 1,8 · cazaque 0,9 / 1,7 · demais idiomas latinos e cirílicos 0 / 0.

**Total das 69 páginas (auto):** CER 8,2% (limpa) e 8,8% (foto), puxado pelas escritas sem modelo (que entram no
denominador, como manda o `all_inputs`). Sem elas (modo manual, 59 páginas com reconhecedor): 1,9% e 2,5%.
Falhas (página sem texto): 0%. Linhas emitidas = linhas do GT: 100% das páginas.

**Roteamento automático × reconhecedor forçado.** O CER do modo auto é idêntico ao do modo manual em todas as
escritas suportadas: a identificação não custou acurácia em C. Custa latência: medido isoladamente (§6), p50 de 1,36 s
por página em auto contra 0,57 s com a escrita forçada, porque a sondagem lê amostras de linha com vários
reconhecedores. As latências da tabela acima vêm da execução da triagem, que alternava com o motor PP-OCRv6 no mesmo
processo e por isso são mais altas que as de §6.

**Motor anterior (PP-OCRv6 small, reserva):** CER 81–100% em cirílico, árabe, devanágari, coreano, tailandês, tâmil e
télugo; 44–67% em grego; latino 3,0% / 4,6%. Confirma a decisão do ADR-0007.

## 4. Paridade ONNX × PaddlePaddle nativo

**Não medida em escritas não latinas.** A execução nativa (`parity_cli.py native`) falhou em 2026-11-04 ao construir o
detector no venv do LAB, e a regra de runtime de 2026-11-04 ([python-runtime.md](../engineering/python-runtime.md))
proíbe executar operações do LENS_NEXT em outro interpretador. A paridade fica pendente até haver autorização para
um runtime nativo dedicado. Evidência indireta: no corpus manuscrito latino (30 fotos), as saídas ONNX e as saídas
nativas guardadas da Fase 7 divergem em 7,8% de CER entre si, com a ressalva de que a Fase 7 passou RGB onde o
PaddleOCR espera BGR (`reports/ppocrv5/real_corpus_20261104/results.json`).

## 5. Limitações conhecidas (medidas)

1. **Vietnamita não é suportado.** O dicionário do `latin_PP-OCRv5_mobile_rec` contém 6 das 96 letras vietnamitas
   com diacrítico; nenhum reconhecedor PP-OCRv5 mobile contém mais que isso. As letras ausentes somem da saída
   ("Thư viện mở cửa" → "Thư vin m ca"). O piso de CER imposto pelo vocabulário é medível com
   `metrics.charset_floor`. O roteamento continua mandando a página ao latino (é a escrita certa), e a API declara a
   exceção em `language_limits`.
2. **Bengali e laosiano saem como escrita identificada errada.** Não há reconhecedor oficial; os reconhecedores de
   devanágari e tailandês leem essas páginas com escore 0,67–0,92, na mesma faixa de páginas legítimas (árabe em foto
   0,81; páginas mistas 0,62–0,74). Medido em A+B (bn 4/4, lo 3/4 páginas) e em C (2/2 cada). Um limiar de escore não
   separa os casos sem perder páginas legítimas, por isso nenhum limiar foi mudado. Corrigir exige um classificador
   visual de escrita ou modelos dedicados (ver pendências).
3. **Urdu:** CER ~30%. As letras do urdu estão no dicionário, mas o modelo as troca por letras árabes (ہ → ب/م, ے → ج).
4. **Persa:** o modelo devolve formas árabes de letras visualmente iguais (ك em vez de ک, ي em vez de ی). Nenhuma
   conversão é aplicada: exigiria identificação de idioma confiável, que o projeto não tem.
5. **Árabe:** omite algarismos ocidentais e a pontuação final das linhas (ex.: "30" e "." ausentes). A ordem lógica é
   preservada (o texto não é invertido); a exibição usa o algoritmo bidirecional.
6. **Coreano em foto:** perde espaços entre palavras (CER 8,8%, WER 81%), com o texto em si correto.
7. **Télugo e devanágari:** perdem consoantes subscritas e partes de conjuntos (గ్రం → గం). O CER por grafema (8,3% e
   3,0%) é maior que o por ponto de código, o que mostra erros concentrados nas marcas combinantes.
8. **Latência:** o modo automático custa cerca de 2,4 vezes o tempo da escrita forçada (p50) e 2,4 vezes no p95. Ver §6.

## 6. Custo de execução

Fonte: `reports/ppocrv5/resources_20261104/` (`lab/ppocrv5/resource_cli.py`, processo novo, partição C limpa, inclui
preparo de página). Máquina: Windows 11, CPU Intel família 6 modelo 186, 12 núcleos lógicos, 15,7 GB de RAM;
onnxruntime em CPU. **VRAM: não se aplica** (o produto não usa GPU).

| Medida | Auto (produto) | Escrita forçada |
|---|---|---|
| Páginas | 69 | 59 |
| Carga a frio do motor (detector + orientação de linha) | 468 ms | 350 ms |
| RSS: início → após carga → fim / pico | 51 → 91 → 484 / **490 MB** | 50 → 92 → 484 / 495 MB |
| Latência por página p50 / p90 / p95 / máx. | 1362 / 3060 / 3638 / 5848 ms | 569 / 1256 / 1531 / 2801 ms |
| Vazão sequencial | 38,5 páginas/min | 86,6 páginas/min |
| Reconhecedores carregados ao fim | 10 de 10 automáticos | 10 |
| Falhas | 0 | 0 |

Cada reconhecedor carrega sob demanda e fica em memória: com as 10 escritas automáticas usadas, o processo chega a
~490 MB. A carga de cada reconhecedor entra na latência da primeira página que precisa dele.

## 7. Pré-processamento por escrita

Procedimento da skill `ocr-image-degradation-binarization`: original como controle, um fator por vez, reconhecedor
certo **forçado** (isola o pré-processamento do roteamento), desenvolvimento (A+B) para explorar e C só para confirmar
hipótese registrada antes. Nenhuma imagem de origem foi regravada. Ferramentas: `lab/ppocrv5/degradation_cli.py` e
`lab/ppocrv5/autocontrast_check.py`. O "original" aqui é a página em pé **sem** o autocontraste condicional do produto.

**Desenvolvimento (A+B, 103 páginas por variante, CER %)** — `reports/ppocrv5/preproc_dev_20261104/`:

| Escrita (foto) | Pág. | Original | Cinza | Autocontraste | CLAHE | Sauvola | Otsu |
|---|---|---|---|---|---|---|---|
| Todas | 103 | **2,94** | 4,34 | 4,33 | 3,15 | 2,07 | 5,10 |
| latin | 44 | **1,27** | 1,32 | 1,98 | 1,73 | 1,52 | 3,89 |
| arabic | 10 | 23,64 | 42,32 | 37,20 | 21,54 | **11,90** | 23,49 |
| korean | 3 | 6,20 | 3,88 | 8,53 | 9,30 | **0,78** | 3,10 |
| cyrillic | 18 | 0,64 | 0,88 | **0,41** | 0,88 | 0,53 | 3,39 |
| thai | 4 | **0,33** | 0,33 | 0,33 | 0,66 | 1,66 | 1,66 |
| cjk / devanágari / grego / tâmil / télugo | 9 / 5 / 6 / 2 / 2 | 2,05 / 3,39 / 0 / 1,22 / 4,05 | ver JSON | | | | |

Na variante limpa nenhum ramo muda o CER total de forma relevante (1,62–1,72% contra 1,69%). Em pares por página
(foto + limpa), Sauvola melhorou 38 e piorou 34; Otsu melhorou 29 e piorou 63; CLAHE melhorou 27 e piorou 52.

**Confirmação de hipótese pré-registrada (C, foto)** — `reports/ppocrv5/preproc_confirm_C_20261104/` (com
`HYPOTHESIS.md` gravado antes da execução): Sauvola **não** melhorou o árabe em C (13,37% → 13,79%, 8 páginas);
melhorou o coreano (8,75% → 0%, 2 páginas); a guarda do latino passou (0,86% → 1,00%). Hipótese rejeitada.
**Decisão: nenhuma binarização no produto.**

**Autocontraste condicional do produto** — `reports/ppocrv5/autocontrast_check_20261104/`: na triagem, ele é aplicado
a todas as páginas "foto" (contraste baixo). Árabe em foto: CER 37,2% com e 23,6% sem (A+B, 10 páginas); 16,3% com e
13,4% sem (C, 8 páginas). Latino: 1,98% com e 1,27% sem em A+B; igual em C. Cirílico, grego e devanágari ficam
ligeiramente melhores com ele. **Achado repetido em desenvolvimento e confirmação para o árabe, mas com degradação
sintética.** Não foi alterado: aplicar por escrita exige conhecer a escrita antes do preparo (segunda passada), e a
regra atual veio de outro domínio (Fase 7). Pendência registrada: medir em fotos reais de árabe e decidir entre
desativar o autocontraste para páginas roteadas ao árabe ou rever o limiar.

## 8. Como reproduzir

```powershell
$py = "$env:USERPROFILE\.tatuai\lens-next\venv\Scripts\python.exe"   # runtime oficial 3.12.10
& $py -X utf8 lab/ppocrv5/report_cli.py --results reports/ppocrv5/triage_C_20261104/results.json --out reports/ppocrv5/triage_C_20261104/report
& $py -X utf8 lab/ppocrv5/resource_cli.py --set .lab_runtime/ppocrv5_set_C --variant clean --mode auto --out reports/ppocrv5/resources_20261104/auto_clean
& $py -X utf8 lab/ppocrv5/degradation_cli.py --set .lab_runtime/ppocrv5_set --out reports/ppocrv5/preproc_dev_20261104
```
