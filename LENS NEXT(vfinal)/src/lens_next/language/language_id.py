"""Identificação inicial de idioma por palavras-função (function-words/1).

Método determinístico e auditável: conta ocorrências de palavras-função de cada idioma candidato.
Palavras exclusivas de um idioma valem 1; palavras compartilhadas por k idiomas valem 1/k.
Aplica-se somente a texto predominantemente latino. Textos curtos ou ambíguos ficam "indeterminados".

Limitações declaradas: não é um modelo estatístico; cobre 6 idiomas; não diferencia variantes
(pt-BR × pt-PT). A substituição por um identificador avaliado é tarefa do Agente 3 (LAB).
"""

from __future__ import annotations

import re

from ..contracts import LanguageCandidate, LanguageReport, ScriptReport

LANGUAGE_METHOD = "function-words/1"
CONFIDENCE_KIND = "proporção da evidência de palavras-função (não calibrada)"
MIN_TOKENS = 8
MIN_EVIDENCE = 3.0
MIN_MARGIN = 1.5

LANGUAGE_NAMES_PT = {
    "pt": "Português", "en": "Inglês", "es": "Espanhol", "fr": "Francês", "de": "Alemão", "it": "Italiano",
}

FUNCTION_WORDS: dict[str, frozenset[str]] = {
    "pt": frozenset("""a o as os um uma uns umas de do da dos das em no na nos nas por pelo pela pelos pelas
        para com sem sob que e ou mas se não sim é são foi ser está estão estava também como mais muito muita
        já até há quando onde porque isso isto esse essa este esta aquele aquela seu sua seus suas ele ela
        eles elas você vocês nós eu lhe meu minha ao aos à às num numa entre sobre depois ainda então pode
        tem têm ter""".split()),
    "en": frozenset("""the a an of and or but to in on at by for with without from is are was were be been it
        this that these those which who what when where why how not no yes as if than then there their they
        he she we you i his her its our your my has have had will would can could should do does did also
        more most very about into after before""".split()),
    "es": frozenset("""el la los las un una unos unas de del al en por para con sin sobre que y o pero si no
        sí es son fue ser está están estaba también como más muy ya hasta hay cuando donde porque eso esto
        ese esa este esta su sus él ella ellos ellas usted nosotros yo le les lo mi entre después todavía
        entonces puede tiene""".split()),
    "fr": frozenset("""le la les un une des de du au aux en dans par pour avec sans sur sous que qui et ou
        mais si ne pas oui est sont était être été aussi comme plus très déjà il ils elle elles nous vous je
        son sa ses leur leurs ce cette ces cet quand où parce entre après encore alors peut avoir""".split()),
    "de": frozenset("""der die das den dem des ein eine einer eines einem einen und oder aber wenn nicht ja
        nein ist sind war waren sein mit ohne von zu zum zur in im auf an am für über unter bei nach vor aus
        auch wie mehr sehr schon noch bis es er sie wir ihr ich sich dass als wird werden hat haben kann""".split()),
    "it": frozenset("""il lo la i gli le un uno una di del della dei delle da dal dalla in nel nella con senza
        su sul sulla per tra fra che e o ma se non sì è sono era essere stato anche come più molto già fino
        quando dove perché questo questa quello quella suo sua suoi lui lei loro noi voi io ci mi ha hanno
        può""".split()),
}

_TOKEN = re.compile(r"[^\W\d_]+", re.UNICODE)


def identify_language(text: str, candidates: list[str], scripts: ScriptReport) -> LanguageReport:
    latin_share = next((s.share for s in scripts.scripts if s.script == "Latin"), 0.0)
    if not scripts.scripts or latin_share < 0.6:
        return LanguageReport(
            status="not_applicable",
            language=None,
            confidence=None,
            confidence_kind=CONFIDENCE_KIND,
            method=LANGUAGE_METHOD,
            basis_tokens=0,
            detail="Identificação de idioma disponível somente para texto predominantemente latino nesta versão.",
        )
    active = [c for c in candidates if c in FUNCTION_WORDS]
    tokens = [token.lower() for token in _TOKEN.findall(text)]
    membership: dict[str, int] = {}
    for lang in active:
        for word in FUNCTION_WORDS[lang]:
            membership[word] = membership.get(word, 0) + 1
    scores = {lang: 0.0 for lang in active}
    for token in tokens:
        holders = membership.get(token)
        if not holders:
            continue
        weight = 1.0 / holders
        for lang in active:
            if token in FUNCTION_WORDS[lang]:
                scores[lang] += weight
    ranked = sorted(scores.items(), key=lambda item: -item[1])
    evidence = sum(scores.values())
    candidates_out = [
        LanguageCandidate(language=lang, score=round(score / evidence, 4) if evidence else 0.0)
        for lang, score in ranked
    ]
    best_lang, best = ranked[0] if ranked else (None, 0.0)
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    if len(tokens) < MIN_TOKENS or best < MIN_EVIDENCE or (second and best / second < MIN_MARGIN):
        return LanguageReport(
            status="undetermined",
            language=None,
            confidence=None,
            confidence_kind=CONFIDENCE_KIND,
            method=LANGUAGE_METHOD,
            basis_tokens=len(tokens),
            candidates=candidates_out,
            detail="Evidência insuficiente ou ambígua para determinar o idioma.",
        )
    return LanguageReport(
        status="identified",
        language=best_lang,
        confidence=round(best / evidence, 4),
        confidence_kind=CONFIDENCE_KIND,
        method=LANGUAGE_METHOD,
        basis_tokens=len(tokens),
        candidates=candidates_out,
        detail=f"{LANGUAGE_NAMES_PT.get(best_lang, best_lang)} identificado por palavras-função.",
    )
