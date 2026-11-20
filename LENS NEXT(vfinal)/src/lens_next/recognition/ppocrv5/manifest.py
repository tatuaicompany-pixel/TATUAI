"""Manifesto fixado dos modelos PP-OCRv5 mobile (ONNX oficial do PaddlePaddle) e catálogo de reconhecedores.

Fonte única de verdade sobre QUAIS pesos o LENS NEXT usa e DE ONDE eles vêm:

* repositórios oficiais `PaddlePaddle/<modelo>_onnx` no Hugging Face (licença Apache-2.0 declarada no cartão);
* revisão Git fixada (commit) — o download nunca segue `main`;
* SHA256 e tamanho de cada arquivo — verificados no download e pelo lançador a cada início.

Verificação do catálogo oficial (2026-11-04): página "PP-OCRv5 Multilingual Text Recognition" de paddleocr.ai e API
do Hugging Face (autor PaddlePaddle). Ver docs/ai/model-registry.md.

`documented_accuracy` é a acurácia declarada pelo fornecedor no conjunto dele — **não** é métrica medida pelo
LENS NEXT. Métricas medidas ficam em docs/ai/language-coverage.md.
"""

from __future__ import annotations

from dataclasses import dataclass

HF_BASE = "https://huggingface.co"
FILES = ("inference.onnx", "inference.yml")


@dataclass(frozen=True)
class FileSpec:
    sha256: str
    size: int


@dataclass(frozen=True)
class ModelSpec:
    id: str
    role: str  # "det" | "rec" | "textline_ori" | "doc_ori"
    repo: str
    revision: str
    files: dict[str, FileSpec]
    license: str = "Apache-2.0"

    def url(self, filename: str) -> str:
        return f"{HF_BASE}/{self.repo}/resolve/{self.revision}/{filename}"

    @property
    def size_bytes(self) -> int:
        return sum(spec.size for spec in self.files.values())


def _spec(model_id: str, role: str, revision: str, onnx: tuple[str, int], yml: tuple[str, int]) -> ModelSpec:
    return ModelSpec(
        id=model_id, role=role, repo=f"PaddlePaddle/{model_id}_onnx", revision=revision,
        files={"inference.onnx": FileSpec(*onnx), "inference.yml": FileSpec(*yml)},
    )


