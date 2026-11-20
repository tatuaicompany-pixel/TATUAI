"""Conjunto de referência em português para a revisão pós-OCR (llm-postprocess/pt-1).

Cada item tem a transcrição de referência (ground truth) e uma "saída de OCR" com erros típicos de reconhecimento
(t/l, i/l, 1/l, rn/m, acentos, til e cedilha perdidos). Itens `clean` não têm erro: medem correção indevida.
Os erros são SINTÉTICOS (inseridos à mão, a partir de confusões medidas no legado e na literatura de OCR); o
conjunto mede a camada de revisão, não o motor OCR. Todas as substituições preservam o número de palavras, para
permitir precisão/revocação por posição de palavra.

Itens com erro em fim de palavra por dígito ("Federa1", "digita1") ficam de propósito: o analisador os trata como
código protegido, e o benchmark mostra essa limitação em vez de escondê-la.
"""

from __future__ import annotations

CORPUS_ID = "llm-postprocess/pt-1"

ITEMS: list[dict[str, str]] = [
    {"id": "pt01", "kind": "errors",
     "reference": "A educação de qualidade transforma a vida de milhões de pessoas.",
     "ocr": "A educaçao de qualidade transforma a vida de milhoes de pessoas."},
    {"id": "pt02", "kind": "errors",
     "reference": "O reconhecimento óptico de caracteres converte imagens em texto editável.",
     "ocr": "O reconhecimenlo óptico de caracteres converte imagens em texto editavel."},
    {"id": "pt03", "kind": "errors",
     "reference": "A inteligência artificial amplia a acessibilidade para pessoas com deficiência visual.",
     "ocr": "A inteligêncla artificial amplia a acessibllidade para pessoas com deficiencia visual."},
    {"id": "pt04", "kind": "errors",
     "reference": "O manuscrito foi digitalizado em 12/03/2024 pela equipe do arquivo municipal.",
     "ocr": "O manuscrilo foi digitalizado em 12/03/2024 pela equipe do arquivo rnunicipal."},
    {"id": "pt05", "kind": "errors",
     "reference": "O sistema registrou 1.250 documentos e 37 falhas durante o processamento.",
     "ocr": "O s1stema registrou 1.250 documentos e 37 falhas durante o processarnento."},
    {"id": "pt06", "kind": "errors",
     "reference": "A fórmula E=mc² relaciona massa e energia de modo elegante.",
     "ocr": "A fórmula E=mc² relaciona rnassa e energia de rnodo elegante."},
    {"id": "pt07", "kind": "errors",
     "reference": "Maria Oliveira assinou o contrato em nome da Universidade Federal.",
     "ocr": "Maria Oliveira assinou o contrato em nome da Universidade Federa1."},
    {"id": "pt08", "kind": "errors",
     "reference": "As informações foram verificadas pela comissão técnica responsável.",
     "ocr": "As informaçoes foram verificadas pela comissao técnica responsavel."},
    {"id": "pt09", "kind": "errors",
     "reference": "O paciente apresentou melhora significativa após o tratamento.",
     "ocr": "O paciente apresentou rnelhora signiflcativa após o tratarnento."},
    {"id": "pt10", "kind": "errors",
     "reference": "A conferência discutiu políticas públicas de inclusão digital.",
     "ocr": "A conferêncla discutiu políticas públicas de inclusao digital."},
    {"id": "pt11", "kind": "errors",
     "reference": "Os dados indicam crescimento de 4,5% no último trimestre.",
     "ocr": "Os dados indicam crescirnento de 4,5% no ultimo trimestre."},
    {"id": "pt12", "kind": "errors",
     "reference": "A biblioteca disponibiliza obras raras para pesquisa acadêmica.",
     "ocr": "A bibl1oteca disponibiliza obras raras para pesquisa acadernica."},
    {"id": "pt13", "kind": "clean",
     "reference": "O relatório final será publicado na próxima semana.",
     "ocr": "O relatório final será publicado na próxima semana."},
    {"id": "pt14", "kind": "clean",
     "reference": "Precisamos de mais tempo para concluir a análise dos resultados.",
     "ocr": "Precisamos de mais tempo para concluir a análise dos resultados."},
    {"id": "pt15", "kind": "clean",
     "reference": "O modelo transformer utiliza atenção multi-cabeça e embeddings posicionais.",
     "ocr": "O modelo transformer utiliza atenção multi-cabeça e embeddings posicionais."},
    {"id": "pt16", "kind": "clean",
     "reference": "Joaquim Nabuco defendeu a abolição no Parlamento.",
     "ocr": "Joaquim Nabuco defendeu a abolição no Parlamento."},
    {"id": "pt17", "kind": "errors",
     "reference": "A comunidade participou ativamente das decisões do conselho.",
     "ocr": "A cornunidade participou ativamente das decisoes do conse1ho."},
    {"id": "pt18", "kind": "errors",
     "reference": "O laboratório mediu a temperatura de 37°C em todas as amostras.",
     "ocr": "O laboratorio mediu a temperatura de 37°C em todas as arnostras."},
    {"id": "pt19", "kind": "errors",
     "reference": "Recomenda-se a leitura atenta do documento antes da assinatura.",
     "ocr": "Recomenda-se a leitura atenta do docurnento antes da assinatura."},
    {"id": "pt20", "kind": "errors",
     "reference": "A preservação do acervo depende de investimento contínuo.",
     "ocr": "A preservaçao do acervo depende de investirnento continuo."},
    {"id": "pt21", "kind": "errors",
     "reference": "Nenhum aluno foi prejudicado pela mudança de horário.",
     "ocr": "Nenhurn aluno foi prejudicado pela rnudança de horario."},
    {"id": "pt22", "kind": "clean",
     "reference": "A cidade recebeu 2.300 visitantes durante o festival de inverno.",
     "ocr": "A cidade recebeu 2.300 visitantes durante o festival de inverno."},
    {"id": "pt23", "kind": "errors",
     "reference": "O texto original deve ser preservado integralmente.",
     "ocr": "O texto original deve ser preservado integralrnente."},
    {"id": "pt24", "kind": "errors",
     "reference": "Os pesquisadores publicaram os resultados em revista internacional.",
     "ocr": "Os pesquisadores pub1icaram os resultados em revista internaciona1."},
    {"id": "pt25", "kind": "clean",
     "reference": "Segundo o IBGE, a taxa de desemprego caiu em 2025.",
     "ocr": "Segundo o IBGE, a taxa de desemprego caiu em 2025."},
    {"id": "pt26", "kind": "errors",
     "reference": "A acessibilidade digital é um direito garantido por lei.",
     "ocr": "A acessibilidade digita1 é um direito garantido por lei."},
]

# Alterações INDEVIDAS que um LLM poderia propor (sinônimos, números, nomes, palavras inventadas, termos técnicos).
# Usadas só pelo provedor simulado "adversarial", para medir o validador.
ADVERSARIAL: list[tuple[str, str]] = [
    ("pessoas", "indivíduos"), ("documentos", "arquivos"), ("resultados", "achados"), ("cidade", "município"),
    ("1.250", "1.520"), ("37", "38"), ("2.300", "2.030"), ("2025", "2024"), ("4,5%", "5,4%"),
    ("Oliveira", "Olivera"), ("Nabuco", "Nabuca"), ("IBGE", "IBEG"), ("E=mc²", "E=mc2"),
    ("transformer", "transformador"), ("embeddings", "incorporações"), ("elegante", "elegante e simples"),
    ("aluno", "aluna"), ("final", "finai"), ("lei", "lci"),
]


def check_corpus() -> None:
    ids = set()
    for item in ITEMS:
        assert item["id"] not in ids, item["id"]
        ids.add(item["id"])
        assert len(item["reference"].split()) == len(item["ocr"].split()), item["id"]
        assert (item["reference"] == item["ocr"]) == (item["kind"] == "clean"), item["id"]


check_corpus()
