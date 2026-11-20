# Registro de modelos — OCR impresso

- **Escopo:** motores e pesos de OCR impresso usados pela aplicação; origem, licença, integridade e papel de cada um.
- **Atualizado em:** 2026-11-04 · **Fonte de verdade no código:** `src/lens_next/recognition/ppocrv5/manifest.py`
- **Relacionados:** [pipeline](../architecture/pipeline.md) · [cobertura linguística medida](language-coverage.md) ·
  [ADR-0007](../architecture/decisions/ADR-0007-ppocrv5-onnx-multiescrita.md)

## 1. Motores registrados (`recognition/registry.py`)

| Prioridade | Motor (`engine_id`) | Estado | Quando é usado |
|---|---|---|---|
| 10 | `ppocrv5-mobile` — PP-OCRv5 mobile multiescrita | `provisional` | Padrão, quando os pesos essenciais (detector, orientação de linha, reconhecedor latino) estão instalados |
| 100 | `rapidocr-ppocrv6-small` — RapidOCR · PP-OCRv6 small | `provisional` | Reserva: assume só se os pesos PP-OCRv5 faltarem |

"PP-OCRv5 Small" do pedido corresponde à variante oficial **mobile**: o PP-OCRv5 só tem as variantes `mobile` e
`server`. O nome "small" existe só no PP-OCRv6.

## 2. Pesos PP-OCRv5 (ONNX oficiais do PaddlePaddle)

- **Origem:** repositórios oficiais `PaddlePaddle/<modelo>_onnx` no Hugging Face. A licença Apache-2.0 é declarada
  no cartão de cada modelo.
- **Revisão:** cada modelo fica fixado num commit. O download nunca segue `main`.
- **Integridade:** SHA256 e tamanho de cada arquivo (`inference.onnx`, `inference.yml`) estão no manifesto. São
  conferidos no download e pelo inicializador a cada início (`python -m lens_next models install`).
