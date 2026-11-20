# Fase 7-F — Matriz idioma × manuscrito

**Pergunta:** reconhecer 106 idiomas é o mesmo que reconhecer manuscrito nesses 106 idiomas?
**Resposta, pela documentação oficial: não.** E a distinção decide a arquitetura.

As duas colunas abaixo são **independentes por construção**. Nenhum número desta tabela foi medido
no nosso corpus: são declarações do fornecedor, rotuladas como tal. A coluna medida está vazia
porque nenhum candidato pôde ser executado neste ambiente (ver `phase7_environment_audit.md`).

| Modelo | Idiomas documentados | Evidência de manuscrito documentada | Medido no nosso corpus |
|---|---|---|---|
| `PP-OCRv5_server_rec` | 5 tipos de texto: chinês simplificado, chinês tradicional, inglês, japonês, pinyin | **Sim, mas só chinês e inglês**: 0,5807 (chinês manuscrito) e 0,5806 (inglês manuscrito), contra 0,8679 em inglês impresso | não executado |
| `PP-OCRv5_mobile_rec` | mesma família do server; acurácia média 81,29 contra 86,38 do server | mesma família; sem medição manuscrita própria publicada por idioma | não executado |
| `latin_PP-OCRv5_mobile_rec` | **47 idiomas de escrita latina, incluindo português**; acurácia 84,7% no conjunto correspondente | **Nunca mencionado.** A página oficial dos modelos multilíngues do PP-OCRv5 não cita manuscrito para nenhum deles | não executado |
| `PP-OCRv6_medium` | a verificar na versão instalada do `paddleocr` | **a verificar** — não presumir manuscrito por ser versão mais recente | não executado |
| `PP-OCRv6_rec_small` (motor atual, ONNX) | 17 idiomas declarados no adaptador do projeto, incluindo português | **não verificado** para este modelo específico | não executado |

## O achado que importa

**Não existe, na documentação oficial, interseção entre "português" e "manuscrito".**

- O modelo com evidência manuscrita publicada — `PP-OCRv5_server_rec` — **não documenta português**.
  Seus números de manuscrito são de chinês e inglês.
- O modelo que documenta português — `latin_PP-OCRv5_mobile_rec` — **não documenta manuscrito**.

Qualquer afirmação de que o PaddleOCR "faz HTR em português" é, hoje, extrapolação. Pode vir a ser
verdade; não é evidência.

## Consequência para a avaliação

Daí a necessidade das duas avaliações separadas que a Fase 7 exige:

1. **OCR multilíngue impresso** — `latin_PP-OCRv5_mobile_rec` é o candidato natural, e o teste
   decisivo é com texto **impresso** nos quatro idiomas do corpus.
2. **HTR manuscrito** — `PP-OCRv5_server_rec` é o candidato natural, e o teste decisivo é se a
   capacidade manuscrita medida em chinês e inglês **transfere** para o alfabeto latino com
   acentuação portuguesa. Transferência é hipótese a medir, não premissa.

O corpus de 30 imagens é adequado para **triagem** desta pergunta, não para afirmar superioridade
estatística: é evidência exploratória.

## Nota sobre multimodalidade

PaddleOCR é uma plataforma de OCR, não um modelo multimodal de documento. Reconhecimento
multilíngue e compreensão multimodal são camadas distintas: a primeira extrai texto, a segunda
interpreta estrutura e contexto. A camada de extração precisa preservar o original; qualquer
camada de interpretação acrescentada depois não pode reescrevê-lo silenciosamente.
