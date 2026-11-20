"""Classifica um texto lido numa matéria escolar (Biologia, Química, Física...).

Local, sem rede e sem modelo: vocabulário característico de cada matéria
(radicais sem acento, expressões de duas ou mais palavras e alguns termos exatos).
Texto em inglês vai para "Inglês". Sem evidência suficiente, "Outros".

Formato do vocabulário:
    "celul"           radical: casa com qualquer palavra que começa assim (célula, celular)
    "=ion"            palavra exata (evita casar "ion" com "ionizar"... ou com "iônico")
    "cadeia alimentar" expressão: casa a sequência exata de palavras, vale o dobro
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Tuple

METHOD = "keywords/1"
OTHER = "Outros"
ENGLISH = "Inglês"
MIN_SCORE = 2.0  # menos que isso (ex.: uma palavra solta) não decide matéria
TERM_CAP = 3  # uma palavra repetida 20 vezes não vale mais que 3

LEXICON: Dict[str, List[str]] = {
    "Biologia": [
        "celul", "membrana plasmatica", "nucleo celular", "mitocondr", "citoplasm", "organela", "=dna", "=rna",
        "=gene", "=genes", "genetic", "cromossom", "mitose", "meiose", "protein", "enzima", "fotossint", "clorofil",
        "ecossistem", "=especie", "=especies", "evoluc", "darwin", "selecao natural", "organism", "bacteri",
        "=virus", "fungo", "=animal", "=animais", "=planta", "=plantas", "vegetal", "vegetais", "tecido", "orgaos",
        "sistema nervoso", "sistema digestorio", "sistema circulatorio", "sangue", "hormon", "respiracao celular",
        "ecologi", "cadeia alimentar", "vertebrad", "invertebrad", "mamifer", "reproduc", "embriao", "zigoto",
        "heredit", "mendel", "alelo", "fenotip", "genotip", "ribossom", "lisossom", "procariont", "eucariont",
        "microrganism", "imunolog", "imunidade", "vacina", "anticorp", "biolog", "habitat", "nicho ecologico",
        "seres vivos", "ser vivo", "metabolism", "glicose", "parede celular", "cloroplast", "sistema imunologico",
    ],
    "Química": [
        "atomo", "atomic", "molecul", "eletron", "=proton", "protons", "neutron", "ligacao ionica",
        "ligacao covalente", "ligacoes quimicas", "=ion", "=ions", "cation", "anion", "reacao quimica",
        "reacoes quimicas", "reagente", "=mol", "molar", "soluto", "solvente", "=acido", "acidos", "=ph",
        "oxidac", "oxirreduc", "tabela periodica", "elemento quimico", "elementos quimicos", "isotop", "valenc",
        "estequiometr", "hidrocarbonet", "quimica organica", "carbono", "oxigenio", "hidrogenio", "nitrogenio",
        "sodio", "=cloro", "catalis", "equilibrio quimico", "entalpi", "combustao", "quimic", "massa molar",
        "numero atomico", "distribuicao eletronica", "substancia", "mistura homogenea", "mistura heterogenea",
        "concentracao", "titulac", "polimer", "=alcool", "=ester", "funcoes organicas",
    ],
    "Física": [
        "velocidad", "aceleracao", "=forca", "=forcas", "cinetic", "energia potencial", "newton", "gravidad",
        "gravitac", "inercia", "movimento uniforme", "trajetori", "deslocament", "quantidade de movimento",
        "impulso", "=potencia", "=joule", "joules", "=watt", "watts", "corrente eletrica", "tensao eletrica",
        "resistor", "resistencia eletrica", "=ohm", "circuito", "magnet", "=onda", "=ondas", "frequenc",
        "comprimento de onda", "optica", "=lente", "lentes", "refrac", "termodinam", "=calor", "temperatura",
        "pressao", "fisica", "=mru", "=mruv", "atrito", "queda livre", "densidade", "=m/s", "eletrostatic",
        "campo eletrico", "campo magnetico", "carga eletrica", "dilatacao termica", "hidrostatic", "empuxo",
        "lei de ohm", "leis de newton", "energia mecanica", "conservacao da energia",
    ],
    "Matemática": [
        "equac", "=funcao", "=funcoes", "fracao", "fracoes", "multiplicac", "=divisao", "divisor", "potenciac",
        "raiz quadrada", "triangul", "angulo", "retangul", "circunferenc", "=area", "perimetr", "geometri",
        "algebr", "polinom", "logaritm", "=matriz", "matrizes", "determinant", "probabilidad", "estatistic",
        "media aritmetica", "porcentag", "=seno", "cosseno", "tangente", "trigonometr", "teorema", "pitagoras",
        "numeros inteiros", "numeros racionais", "irracion", "conjunto", "coeficient", "incognita", "calcul",
        "matematic", "=mmc", "=mdc", "progressao aritmetica", "progressao geometrica", "diametro", "=raio",
        "plano cartesiano", "=grafico", "=vertice", "hipotenusa", "cateto", "inequac", "expressao numerica",
        "numero primo", "numeros primos", "sistema de equacoes", "regra de tres", "=par ordenado",
    ],
    "História": [
        "imperio", "imperador", "=rei", "rainha", "=reino", "revoluc", "=guerra", "colonia", "colonial",
        "colonizac", "escravid", "escraviz", "escravos", "abolic", "independenc", "republica", "monarqui",
        "feudal", "feudalism", "idade media", "renascimento", "iluminism", "ditadura", "regime militar", "getulio",
        "vargas", "napoleao", "=roma", "romano", "romanos", "grecia antiga", "egito antigo", "civilizac", "seculo",
        "historia", "historic", "dinastia", "cruzada", "burguesia", "revolucao industrial", "capitanias",
        "bandeirant", "inconfidenc", "tiradentes", "cabral", "descobrimento", "guerra fria", "nazism", "fascism",
        "holocausto", "primeira guerra", "segunda guerra", "=era vargas", "absolutism", "mercantilism",
        "pre-historia", "antiguidade", "periodo colonial", "dom pedro", "proclamacao",
    ],
    "Geografia": [
        "=relevo", "=clima", "climas", "climatic", "vegetacao", "=bioma", "biomas", "hidrograf", "bacia hidrografica",
        "=rio", "=rios", "oceano", "continent", "latitude", "longitude", "cartograf", "=mapa", "=mapas",
        "=escala", "populac", "demograf", "urbaniz", "migrac", "=regiao", "regioes", "territori", "fronteira",
        "globalizac", "agricultura", "agropecuar", "placas tectonicas", "tectonic", "vulcao", "vulcoes",
        "terremoto", "erosao", "=solo", "=solos", "paisagem", "cerrado", "amazonia", "caatinga", "=pampa",
        "mata atlantica", "fuso horario", "hemisferio", "=equador", "tropico", "geograf", "desmatament",
        "coordenadas geograficas", "efeito estufa", "aquecimento global", "recursos naturais", "espaco geografico",
        "industrializac", "=pib", "exodo rural",
    ],
    "Português": [
        "=verbo", "=verbos", "substantiv", "adjetiv", "adverbi", "pronome", "preposic", "conjuncao", "conjuncoes",
        "=sujeito", "predicado", "=oracao", "=oracoes", "sintax", "sintatic", "morfolog", "concordancia",
        "regencia", "=crase", "acentuac", "ortograf", "pontuac", "virgula", "silaba", "fonema", "gramatic",
        "interpretacao de texto", "genero textual", "generos textuais", "narrador", "personagem", "=poema",
        "poesia", "estrofe", "=verso", "=versos", "=rima", "soneto", "metafora", "figura de linguagem",
        "figuras de linguagem", "literatur", "romantism", "modernism", "barroco", "machado de assis", "redacao",
        "dissertac", "coesao", "coerencia", "lingua portuguesa", "objeto direto", "objeto indireto",
        "voz passiva", "discurso direto", "discurso indireto", "parnasian", "arcadism", "realism",
    ],
    "Filosofia": [
        "filosof", "socrates", "platao", "aristoteles", "descartes", "=kant", "nietzsche", "=etica", "=moral",
        "metafisic", "epistemolog", "=razao", "existencial", "virtude", "pre-socratic", "sofista", "empirism",
        "racionalism", "=hume", "hegel", "dialetic", "mito da caverna", "teoria do conhecimento", "logos",
        "contrato social", "rousseau", "sartre", "maquiavel", "estoic", "=ser humano", "liberdade",
    ],
    "Sociologia": [
        "sociedade", "sociolog", "durkheim", "=weber", "=marx", "classe social", "classes sociais", "desigualdade",
        "capitalism", "socialism", "cidadania", "direitos humanos", "movimentos sociais", "instituicoes sociais",
        "estratificac", "ideologi", "alienac", "etnia", "racismo", "preconceito", "democracia", "eleic",
        "fato social", "mais-valia", "industria cultural", "mobilidade social", "socializacao", "politica",
        "=estado", "poder politico", "cultura de massa",
    ],
    "Artes": [
        "=arte", "=artes", "artista", "pintura", "pintor", "escultura", "obra de arte", "museu", "cores primarias",
        "=musica", "musical", "=ritmo", "melodia", "harmonia musical", "teatro", "=danca", "impressionism",
        "cubism", "surrealism", "expressionism", "desenho", "perspectiva", "tarsila", "portinari", "picasso",
        "da vinci", "mona lisa", "artistic", "semana de arte moderna", "instrumento musical", "partitura",
        "arte rupestre", "=tela", "=aquarela",
    ],
    "Educação Física": [
        "esporte", "futebol", "=volei", "voleibol", "basquet", "handebol", "atletism", "natacao", "ginastic",
        "aquecimento", "alongament", "exercicio fisico", "exercicios fisicos", "atividade fisica",
        "atividades fisicas", "condicionamento", "sedentar", "olimpi", "jogador", "=quadra", "regras do jogo",
        "educacao fisica", "frequencia cardiaca", "capacidade aerobica", "=drible", "=gol", "=time",
    ],
}

# Uma pasta por matéria: os nomes já servem como nome de pasta no Windows.
SUBJECTS: List[str] = list(LEXICON) + [ENGLISH, OTHER]

ENGLISH_WORDS = {
    "the", "and", "of", "is", "are", "to", "in", "that", "with", "for", "this", "it", "was", "were", "be",
    "have", "has", "which", "from", "by", "on", "they", "their", "what", "how", "can", "will", "an",
}
MATH_SYMBOLS = re.compile(r"[=+×÷^²³√π∑∫≤≥≠]|\d\s*[x*/]\s*\d|\bx\s*=|\bf\s*\(\s*x\s*\)")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", text)


def _tokens(norm: str) -> List[str]:
    return re.findall(r"[a-z0-9/]+(?:-[a-z]+)?", norm)


def _compile() -> Dict[str, Tuple[List[str], List[str], List[Tuple[str, re.Pattern]]]]:
    compiled = {}
    for subject, entries in LEXICON.items():
        stems, exact, phrases = [], [], []
        for entry in entries:
            if " " in entry:
                phrase = entry.lstrip("=")
                phrases.append((phrase, re.compile(r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])")))
            elif entry.startswith("="):
                exact.append(entry[1:])
            else:
                stems.append(entry)
        compiled[subject] = (stems, exact, phrases)
    return compiled


_COMPILED = _compile()


def classify(text: str) -> Dict[str, Any]:
    """Matéria do texto: {subject, confidence, scores, matched, method}."""
    norm = normalize(text)
    tokens = _tokens(norm)
    result: Dict[str, Any] = {"subject": OTHER, "confidence": 0.0, "scores": {}, "matched": [], "method": METHOD}
    if len(tokens) < 3:
        return result

    english = sum(1 for t in tokens if t in ENGLISH_WORDS)
    if len(tokens) >= 6 and english / len(tokens) >= 0.18:
        result.update(subject=ENGLISH, confidence=round(min(1.0, english / len(tokens) * 3), 2))
        return result

    counts = Counter(tokens)
    scores: Dict[str, float] = {}
    matched: Dict[str, List[str]] = {}
    for subject, (stems, exact, phrases) in _COMPILED.items():
        score = 0.0
        hits: List[str] = []
        for token, n in counts.items():
            if token in exact or any(token.startswith(stem) for stem in stems):
                score += min(n, TERM_CAP)
                hits.append(token)
        for phrase, pattern in phrases:
            n = len(pattern.findall(norm))
            if n:
                score += 2 * min(n, TERM_CAP)
                hits.append(phrase)
        if subject == "Matemática":
            symbols = len(MATH_SYMBOLS.findall(text or ""))
            if symbols:
                score += min(symbols * 0.5, 4.0)
                hits.append(f"{symbols} símbolo(s) matemático(s)")
        if score:
            scores[subject] = round(score, 2)
            matched[subject] = hits

    result["scores"] = dict(sorted(scores.items(), key=lambda kv: -kv[1]))
    if not scores:
        return result
    best, top = max(scores.items(), key=lambda kv: kv[1])
    if top < MIN_SCORE:
        return result
    total = sum(scores.values())
    # Confiança = participação da vencedora, puxada para baixo quando a evidência é pouca.
    confidence = (top / total) * (1 - math.exp(-top / 4))
    result.update(subject=best, confidence=round(confidence, 2), matched=matched[best][:12])
    return result


def subject_of(record: Dict[str, Any]) -> Dict[str, Any]:
    """Matéria de um registro do histórico; registros antigos são classificados na hora."""
    subject = record.get("subject")
    if isinstance(subject, dict) and subject.get("subject") in SUBJECTS:
        return subject
    return classify(record.get("text") or record.get("text_preview") or "")