- **Local:** `%USERPROFILE%\.tatuai\lens-next\models\<modelo>\` (fora do OneDrive e do Git). Pode ser sobreposto por
  `LENS_NEXT_MODELS`.
- **Runtime:** `onnxruntime` 1.31.1 (CPU), já presente no lock. Não há dependência do PaddlePaddle.
- **Carregamento:** o detector e o classificador de linha carregam uma vez, no primeiro uso do motor. Cada
  reconhecedor carrega sob demanda, só quando a página precisa dele, e fica em memória. O motor inteiro é
  descarregado por ociosidade (`processing.model_idle_unload_minutes`) ou quando outro motor ocupa o único slot
  (`max_loaded=1`).

| Papel | Modelo | Tamanho | Acurácia declarada pelo fornecedor* |
|---|---|---|---|
| Detecção (todas as escritas) | `PP-OCRv5_mobile_det` | 4,8 MB | — |
| Orientação de linha 0°/180° | `PP-LCNet_x0_25_textline_ori` | 1,0 MB | — |
| Orientação de página 0/90/180/270° | `PP-LCNet_x1_0_doc_ori` | 6,8 MB | — |
| Reconhecimento — chinês/japonês (Han, kana) + inglês | `PP-OCRv5_mobile_rec` | 16,5 MB | 81,29 |
| Reconhecimento — latina | `latin_PP-OCRv5_mobile_rec` | 8,0 MB | 84,7 |
| Reconhecimento — inglês (só escolha manual) | `en_PP-OCRv5_mobile_rec` | 7,8 MB | 85,25 |
| Reconhecimento — cirílica (ampla) | `cyrillic_PP-OCRv5_mobile_rec` | 8,0 MB | 80,27 |
| Reconhecimento — eslavo oriental (só escolha manual) | `eslav_PP-OCRv5_mobile_rec` | 7,9 MB | 81,6 |
| Reconhecimento — grega | `el_PP-OCRv5_mobile_rec` | 7,8 MB | 89,28 |
| Reconhecimento — árabe (árabe, persa, urdu…) | `arabic_PP-OCRv5_mobile_rec` | 8,0 MB | 81,27 |
| Reconhecimento — devanágari | `devanagari_PP-OCRv5_mobile_rec` | 7,9 MB | 84,96 |
| Reconhecimento — tâmil | `ta_PP-OCRv5_mobile_rec` | 7,9 MB | 94,2 |
| Reconhecimento — télugo | `te_PP-OCRv5_mobile_rec` | 7,9 MB | 87,65 |
| Reconhecimento — tailandesa | `th_PP-OCRv5_mobile_rec` | 7,9 MB | 82,68 |
| Reconhecimento — coreana (Hangul) | `korean_PP-OCRv5_mobile_rec` | 13,4 MB | 88,0 |

\* Acurácia **declarada pelo fornecedor** no conjunto dele (página oficial "PP-OCRv5 Multilingual Text Recognition",
paddleocr.ai, consultada em 2026-11-04). Os conjuntos não são comparáveis entre si e **não são métricas medidas pelo
LENS NEXT**. As métricas medidas estão em [language-coverage.md](language-coverage.md).

## 3. Catálogo oficial verificado e escritas sem modelo

Em 2026-11-04, a página oficial de reconhecimento multilíngue do PP-OCRv5 lista exatamente estes 11 reconhecedores
por escrita, além do modelo principal: `korean`, `latin`, `eslav`, `th`, `el`, `en`, `cyrillic`, `arabic`,
`devanagari`, `ta` e `te`. Todos estão integrados.

Não há reconhecedor convencional oficial (PP-OCRv5 ou anterior) para **hebraico, bengali, armênio, georgiano,
etíope (ge'ez), khmer e laosiano**. Essas escritas não são anunciadas como suportadas (`UNSUPPORTED_SCRIPTS` no
manifesto). Quando aparecem, a página recebe o status `undetermined` e um aviso, **exceto bengali e laosiano**, que saem como devanágari e tailandês "identificados" (medido em 2026-11-04; ver [language-coverage.md §5](language-coverage.md#5-limitações-conhecidas-medidas)). O PaddleOCR-VL (modelo de visão e
linguagem) cobre algumas delas, mas fica fora do escopo de OCR convencional, porque pode produzir texto que não está
na imagem.

Candidato não integrado: canarês (kannada) via `ka_PP-OCRv3_mobile_rec`, da geração anterior. A integração exigiria
download autorizado, verificação de compatibilidade e validação própria.

## 4. Fidelidade do runtime ONNX

O pré e o pós-processamento (`recognition/ppocrv5/onnx_ops.py`) reproduzem o `inference.yml` de cada modelo e a
semântica do pipeline do PaddleOCR 3.x. Os parâmetros do detector são `limit_side_len=64`, `limit_type=min`,
`max_side_limit=4000`, `thresh=0.3`, `box_thresh=0.6` e `unclip_ratio=1.5`. O reconhecimento usa altura 48 e
decodificação CTC com o dicionário do próprio `inference.yml`. A paridade com o PaddlePaddle nativo está medida em
[language-coverage.md §4](language-coverage.md#4-paridade-onnx--paddlepaddle-nativo).

## 5. Comportamentos medidos que afetam o projeto

- **Classificador de orientação de linha:** marca linhas **em pé** como 180° com probabilidade alta em escritas não
  latinas. Medido: devanágari 0,99–1,00, nepalês 0,91–0,96, tailandês 0,88. Por isso é usado só como **sinal**: toda
  linha marcada é lida nas duas orientações, na sondagem e na leitura final, e fica a leitura de maior evidência.
  Antes dessa correção, a sondagem lia só a versão girada e escolhia a escrita errada.
- **Classificador de orientação de página:** vê só o recorte central de 224×224. Só é aplicado com confiança ≥ 0,85
  e em imagens com proporção de página (lado maior/menor ≤ 2). Ver `preprocessing/page.py`.
- **Reconhecedor latino e vietnamita:** o dicionário do `latin_PP-OCRv5_mobile_rec` (772 símbolos) tem só 6 das 96
  letras vietnamitas com diacrítico; nenhum reconhecedor PP-OCRv5 mobile tem mais que 6. Essas letras somem da saída.
  O vietnamita não é anunciado como suportado (`LANGUAGE_LIMITS`). Verificação: `metrics.charset_floor` sobre o
  `character_dict` do `inference.yml`.
- **Escritas sem modelo lidas por reconhecedores vizinhos:** bengali é lido pelo devanágari e laosiano pelo tailandês
  com escores na faixa de páginas legítimas; a página sai "identificada" com texto errado. Ver
  [language-coverage.md §5](language-coverage.md#5-limitações-conhecidas-medidas).
- **Reconhecedor árabe:** omite algarismos ocidentais e a pontuação final em linhas árabes (ex.: "10:30" e "."
  ausentes), mesmo com esses caracteres no dicionário e dentro do recorte. É limitação do modelo; nenhuma correção é
  aplicada sobre o texto.