MODELS: dict[str, ModelSpec] = {spec.id: spec for spec in (
    _spec("PP-OCRv5_mobile_det", "det", "e6f4fa85f00e168c862bc462aebca69eef9b3d3d",
          ("a431985659dc921974177a95adcfbb90fd9e51989a5e04d70d0b75f597b6e61d", 4826518),
          ("98069072e1b6b37d727fd9d9f11725faa46d6ea0de012f2ed26caea011c37699", 903)),
    _spec("PP-LCNet_x0_25_textline_ori", "textline_ori", "aea1f18d97338aaf84b463f90192f2820524a00a",
          ("94a6a0a0425f2b5f08b5df72086f2d72abe40f1d22f6d12d2cd83674f11f2ff3", 1019454),
          ("d9a0a3fc7c5c0ae416dbb565d63a32cb4692f05aee1bf7b677b9dd571adaa759", 736)),
    _spec("PP-LCNet_x1_0_doc_ori", "doc_ori", "7330ab7039123e46af2dc03154b9969aa412c61d",
          ("af9a0a4f317ff0709ce752067807f819cb15d883f8ecad89f28df1c6ee2d9c92", 6788069),
          ("9e195eb729a8173588cd0e8a852c8b373aa606e79e77b4ac7d8346f5426caf26", 766)),
    _spec("PP-OCRv5_mobile_rec", "rec", "ed152b8b495f84de93cda5709d768548a9127622",
          ("da72dc72ca4dc220df0dfde68c1dedc31c58d3e76a25871122e5056227d50092", 16534782),
          ("5dfeb2777f6d0db8177d8128a8acfcf6e6276dc4ac73ea3bf0dc06d6a5e85d8e", 148345)),
    _spec("latin_PP-OCRv5_mobile_rec", "rec", "89d3a50e2c27e2e7cceeab0e944c25c807d5db4f",
          ("7888113072263cb471b93f66dd5e2ad70548dc526fa1ace760d0d973dd121498", 8042023),
          ("0bbe984570f597af3638e50bdf2e8276f3ab26a61966096538b3b0d1849f5c84", 6817)),
    _spec("en_PP-OCRv5_mobile_rec", "rec", "3fafbc3b5dcf93dd72add9f48368be8a3a2cd33b",
          ("b5f833dfc5d0eb71da397b4efa06ebeee9b431b690a47d6af40d77d8eabc557f", 7848423),
          ("27e91d0582f40168aa218303c76e184bc78fa7a5d105aad0cfbad8458b441067", 3964)),
    _spec("cyrillic_PP-OCRv5_mobile_rec", "rec", "2cef88145434beb8afa9dd82d77d799eb1ad7b29",
          ("5371ee1ddaa7983cc62d0818d99e982b6804638c85e4f960d59a574094e172e5", 8048799),
          ("5c76cc91fa98410178a09f498db10050d0ec1634a660053d3005ab7be581f501", 6991)),
    _spec("eslav_PP-OCRv5_mobile_rec", "rec", "9a32171fc5718746875e1a261818884517975013",
          ("b3018ef2b09a0250b6e0c8e871c927098363e5fd4df890cc68e8358eb0aaf1bd", 7887627),
          ("025039bac23eb4a308efcefa4d58eab3af440767815c6ba6938468bf6353ee5a", 4538)),
    _spec("el_PP-OCRv5_mobile_rec", "rec", "8152b89d2ee0e1d4c92decab75fe75e5e3d836b6",
          ("2acf17fcaea2bc81b878e311e6263b8885f48bb03796f75f9f30ed3242bbaa6d", 7808735),
          ("17d85b2fe2d2f24cd4ab07bcbc33e0c126859b956ced36e281dc65e2d0c1f0bf", 3317)),
    _spec("arabic_PP-OCRv5_mobile_rec", "rec", "14aaedcd75825982689ecf5cd64ab33ee083215a",
          ("799113ebf267fbe742deb99eb36e8d42c9ddc5291ceacf92add41b4d52a59110", 7998947),
          ("21368419e6c016c31db55d316d59e11c128e1913e6e6fe10287084710043d3a6", 6165)),
    _spec("devanagari_PP-OCRv5_mobile_rec", "rec", "251aec19e36739540d35e2cc943f6aa7503b98e5",
          ("cb789212ce96c69d3e74728ae4309d179281d68cb3945d0616b67cafab41c986", 7912311),
          ("9bd172dd26440c8ce94d1cde5d5baea6aefdc7cf3c5c8492e0beedef656d4e54", 5027)),
    _spec("ta_PP-OCRv5_mobile_rec", "rec", "0db89798af0d5218fad9ea7ace0557526e9077f1",
          ("c6d2b682d2a0ea4cb1fccdba295976f93fd439964d16cdc666cadef531accbee", 7885691),
          ("88a28f5a1bb30cabe38a0985cb5e6619fa4f0c7c78e57a08274674228c5219a6", 4579)),
    _spec("te_PP-OCRv5_mobile_rec", "rec", "f1197c83430241c58c64b0952b3a80366d04eeba",
          ("8238bfc46d4cffe720ed6706e3842802467343497428693ff2bfb4e6b3caa36b", 7898759),
          ("acebbe53f1831bf28ddfed75aedf58225d7aa5d09100c1d5a9140a2a53b137ce", 4795)),
    _spec("th_PP-OCRv5_mobile_rec", "rec", "1d4adbbafb1034a2fd6618498575b81ea7b69f69",
          ("27618be66018f8598ac0a526a593f9f1cebf794e7eded93428e8fb016e537f5f", 7891015),
          ("f6ba7fefc38ca1ff398ddafa75d67d16e0b3757c4e6c833adffee98a981766c9", 4667)),
    _spec("korean_PP-OCRv5_mobile_rec", "rec", "5c6f574b8e2230adf4287b33e736d71b9fabd28e",
          ("92f0b7785e64fc9090106a241cf4c1eb97472824558272751b88a2a4476d3a08", 13418787),
          ("f757fa1c40e99edcf27e9cce879b93eb2a51fa46f5ef39095689b8c37dd75998", 96039)),
)}

DET_MODEL = "PP-OCRv5_mobile_det"
TEXTLINE_ORI_MODEL = "PP-LCNet_x0_25_textline_ori"
DOC_ORI_MODEL = "PP-LCNet_x1_0_doc_ori"


@dataclass(frozen=True)
class RecognizerSpec:
    """Um reconhecedor oficial e as escritas que ele cobre.

    `native_scripts`: escritas Unicode (UAX #24, nomes em inglês) cuja presença na saída conta como
    evidência a favor deste reconhecedor na identificação automática. Todos os dicionários oficiais incluem
    também latim básico (A–Z) e dígitos; a saída nessas escritas NÃO conta como evidência, senão qualquer
    reconhecedor "venceria" um texto latino.
    """

    key: str
    model_id: str
    label: str
    native_scripts: frozenset[str]
    languages: str
    documented_accuracy: float | None
    direction: str = "ltr"
    auto: bool = True  # participa da identificação automática
    note: str = ""
    # Evidência mínima (cobertura da página) para declarar a escrita "identificada". Calibrada SÓ na partição A da
    # triagem (lab/ppocrv5): separa páginas legítimas de escritas sem reconhecedor lidas por este modelo
    # (ex.: armênio lido pelo latino ≤ 0,59; latim legítimo ≥ 0,97). Heurística, não probabilidade.
    min_evidence: float = 0.80


