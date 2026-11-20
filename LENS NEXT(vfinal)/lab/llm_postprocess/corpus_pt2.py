"""Corpus de VALIDAÇÃO separado (llm-postprocess/pt-2) para comparar versões do prompt sem sobreajuste.

Escrito em 2026-11-12, depois da medição do prompt v1 no pt-1 e ANTES de qualquer medição do prompt v2, sem
reaproveitar frases nem palavras dos exemplos do prompt. Inclui armadilhas de correção excessiva: palavras válidas
que se parecem com formas acentuadas ("secretaria", "pais", "publica" como verbo, "Esta") e termo estrangeiro
("design"), que NÃO devem ser alterados. Mesmo formato de `corpus_pt.py` (número de palavras preservado).

Itens com dígito no início da palavra ("1ivro") ficam de propósito: o analisador os trata como código protegido.
"""

from __future__ import annotations

CORPUS_ID = "llm-postprocess/pt-2"

ITEMS: list[dict[str, str]] = [
    {"id": "v01", "kind": "errors",
     "reference": "A secretaria municipal publicou o edital de seleção.",
     "ocr": "A secretaria municipal publicou o edital de seleçao."},
    {"id": "v02", "kind": "errors",
     "reference": "Os pais participaram da reunião na escola.",
     "ocr": "Os pais participaram da reuniao na escola."},
    {"id": "v03", "kind": "errors",
     "reference": "Esta pesquisa está disponível para consulta pública.",
     "ocr": "Esta pesquisa está disponivel para consulta publica."},
    {"id": "v04", "kind": "errors",
     "reference": "O médico recomendou repouso e hidratação constante.",
     "ocr": "O medico recomendou repouso e hidrataçao constante."},
    {"id": "v05", "kind": "errors",
     "reference": "A empresa contratou trinta funcionários no último semestre.",
     "ocr": "A ernpresa contratou trinta funcionarios no ultimo semestre."},
    {"id": "v06", "kind": "errors",
     "reference": "O documento histórico foi encontrado no arquivo da paróquia.",
     "ocr": "O docurnento historico foi encontrado no arquivo da paroquia."},
    {"id": "v07", "kind": "errors",
     "reference": "A análise química confirmou a presença de ferro.",
     "ocr": "A analise quimica confirmou a presença de ferro."},
    {"id": "v08", "kind": "errors",
     "reference": "O tribunal julgou o recurso em 15/08/2025.",
     "ocr": "O tribuna1 julgou o recurso em 15/08/2025."},
    {"id": "v09", "kind": "errors",
     "reference": "Ele estudou matemática e física na universidade.",
     "ocr": "Ele estudou maternática e fisica na universidade."},
    {"id": "v10", "kind": "errors",
     "reference": "A população aumentou 12% na última década.",
     "ocr": "A populaçao aumentou 12% na ultima decada."},
    {"id": "v11", "kind": "errors",
     "reference": "O livro descreve a vida de imigrantes italianos.",
     "ocr": "O 1ivro descreve a vida de imigrantes ita1ianos."},
    {"id": "v12", "kind": "clean",
     "reference": "A reunião terminou cedo por causa da chuva.",
     "ocr": "A reunião terminou cedo por causa da chuva."},
    {"id": "v13", "kind": "clean",
     "reference": "O projeto foi aprovado pela comissão em março.",
     "ocr": "O projeto foi aprovado pela comissão em março."},
    {"id": "v14", "kind": "clean",
     "reference": "Ele publica artigos sobre o tema todo mês.",
     "ocr": "Ele publica artigos sobre o tema todo mês."},
    {"id": "v15", "kind": "clean",
     "reference": "Esta casa pertence aos meus pais desde 1990.",
     "ocr": "Esta casa pertence aos meus pais desde 1990."},
    {"id": "v16", "kind": "clean",
     "reference": "A professora Helena Duarte coordenou o estudo.",
     "ocr": "A professora Helena Duarte coordenou o estudo."},
    {"id": "v17", "kind": "errors",
     "reference": "O conhecimento científico avança com cuidado e método.",
     "ocr": "O conhecirnento cientifico avança corn cuidado e metodo."},
    {"id": "v18", "kind": "errors",
     "reference": "As crianças brincavam no pátio durante o intervalo.",
     "ocr": "As criancas brincavam no patio durante o intervalo."},
    {"id": "v19", "kind": "errors",
     "reference": "O relatório técnico identificou falhas graves.",
     "ocr": "O re1atório técnico identificou fa1has graves."},
    {"id": "v20", "kind": "errors",
     "reference": "A experiência dos usuários orienta o design.",
     "ocr": "A experiêncla dos usuarios orienta o design."},
    {"id": "v21", "kind": "clean",
     "reference": "O sistema operacional recebeu uma atualização importante.",
     "ocr": "O sistema operacional recebeu uma atualização importante."},
    {"id": "v22", "kind": "errors",
     "reference": "A biblioteca digital oferece acesso gratuito.",
     "ocr": "A bib1ioteca digita1 oferece acesso gratuito."},
]


def check_corpus() -> None:
    ids = set()
    for item in ITEMS:
        assert item["id"] not in ids, item["id"]
        ids.add(item["id"])
        assert len(item["reference"].split()) == len(item["ocr"].split()), item["id"]
        assert (item["reference"] == item["ocr"]) == (item["kind"] == "clean"), item["id"]


check_corpus()
