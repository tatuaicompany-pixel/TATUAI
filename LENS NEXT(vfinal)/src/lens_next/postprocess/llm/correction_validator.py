"""Validação independente das correções propostas pelo LLM (evidence-validator/1).

O LLM só PROPÕE. Uma proposta é aceita apenas quando:
1. o trecho original existe exatamente na janela enviada, em limites de palavra (nada inventado);
2. a alteração é pontual (no máximo `max_span_words` palavras; número de palavras varia no máximo 1);
3. não toca conteúdo protegido (números, medidas, fórmulas, códigos, URLs, e-mails) e só toca siglas e nomes
   próprios com evidência local;
4. não cria nem altera dígitos (só remove dígitos confundidos com letras em palavras marcadas pela regra);
5. é PLAUSÍVEL como erro de OCR (classe de edição): só espaços, só acentos, confusão visual de caracteres
   (l/t/i/1, rn/m, cl/d, 0/o, c/e…), ou edição mínima com evidência local;
6. há evidência: regra local, baixa confiança do OCR, confusão visual, só acentos, ou a forma corrigida aparece
   em outro ponto do documento. A "confiança" do LLM nunca é usada.
Na dúvida, prevalece o texto original.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field

from .config import GroqConfig
from .correction_strategy import Window
from .schemas import LlmProposal
from .text_analyzer import TextAnalysis, Token

VALIDATOR_VERSION = "evidence-validator/1"

HARD_PROTECTED = {"number", "measure", "url", "email", "formula", "code"}
SOFT_PROTECTED = {"acronym", "proper_name"}

# Palavras funcionais curtas: juntar/separar uma delas muda o sentido ("a gente" ≠ "agente").
FUNCTION_WORDS = frozenset("""
a o e é as os um uma uns umas de da do das dos em no na nos nas ao aos à às por pelo pela pelos pelas para pra
com sem que se ou mas nem já não sim só há eu tu ele ela nós vós eles elas me te lhe lhes nos vos seu sua seus
suas meu minha meus minhas teu tua num numa dum duma este esta isto esse essa isso aquele aquela aquilo quem
qual quais onde como quando mais menos muito pouco bem mal até sob sobre entre após ante desde cada todo toda
the of and to in on at by for is it as an or be
""".split())

# Palavras frequentes do português (lista genérica, escrita para este módulo). Se o OCR produziu uma delas, a palavra
# é válida por si: trocá-la por "confusão visual" (ex.: "lei" → "lci", "final" → "finai") só com evidência local.
COMMON_WORDS = FUNCTION_WORDS | frozenset("""
ano anos dia dias mês meses vez vezes hora horas tempo vida mundo casa lei leis final forma parte partes caso casos
grande grandes novo nova novos novas outro outra outros outras mesmo mesma todos todas ainda também assim então
depois antes sempre nunca hoje agora aqui ali lá tudo nada algo algum alguma alguns algumas nenhum nenhuma
país estado governo cidade pessoa pessoas homem mulher filho filha pai mãe família trabalho sistema empresa
projeto processo dados valor nome número grupo área ponto lugar momento questão problema direito social público
pública nacional federal geral maior menor melhor pior primeiro primeira segundo segunda último última próximo
ser ter estar fazer poder dizer dar ver ir vir saber querer ficar deve devem pode podem foi foram era eram são
está estão tem têm faz fazem diz vai vão vem vêm seria será serão sido feito feita contra durante segundo além
porque porém pois logo enquanto embora caso nível base fim meio lado vez texto livro obra estudo análise
resultado resultados total parte relação sentido conta conto fato fatos tipo tipos modo meio ordem acordo
água terra rio mar sol luz cor dor voz paz fé mão olho olhos pé cabeça corpo boca rua sala mesa porta janela
escola aluno aluna alunos professor professora curso aula aulas lado linha linhas página páginas folha nota
data ano lei rei mal sal tal qual cada mil cem dez dois duas três quatro cinco seis sete oito nove
""".split())

_MULTI_CONFUSIONS = (("rn", "m"), ("cl", "d"), ("vv", "w"))
_SINGLE_CONFUSIONS = str.maketrans({
    "0": "o", "1": "l", "i": "l", "|": "l", "!": "l", "t": "l", "f": "l", "j": "l",
    "5": "s", "$": "s", "8": "b", "6": "b", "9": "g", "2": "z", "e": "c",
    ",": ".", ";": ":",
    "“": '"', "”": '"', "„": '"', "«": '"', "»": '"',
    "‘": "'", "’": "'", "`": "'", "´": "'",
    "–": "-", "—": "-",
})


def strip_diacritics(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch))


_SINGLE_WITHOUT_E = {k: v for k, v in _SINGLE_CONFUSIONS.items() if k != ord("e")}


def _multi(value: str) -> str:
    for a, b in _MULTI_CONFUSIONS:
        value = value.replace(a, b)
    return value


def visual_skeletons(text: str) -> set[str]:
    """Formas canônicas que igualam caracteres que o OCR costuma confundir.

    Duas ordens de aplicação: confusões de 2 letras antes (rn→m, cl→d) e depois das de 1 letra ("cia" lido como
    "cla" só vira "cl→d" depois de i→l). A troca e→c fica sempre por último, para não criar "cl" artificial.
    """

    value = strip_diacritics(unicodedata.normalize("NFC", text).lower())
    first = _multi(value).translate(_SINGLE_CONFUSIONS)
    second = _multi(value.translate(_SINGLE_WITHOUT_E)).translate(_SINGLE_CONFUSIONS)
    return {"".join(first.split()), "".join(second.split())}


def visual_skeleton(text: str) -> str:
    return sorted(visual_skeletons(text))[0]


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def edit_class(original: str, corrected: str) -> str:
    o = unicodedata.normalize("NFC", original)
    c = unicodedata.normalize("NFC", corrected)
    if "".join(o.split()) == "".join(c.split()):
        return "whitespace_only"
    if o.lower() == c.lower():
        return "case_only"
    if strip_diacritics(o).lower() == strip_diacritics(c).lower():
        return "diacritic_only"
    if visual_skeletons(o) & visual_skeletons(c):
        return "visual_confusion"
    if levenshtein(o.lower(), c.lower()) <= 1:
        return "minor_edit"
    return "implausible"


@dataclass
class Verdict:
    accepted: bool
    code: str | None = None
    reason: str | None = None
    edit_class: str | None = None
    evidence: list[str] = field(default_factory=list)
    spans: list[tuple[int, int]] = field(default_factory=list)   # posições globais de cada ocorrência

    @classmethod
    def reject(cls, code: str, reason: str, *, edit: str | None = None, evidence: list[str] | None = None) -> "Verdict":
        return cls(False, code, reason, edit, evidence or [])


def _digits(text: str) -> list[str]:
    return [ch for ch in text if ch.isdigit()]


def _is_boundary(text: str, index: int) -> bool:
    return index < 0 or index >= len(text) or not text[index].isalnum()


class CorrectionValidator:
    def __init__(self, analysis: TextAnalysis, config: GroqConfig):
        self._analysis = analysis
        self._config = config
        self._claimed: list[tuple[int, int]] = []

    @property
    def claimed(self) -> list[tuple[int, int]]:
        return list(self._claimed)

    def _occurrences(self, window: Window, original: str) -> list[tuple[int, int]]:
        spans = []
        text = window.text
        position = text.find(original)
        while position != -1:
            end = position + len(original)
            if (_is_boundary(text, position - 1) or not original[0].isalnum()) and \
                    (_is_boundary(text, end) or not original[-1].isalnum()):
                spans.append((window.start + position, window.start + end))
            position = text.find(original, position + 1)
        return spans

    def _evidence(self, tokens: list[Token], corrected: str, klass: str) -> list[str]:
        evidence: list[str] = []
        for token in tokens:
            for rule in token.local_rules:
                tag = f"regra:{rule}"
                if tag not in evidence:
                    evidence.append(tag)
        if any(t.low_confidence for t in tokens):
            evidence.append("confianca_ocr_baixa")
        if klass == "visual_confusion":
            evidence.append("confusao_visual_ocr")
        if klass == "diacritic_only":
            evidence.append("somente_acentuacao")
        words = [w.strip(".,;:!?…\"'“”‘’()[]{}").lower() for w in corrected.split()]
        content = [w for w in words if len(w) >= 3 and w not in FUNCTION_WORDS]
        if content and all(self._analysis.doc_words.get(w, 0) > 0 for w in content):
            evidence.append("forma_presente_no_documento")
        return evidence

    def validate(self, proposal: LlmProposal, window: Window) -> Verdict:
        original = unicodedata.normalize("NFC", proposal.original)
        corrected = unicodedata.normalize("NFC", proposal.corrected)
        config = self._config
        if not original.strip():
            return Verdict.reject("empty_original", "Trecho original vazio.")
        if not corrected.strip():
            return Verdict.reject("removes_content", "A correção removeria o trecho (remoção de conteúdo não é permitida).")
        if original == corrected:
            return Verdict.reject("no_change", "A proposta não altera o texto.")
        if any(ch in original + corrected for ch in "\n\r\t"):
            return Verdict.reject("structure_change", "A correção atravessa linhas ou altera a estrutura do texto.")
        o_words, c_words = original.split(), corrected.split()
        if len(o_words) > config.max_span_words:
            return Verdict.reject("span_too_long", f"Trecho com mais de {config.max_span_words} palavras: isso é reescrita, não correção pontual.")
        if abs(len(c_words) - len(o_words)) > 1 or len(c_words) > config.max_span_words + 1:
            return Verdict.reject("word_count_change", "A correção acrescenta ou remove palavras.")
        spans = self._occurrences(window, proposal.original) or self._occurrences(window, original)
        if not spans:
            return Verdict.reject("original_not_found", "O trecho original não existe no texto enviado (possível alucinação).")
        for a, b in spans:
            if any(a < cb and b > ca for ca, cb in self._claimed):
                return Verdict.reject("overlapping_edit", "Sobrepõe outra correção já aceita.")
        tokens = [t for a, b in spans for t in self._analysis.tokens_in(a, b) if t.core]
        if any(not t.eligible for t in tokens):
            return Verdict.reject("ineligible_provenance", "O trecho não é de origem OCR (nativo ou derivado).")
        hard = sorted({t.protected for t in tokens if t.protected in HARD_PROTECTED})
        if hard:
            return Verdict.reject(f"protected_{hard[0]}", f"Conteúdo protegido ({', '.join(hard)}) não é corrigido.")
        interior_digit = any("digit_in_word" in t.rules for t in tokens)
        final_digit = any("digit_at_word_end" in t.rules for t in tokens)
        flagged_digit = interior_digit or final_digit
        o_digits, c_digits = _digits(original), _digits(corrected)
        if final_digit and not interior_digit and o_digits != c_digits and len(corrected) != len(original):
            # dígito no fim só pode ser TROCADO por letra parecida ("Federa1" → "Federal"); apagá-lo perderia, por
            # exemplo, o número de uma nota de rodapé
            return Verdict.reject("changes_number", "O dígito no fim da palavra só pode ser substituído por uma letra "
                                                    "parecida, nunca removido.")
        if c_digits and (not o_digits or sorted(c_digits) != sorted(o_digits)):
            if not set(c_digits) <= set(o_digits) or len(c_digits) > len(o_digits):
                return Verdict.reject("adds_digits", "A correção introduz ou altera números.")
        if o_digits != c_digits and not flagged_digit:
            return Verdict.reject("changes_number", "A correção altera dígitos sem evidência de confusão com letras.")
        klass = edit_class(original, corrected)
        distance = levenshtein(original.lower(), corrected.lower())
        if distance > max(2, math.ceil(0.4 * len(original))):
            return Verdict.reject("edit_too_large", "Alteração extensa demais para ser erro de reconhecimento.",
                                  edit=klass)
        evidence = self._evidence(tokens, corrected, klass)
        local = any(e.startswith("regra:") for e in evidence) or "confianca_ocr_baixa" in evidence
        if any(t.protected in SOFT_PROTECTED for t in tokens) and not local:
            return Verdict.reject("protected_name_without_evidence",
                                  "Nomes próprios e siglas só são corrigidos com evidência local de erro de OCR.",
                                  edit=klass, evidence=evidence)
        first_o = next((ch for ch in original if ch.isalpha()), "")
        first_c = next((ch for ch in corrected if ch.isalpha()), "")
        if first_o and first_c and first_o.isupper() != first_c.isupper() and not any(
                "case_noise" in t.rules for t in tokens):
            return Verdict.reject("case_change", "A correção muda a capitalização inicial sem evidência.",
                                  edit=klass, evidence=evidence)
        if klass == "implausible":
            return Verdict.reject("not_an_ocr_error",
                                  "A alteração não corresponde a um erro típico de reconhecimento (reescrita, sinônimo "
                                  "ou mudança de conteúdo); o original é mantido.", edit=klass, evidence=evidence)
        if klass == "case_only" and not any("case_noise" in t.rules for t in tokens):
            return Verdict.reject("case_change", "Mudança só de maiúsculas/minúsculas sem evidência.", edit=klass,
                                  evidence=evidence)
        if klass in ("visual_confusion", "minor_edit") and not local and self._analysis.profile == "pt":
            plain = [w.strip(".,;:!?…\"'“”‘’()[]{}").lower() for w in o_words]
            if any(w in COMMON_WORDS for w in plain):
                return Verdict.reject("common_word_without_evidence",
                                      "A palavra original é uma palavra comum e válida; trocá-la exige evidência local "
                                      "de erro de OCR.", edit=klass, evidence=evidence)
        if klass == "minor_edit" and not local:
            return Verdict.reject("implausible_without_evidence",
                                  "Edição que não é confusão visual típica de OCR e não tem evidência local "
                                  "(regra ou baixa confiança).", edit=klass, evidence=evidence)
        if klass == "whitespace_only" and not local:
            # separar uma palavra exige evidência local ("agente" → "a gente" muda o sentido);
            # juntar fragmentos é aceito se a forma unida aparece no documento ou nenhum fragmento é palavra funcional
            parts = [w.strip(".,;:!?…").lower() for w in o_words]
            if len(c_words) > len(o_words) or (
                    "forma_presente_no_documento" not in evidence and any(p in FUNCTION_WORDS for p in parts)):
                return Verdict.reject("segmentation_without_evidence",
                                      "Separar ou juntar palavras pode mudar o sentido; falta evidência local.",
                                      edit=klass, evidence=evidence)
            if "forma_presente_no_documento" not in evidence:
                evidence.append("fragmentos_sem_sentido_isolado")
        if config.require_local_evidence and not local:
            return Verdict.reject("missing_local_evidence",
                                  "Modo estrito: exige regra local ou baixa confiança do OCR.", edit=klass,
                                  evidence=evidence)
        if not evidence:
            return Verdict.reject("missing_evidence", "Sem evidência suficiente; o original é mantido.", edit=klass)
        self._claimed.extend(spans)
        return Verdict(True, edit_class=klass, evidence=evidence, spans=spans)


def global_integrity(raw: str, final: str, accepted: int, analysis: TextAnalysis) -> str | None:
    """Verificação final (defesa em profundidade). Devolve o motivo da falha ou None."""

    if raw.count("\n") != final.count("\n"):
        return "A quantidade de linhas mudou."
    raw_words, final_words = len(raw.split()), len(final.split())
    if abs(raw_words - final_words) > accepted:
        return "A quantidade de palavras mudou além das correções aceitas."
    if raw and abs(len(final) - len(raw)) > max(20, 0.1 * len(raw)):
        return "O tamanho do texto mudou além do esperado."
    protected_numbers = [t.core for t in analysis.tokens if t.protected in HARD_PROTECTED]
    remaining = final
    for value in protected_numbers:
        index = remaining.find(value)
        if index == -1:
            return "Conteúdo protegido (número, fórmula, código ou endereço) não foi preservado."
        remaining = remaining[:index] + remaining[index + len(value):]
    raw_numbers = re.findall(r"\d+(?:[.,]\d+)*", raw)
    final_numbers = re.findall(r"\d+(?:[.,]\d+)*", final)
    if len(final_numbers) > len(raw_numbers):
        return "Números novos apareceram no texto."
    return None


__all__ = ["CorrectionValidator", "FUNCTION_WORDS", "VALIDATOR_VERSION", "Verdict", "edit_class",
           "global_integrity", "levenshtein", "strip_diacritics", "visual_skeleton"]