RECOGNIZERS: dict[str, RecognizerSpec] = {spec.key: spec for spec in (
    RecognizerSpec("latin", "latin_PP-OCRv5_mobile_rec", "Latina", frozenset({"Latin"}),
                   "português, espanhol, francês, alemão, italiano, holandês, polonês, turco, vietnamita e outros "
                   "(47 idiomas de escrita latina segundo o fornecedor)", 84.7, min_evidence=0.85),
    RecognizerSpec("en", "en_PP-OCRv5_mobile_rec", "Inglês (modelo dedicado)", frozenset({"Latin"}),
                   "inglês", 85.25, auto=False,
                   note="Somente por escolha manual: sem diacríticos (á, ç, ã…) no dicionário.", min_evidence=0.85),
    RecognizerSpec("cjk", "PP-OCRv5_mobile_rec", "Chinês e japonês (Han, kana)",
                   frozenset({"Han", "Hiragana", "Katakana", "Bopomofo"}),
                   "chinês simplificado, chinês tradicional, japonês, pinyin e inglês", 81.29,
                   note="Modelo principal do PP-OCRv5 (5 tipos de texto)."),
    RecognizerSpec("korean", "korean_PP-OCRv5_mobile_rec", "Coreana (Hangul)", frozenset({"Hangul"}),
                   "coreano e inglês", 88.0, min_evidence=0.60),
    RecognizerSpec("cyrillic", "cyrillic_PP-OCRv5_mobile_rec", "Cirílica", frozenset({"Cyrillic"}),
                   "russo, ucraniano, bielorrusso, búlgaro, sérvio (cirílico), macedônio, cazaque, mongol e outros "
                   "(34 idiomas segundo o fornecedor)", 80.27),
    RecognizerSpec("eslav", "eslav_PP-OCRv5_mobile_rec", "Cirílica — eslavo oriental", frozenset({"Cyrillic"}),
                   "russo, bielorrusso, ucraniano e inglês", 81.6, auto=False,
                   note="Somente por escolha manual; a identificação automática usa o modelo cirílico amplo."),
    RecognizerSpec("greek", "el_PP-OCRv5_mobile_rec", "Grega", frozenset({"Greek"}), "grego e inglês", 89.28),
    RecognizerSpec("arabic", "arabic_PP-OCRv5_mobile_rec", "Árabe", frozenset({"Arabic"}),
                   "árabe, persa, urdu, uigur, pachto, curdo, sindi, balúchi e inglês", 81.27, direction="rtl",
                   min_evidence=0.60),
    RecognizerSpec("devanagari", "devanagari_PP-OCRv5_mobile_rec", "Devanágari", frozenset({"Devanagari"}),
                   "hindi, marati, nepalês, sânscrito, maithili, bhojpuri, konkani e outros", 84.96, min_evidence=0.45),
    RecognizerSpec("tamil", "ta_PP-OCRv5_mobile_rec", "Tâmil", frozenset({"Tamil"}), "tâmil e inglês", 94.2),
    RecognizerSpec("telugu", "te_PP-OCRv5_mobile_rec", "Télugo", frozenset({"Telugu"}), "télugo e inglês", 87.65),
    RecognizerSpec("thai", "th_PP-OCRv5_mobile_rec", "Tailandesa", frozenset({"Thai"}), "tailandês e inglês", 82.68),
)}

AUTO_RECOGNIZERS: tuple[str, ...] = tuple(key for key, spec in RECOGNIZERS.items() if spec.auto)

# Escritas pedidas no escopo SEM reconhecedor convencional oficial do PaddleOCR (verificado em 2026-11-04).
# Não são anunciadas como suportadas. O PaddleOCR-VL (VLM) cobre algumas, mas está fora do escopo de OCR
# convencional e pode gerar texto não presente na imagem.
UNSUPPORTED_SCRIPTS: dict[str, str] = {
    "Hebrew": "Hebraica", "Bengali": "Bengali", "Armenian": "Armênia", "Georgian": "Georgiana",
    "Ethiopic": "Etiópica (Ge'ez)", "Khmer": "Khmer", "Lao": "Laosiana",
}


# Estado de validação MEDIDO pelo LENS NEXT para cada reconhecedor (docs/ai/language-coverage.md).
# "validated": passou no critério do protocolo nas amostras disponíveis; "limited": funciona com limitações
# documentadas; "not_validated": sem evidência suficiente. Nunca derivar daqui suporte não medido.
#
# Fonte: triagem SINTÉTICA, partição C (confirmação, medida uma única vez), modo auto, critérios pré-registrados em
# docs/ai/language-coverage.md §1 — reports/ppocrv5/triage_C_20261104/report/. Não há corpus impresso real com GT
# para nenhuma escrita: "validada" significa "validada em triagem sintética". CER = micro, ponto de código NFC.
VALIDATION_SOURCE = "reports/ppocrv5/triage_C_20261104 (lnx-bench-1, triagem sintética, partição C)"
VALIDATION: dict[str, tuple[str, str]] = {
    "latin": ("validated",
              "Triagem sintética: CER 0,7% (limpa) e 0,8% (foto), 22 páginas, escrita certa em 100%. Exceção medida: "
              "vietnamita NÃO é suportado — o dicionário oficial não tem 90 das 96 letras vietnamitas com diacrítico "
              "(CER 11,6–13,0%)."),
    "cyrillic": ("validated", "Triagem sintética: CER 0,1% (limpa) e 0,2% (foto), 12 páginas (ru, uk, bg, sr, kk, mn), "
                              "escrita certa em 100%."),
    "greek": ("validated", "Triagem sintética: CER 0,4% (limpa) e 0,0% (foto); amostra pequena (2 páginas)."),
    "thai": ("validated",
             "Triagem sintética: CER 0,9% (limpa) e 0,0% (foto), 4 páginas. Atenção: texto laosiano (sem modelo) é "
             "lido por este reconhecedor e pode sair como tailandês identificado."),
    "tamil": ("validated", "Triagem sintética: CER 1,4% (limpa) e 0,0% (foto); amostra mínima (1 página)."),
    "cjk": ("limited", "Triagem sintética: CER 2,9% (limpa) e 2,1% (foto), 5 páginas; japonês 0%, chinês 4,5–9,1% "
                       "(trocas de ideogramas e pontuação)."),
    "devanagari": ("limited",
                   "Triagem sintética: CER 2,2% (limpa) e 1,3% (foto), 5 páginas (hi, mr, ne); erros em conjuntos e "
                   "sinais vocálicos. Atenção: texto bengali (sem modelo) é lido por este reconhecedor e pode sair "
                   "como devanágari identificado."),
    "korean": ("limited", "Triagem sintética: CER 0,0% (limpa) e 8,8% (foto), 2 páginas; na foto, espaços entre "
                          "palavras se perdem."),
    "telugu": ("limited", "Triagem sintética: CER 5,1% nas duas variantes; amostra mínima (1 página); perde "
                          "consoantes subscritas (ex.: గ్రం → గం)."),
    "arabic": ("limited",
               "Triagem sintética: CER 10,7% (limpa) e 16,3% (foto), 8 páginas. Árabe 4,7%/11,8%, persa 4,5%/11,6%, "
               "urdu 29%/30% (letras próprias do urdu trocadas). O modelo omite algarismos ocidentais e a pontuação "
               "final em linhas árabes."),
    "en": ("not_validated", "Só por escolha manual; não entra na identificação automática medida."),
    "eslav": ("not_validated", "Só por escolha manual; não entra na identificação automática medida."),
}

# Idiomas que o fornecedor associa a um reconhecedor, mas cujo resultado MEDIDO não permite anunciá-los como
# suportados, e escritas sem modelo que um reconhecedor vizinho lê como se fossem dele. Exibidos na API.
LANGUAGE_LIMITS: tuple[dict[str, str], ...] = (
    {"language": "vi", "label": "Vietnamita", "recognizer": "latin", "status": "unsupported",
     "detail": "O dicionário do latin_PP-OCRv5_mobile_rec tem 6 das 96 letras vietnamitas com diacrítico; as demais "
               "somem da saída (ex.: 'viện' → 'vin'). Nenhum reconhecedor PP-OCRv5 mobile as contém."},
    {"language": "ur", "label": "Urdu", "recognizer": "arabic", "status": "not_validated",
     "detail": "CER 29–30% na triagem sintética: ہ ے ں e outras letras próprias do urdu saem como letras árabes."},
    {"language": "bn", "label": "Bengali / assamês", "recognizer": "devanagari", "status": "misidentified",
     "detail": "Sem reconhecedor oficial. Medido: a página sai como devanágari 'identificado' (CER ~85%)."},
    {"language": "lo", "label": "Laosiano", "recognizer": "thai", "status": "misidentified",
     "detail": "Sem reconhecedor oficial. Medido: a página sai como tailandês 'identificado' (CER ~93%)."},
)


def model_ids_for(recognizer_keys: tuple[str, ...] | list[str]) -> list[str]:
    return [RECOGNIZERS[key].model_id for key in recognizer_keys]


def all_model_ids() -> list[str]:
    return list(MODELS)
