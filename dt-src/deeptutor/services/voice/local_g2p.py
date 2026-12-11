"""Clean-room commercial-safe bilingual G2P for Kokoro-82M-v1.1-zh-ONNX.

Strictly zero GPL/LGPL/AGPL dependencies:
- NEVER imports ``misaki.en``, ``spacy``, ``num2words``, ``espeak``, or ``phonemizer``.
- Uses pure-Python English number/ordinal/decimal verbalization + curated STEM lexicon
  + optional Apache-2.0 ``us_gold.json`` / ``us_silver.json`` table lookup + deterministic
  grapheme-to-phoneme rules.
- For Mandarin Chinese: uses ``misaki.zh.ZHG2P(version="1.1", en_callable=clean_en_g2p)``
  when the MIT/Apache-2.0 ``deeptutor_voice_vendor`` stack is installed, otherwise maps
  via ``pypinyin`` (if available) or a compact clean-room fallback directly into Kokoro
  v1.1-zh's 172-token Bopomofo/IPA alphabet.
"""

from __future__ import annotations

from functools import lru_cache
import importlib.util
import json
from pathlib import Path
import re

# Curated bilingual STEM & everyday English pronunciations in Kokoro Misaki IPA
_STEM_EN_LEXICON: dict[str, str] = {
    # STEM proper nouns & core technical vocabulary
    "eigen": "ˈIɡən",
    "eigenvalue": "ˈIɡənvˌælju",
    "eigenvalues": "ˈIɡənvˌæljuz",
    "eigenvector": "ˈIɡənvˌɛktɚ",
    "eigenvectors": "ˈIɡənvˌɛktɚz",
    "cauchy": "kOʃˈi",
    "relu": "ɹˈɛlu",
    "latex": "lˈAtɛk",
    "fourier": "fˈʊɹiA",
    "euler": "ˈYlɚ",
    "gauss": "ɡˈWs",
    "gaussian": "ɡˈWsiən",
    "laplace": "ləplˈɑs",
    "bayes": "bˈAz",
    "bayesian": "bˈAziən",
    "taylor": "tˈAlɚ",
    "riemann": "ɹˈimɑn",
    "hilbert": "hˈɪlbɚt",
    "banach": "bˈɑnɑk",
    "jacobian": "ʤəkˈObiən",
    "hessian": "hˈɛʃən",
    "lagrangian": "ləɡɹˈɑnʤiən",
    "hamiltonian": "hˌæməltˈOniən",
    "pytorch": "pˈItɔɹʧ",
    "python": "pˈIθɑn",
    "numpy": "nˈʌmpI",
    "sympy": "sˈɪmpI",
    "scipy": "sˈIpI",
    "matrix": "mˈAtɹɪks",
    "matrices": "mˈAtɹəsˌiz",
    "vector": "vˈɛktɚ",
    "vectors": "vˈɛktɚz",
    "tensor": "tˈɛnsɚ",
    "scalar": "skˈAlɚ",
    "integral": "ˈɪntəɡɹəl",
    "integrals": "ˈɪntəɡɹəlz",
    "derivative": "dəɹˈɪvətɪv",
    "derivatives": "dəɹˈɪvətɪvz",
    "gradient": "ɡɹˈAdiənt",
    "divergence": "dIvˈɜɹʤəns",
    "theorem": "θˈɪɹəm",
    "lemma": "lˈɛmə",
    "proof": "pɹˈuf",
    "function": "fˈʌŋkʃən",
    "functions": "fˈʌŋkʃənz",
    "equation": "ɪkwˈAʒən",
    "equations": "ɪkwˈAʒənz",
    "formula": "fˈɔɹmjələ",
    "calculus": "kˈælkjələs",
    "algebra": "ˈælʤəbɹə",
    "linear": "lˈɪniɚ",
    "nonlinear": "nˌɑnlˈɪniɚ",
    "orthogonal": "ɔɹθˈɑɡənəl",
    "diagonal": "dIˈæɡənəl",
    "determinant": "dɪtˈɜɹmənənt",
    "transpose": "tɹænspˈOz",
    "inverse": "ˈɪnvɜɹs",
    "softmax": "sˈɔftmæks",
    "transformer": "tɹænsfˈɔɹmɚ",
    "attention": "ətˈɛnʃən",
    "entropy": "ˈɛntɹəpi",
    "probability": "pɹˌɑbəbˈɪləti",
    "variance": "vˈɛɹiəns",
    "mean": "mˈin",
    "value": "vˈælju",
    "limit": "lˈɪmɪt",
    "infinity": "ɪnfˈɪnəti",
    "alpha": "ˈælfə",
    "beta": "bˈAtə",
    "gamma": "ɡˈæmə",
    "delta": "dˈɛltə",
    "epsilon": "ˈɛpsəlɑn",
    "theta": "θˈAtə",
    "lambda": "lˈæmdə",
    "sigma": "sˈɪɡmə",
    "omega": "OmˈAɡə",
    "pi": "pˈI",
    "sine": "sˈIn",
    "cosine": "kˈOsIn",
    "tangent": "tˈænʤənt",
    "logarithm": "lˈɔɡɚˌɪðəm",
    "log": "lˈɔɡ",
    "lucern": "lˈusɚn",
    # High-frequency function/content words
    "a": "ə",
    "an": "æn",
    "the": "ðə",
    "and": "ænd",
    "or": "ɔɹ",
    "of": "ʌv",
    "to": "tu",
    "in": "ɪn",
    "on": "ɑn",
    "at": "æt",
    "by": "bI",
    "for": "fɔɹ",
    "with": "wɪð",
    "from": "fɹʌm",
    "is": "ɪz",
    "are": "ɑɹ",
    "was": "wʌz",
    "were": "wɜɹ",
    "be": "bi",
    "this": "ðɪs",
    "that": "ðæt",
    "these": "ðiz",
    "those": "ðOz",
    "it": "ɪt",
    "we": "wi",
    "you": "ju",
    "they": "ðA",
    "hello": "həlˈO",
    "world": "wˈɜɹld",
    "welcome": "wˈɛlkəm",
    "today": "tədˈA",
    "let": "lˈɛt",
    "us": "ʌs",
    "study": "stˈʌdi",
    "review": "ɹɪvjˈu",
    "key": "kˈi",
    "point": "pˈYnt",
    "points": "pˈYnts",
    "step": "stˈɛp",
    "equal": "ˈikwəl",
    "equals": "ˈikwəlz",
    "plus": "plˈʌs",
    "minus": "mˈInəs",
    "times": "tˈImz",
    "over": "ˈOvɚ",
    "squared": "skwˈɛɹd",
    "cubed": "kjˈubd",
    "root": "ɹˈut",
    "square": "skwˈɛɹ",
    "sum": "sˈʌm",
    "zero": "zˈɪɹO",
    "one": "wˈʌn",
    "two": "tˈu",
    "three": "θɹˈi",
    "four": "fˈɔɹ",
    "five": "fˈIv",
    "six": "sˈɪks",
    "seven": "sˈɛvən",
    "eight": "ˈAt",
    "nine": "nˈIn",
    "ten": "tˈɛn",
    "eleven": "ɪlˈɛvən",
    "twelve": "twˈɛlv",
    "thirteen": "θˈɜɹtin",
    "fourteen": "fˈɔɹtin",
    "fifteen": "fˈɪftin",
    "sixteen": "sˈɪkstin",
    "seventeen": "sˈɛvəntin",
    "eighteen": "ˈAtin",
    "nineteen": "nˈIntin",
    "twenty": "twˈɛnti",
    "thirty": "θˈɜɹti",
    "forty": "fˈɔɹti",
    "fifty": "fˈɪfti",
    "sixty": "sˈɪksti",
    "seventy": "sˈɛvənti",
    "eighty": "ˈAti",
    "ninety": "nˈInti",
    "hundred": "hˈʌndɹəd",
    "thousand": "θˈWzənd",
    "million": "mˈɪljən",
    "billion": "bˈɪljən",
    "first": "fˈɜɹst",
    "second": "sˈɛkənd",
    "third": "θˈɜɹd",
    "fourth": "fˈɔɹθ",
    "fifth": "fˈɪfθ",
    "negative": "nˈɛɡətɪv",
    "percent": "pɚsˈɛnt",
}

_ONES = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def number_to_english_words(value: str) -> str:
    """Clean-room pure-Python integer/decimal verbalizer (replaces LGPL num2words)."""
    raw = value.strip().replace(",", "")
    if not raw:
        return ""
    prefix = ""
    if raw.startswith("-"):
        prefix = "negative "
        raw = raw[1:]
    if "." in raw:
        whole, frac = raw.split(".", 1)
        whole_words = _int_to_en(int(whole)) if whole.isdigit() else whole
        frac_words = " ".join(_ONES[int(d)] for d in frac if d.isdigit())
        return f"{prefix}{whole_words} point {frac_words}".strip()
    if raw.isdigit():
        return f"{prefix}{_int_to_en(int(raw))}".strip()
    return value


def _int_to_en(n: int) -> str:
    if n < 0:
        return "negative " + _int_to_en(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        t, r = divmod(n, 10)
        return _TENS[t] if r == 0 else f"{_TENS[t]} {_ONES[r]}"
    if n < 1000:
        h, r = divmod(n, 100)
        return f"{_ONES[h]} hundred" if r == 0 else f"{_ONES[h]} hundred {_int_to_en(r)}"
    for unit, label in ((1_000_000_000, "billion"), (1_000_000, "million"), (1_000, "thousand")):
        if n >= unit:
            q, r = divmod(n, unit)
            head = f"{_int_to_en(q)} {label}"
            return head if r == 0 else f"{head} {_int_to_en(r)}"
    return " ".join(_ONES[int(d)] for d in str(n))


@lru_cache(maxsize=1)
def _load_optional_apache_en_dicts() -> dict[str, str]:
    """Load Apache-2.0 ``us_gold.json`` / ``us_silver.json`` if misaki package data exists.

    Reads only static JSON files — NEVER imports ``misaki.en``, ``spacy``, or ``num2words``.
    """
    merged: dict[str, str] = {}
    spec = importlib.util.find_spec("misaki")
    if spec and spec.submodule_search_locations:
        data_dir = Path(next(iter(spec.submodule_search_locations))) / "data"
        for fname in ("us_silver.json", "us_gold.json"):
            fpath = data_dir / fname
            if fpath.is_file():
                try:
                    raw = json.loads(fpath.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        for k, v in raw.items():
                            if isinstance(v, str):
                                merged[k.lower()] = v
                            elif isinstance(v, dict) and isinstance(v.get("DEFAULT"), str):
                                merged[k.lower()] = v["DEFAULT"]
                except (OSError, ValueError):
                    pass
    merged.update(_STEM_EN_LEXICON)
    return merged


def _rule_en_word_to_ipa(word: str) -> str:
    """Deterministic clean-room fallback for OOV English words."""
    w = word.lower()
    if len(w) == 1:
        letter_names = {
            "a": "A", "b": "bi", "c": "si", "d": "di", "e": "i", "f": "ɛf",
            "g": "ʤi", "h": "Aʧ", "i": "I", "j": "ʤA", "k": "kA", "l": "ɛl",
            "m": "ɛm", "n": "ɛn", "o": "O", "p": "pi", "q": "kju", "r": "ɑɹ",
            "s": "ɛs", "t": "ti", "u": "ju", "v": "vi", "w": "dʌbəlju",
            "x": "ɛks", "y": "wI", "z": "zi",
        }
        return letter_names.get(w, w)
    out: list[str] = []
    i = 0
    n = len(w)
    digraphs = {
        "tion": "ʃən", "sion": "ʒən", "ch": "ʧ", "sh": "ʃ", "th": "θ",
        "ph": "f", "ng": "ŋ", "qu": "kw", "ee": "i", "oo": "u",
        "ai": "A", "ay": "A", "ea": "i", "ou": "W", "ow": "O", "oi": "Y",
        "oy": "Y", "ck": "k", "er": "ɚ", "or": "ɔɹ", "ar": "ɑɹ",
    }
    singles = {
        "a": "æ", "b": "b", "c": "k", "d": "d", "e": "ɛ", "f": "f", "g": "ɡ",
        "h": "h", "i": "ɪ", "j": "ʤ", "k": "k", "l": "l", "m": "m", "n": "n",
        "o": "ɑ", "p": "p", "q": "k", "r": "ɹ", "s": "s", "t": "t", "u": "ʌ",
        "v": "v", "w": "w", "x": "ks", "y": "i", "z": "z",
    }
    while i < n:
        matched = False
        for size in (4, 2):
            sub = w[i : i + size]
            if sub in digraphs:
                out.append(digraphs[sub])
                i += size
                matched = True
                break
        if not matched:
            ch = w[i]
            if ch == "e" and i == n - 1 and n > 2:
                pass
            else:
                out.append(singles.get(ch, ch))
            i += 1
    return "".join(out)


_EN_TOKEN_RE = re.compile(r"-?\d+(?:\.\d+)?%?|[A-Za-z]+(?:'[A-Za-z]+)?|[^\sA-Za-z0-9]+")


def clean_en_g2p(text: str) -> str:
    """Convert English prose/STEM text into Kokoro Misaki IPA without LGPL/GPL packages."""
    if not text or not text.strip():
        return ""
    lex = _load_optional_apache_en_dicts()
    tokens: list[str] = []
    for match in _EN_TOKEN_RE.finditer(text):
        tok = match.group(0)
        if tok.endswith("%") and tok[:-1].replace(".", "", 1).lstrip("-").isdigit():
            words = f"{number_to_english_words(tok[:-1])} percent".split()
            tokens.extend(lex.get(w, _rule_en_word_to_ipa(w)) for w in words)
            continue
        if tok[0].isdigit() or (tok[0] == "-" and len(tok) > 1 and tok[1].isdigit()):
            words = number_to_english_words(tok).split()
            tokens.extend(lex.get(w, _rule_en_word_to_ipa(w)) for w in words)
            continue
        if tok[0].isalpha():
            low = tok.lower()
            if low in lex:
                tokens.append(lex[low])
            elif tok.isupper() and 2 <= len(tok) <= 4:
                tokens.append(" ".join(_rule_en_word_to_ipa(ch) for ch in low))
            else:
                tokens.append(_rule_en_word_to_ipa(low))
            continue
        # Map punctuation to Kokoro vocab punctuation
        punct = tok.strip()
        if punct in {".", ",", "!", "?", ";", ":"}:
            if tokens:
                tokens[-1] = tokens[-1] + punct
            else:
                tokens.append(punct)
    return " ".join(tokens)


# Pinyin initial -> Kokoro v1.1-zh Bopomofo mapping
_PINYIN_INITIAL_TO_BOPO: dict[str, str] = {
    "b": "ㄅ", "p": "ㄆ", "m": "ㄇ", "f": "ㄈ", "d": "ㄉ", "t": "ㄊ",
    "n": "ㄋ", "l": "ㄌ", "g": "ㄍ", "k": "ㄎ", "h": "ㄏ", "j": "ㄐ",
    "q": "ㄑ", "x": "ㄒ", "zh": "ㄓ", "ch": "ㄔ", "sh": "ㄕ", "r": "ㄖ",
    "z": "ㄗ", "c": "ㄘ", "s": "ㄙ",
}
_PINYIN_FINAL_TO_BOPO: dict[str, str] = {
    "a": "ㄚ", "o": "ㄛ", "e": "ㄜ", "ai": "ㄞ", "ei": "ㄟ", "ao": "ㄠ",
    "ou": "ㄡ", "an": "ㄢ", "en": "ㄣ", "ang": "ㄤ", "eng": "ㄥ", "er": "ㄦ",
    "i": "ㄧ", "u": "ㄨ", "v": "ㄩ", "ü": "ㄩ", "ia": "压", "ie": "ㄝ",
    "iao": "要", "iu": "又", "iou": "又", "ian": "言", "in": "阴", "iang": "阳",
    "ing": "应", "iong": "用", "ua": "穵", "uo": "我", "uai": "外", "ui": "为",
    "uei": "为", "uan": "万", "un": "文", "uen": "文", "uang": "王", "ong": "中",
    "ueng": "瓮", "ve": "月", "üe": "月", "van": "元", "üan": "元", "vn": "云",
    "ün": "云", "io": "ㄧㄛ",
}


def _pinyin_syllable_to_kokoro(syl: str) -> str:
    s = syl.strip().lower().replace("u:", "v").replace("ü", "v")
    if not s:
        return ""
    tone = "5"
    if s[-1] in "12345":
        tone = s[-1]
        s = s[:-1]
    if not s:
        return ""
    if s == "r":
        return f"ㄦ{tone}"
    if s in {"m", "n"}:
        return f"ㄣ{tone}"
    if s == "hm":
        return f"ㄏㄣ{tone}"
    # Handle zero-initial y/w conventions
    if s.startswith("y"):
        if s in {"yi", "yin", "ying"}:
            s = s[1:]
        elif s.startswith("yu"):
            s = "v" + s[2:]
        else:
            s = "i" + s[1:]
    elif s.startswith("w"):
        s = "u" if s == "wu" else "u" + s[1:]

    initial = ""
    for cand in ("zh", "ch", "sh"):
        if s.startswith(cand):
            initial = cand
            s = s[2:]
            break
    if not initial and s[0] in _PINYIN_INITIAL_TO_BOPO:
        initial = s[0]
        s = s[1:]

    if initial in {"j", "q", "x"} and s.startswith("u"):
        s = "v" + s[1:]
    if initial in {"zh", "ch", "sh", "r", "z", "c", "s"} and s == "i":
        return f"{_PINYIN_INITIAL_TO_BOPO[initial]}ㄭ{tone}"

    bopo_init = _PINYIN_INITIAL_TO_BOPO.get(initial, "")
    bopo_fin = _PINYIN_FINAL_TO_BOPO.get(s, _PINYIN_FINAL_TO_BOPO.get(s[:1], "ㄚ"))
    return f"{bopo_init}{bopo_fin}{tone}"


_ZH_PUNCT_MAP = str.maketrans({
    "，": ",", "。": ".", "！": "!", "？": "?", "；": ";", "：": ":", "、": ",",
    "（": "(", "）": ")", "「": "“", "」": "”", "《": "“", "》": "”", "—": "—",
})

_FALLBACK_PINYIN_GROUPS: dict[str, str] = {
    'a1': '阿', 'a5': '啊', 'ai2': '癌', 'ai3': '矮', 'ai4': '爱碍艾', 'an1': '安氨鞍', 'an3': '铵',
    'an4': '岸按暗案胺', 'ao1': '凹', 'ao2': '螯', 'ao4': '奥', 'ba1': '八叭巴', 'ba2': '拔', 'ba3': '把靶',
    'ba4': '坝爸', 'ba5': '吧', 'bai2': '白', 'bai3': '摆百', 'bai4': '拜败', 'ban1': '扳斑班般', 'ban3': '板版',
    'ban4': '伴办半拌', 'bang1': '帮', 'bang3': '绑', 'bang4': '棒', 'bao1': '包胞', 'bao2': '薄雹',
    'bao3': '保堡宝饱', 'bao4': '报暴爆鲍', 'bei1': '杯碑', 'bei3': '北', 'bei4': '倍备悖焙背被贝钡', 'ben1': '奔',
    'ben3': '本苯', 'beng1': '崩', 'beng4': '泵蹦', 'bi1': '逼', 'bi3': '吡彼比笔', 'bi4': '壁币弊必毕痹臂蔽避闭',
    'bian1': '编边', 'bian3': '扁', 'bian4': '便变辨辩遍', 'biao1': '标镖飙', 'biao3': '表', 'bie2': '别',
    'bin1': '宾', 'bing1': '冰', 'bing3': '丙', 'bing4': '并病', 'bo1': '剥拨播波玻', 'bo2': '伯博箔脖驳',
    'bo5': '卜', 'bu3': '哺捕补', 'bu4': '不布步簿部', 'ca1': '擦', 'cai1': '猜', 'cai2': '才材裁财',
    'cai3': '彩踩采', 'cai4': '菜蔡', 'can1': '参餐', 'can2': '残蚕', 'cang1': '仓舱', 'cang2': '藏',
    'cao1': '操糙', 'cao2': '槽', 'cao3': '草', 'ce4': '侧册厕测策', 'ceng2': '层', 'cha1': '叉差插',
    'cha2': '察查茶', 'chai1': '拆', 'chai2': '柴', 'chan3': '产阐', 'chang2': '偿尝常肠长', 'chang3': '厂场敞',
    'chang4': '畅', 'chao1': '抄超钞', 'chao2': '朝潮', 'che1': '车', 'che4': '彻撤', 'chen2': '尘晨沉陈',
    'chen4': '衬趁', 'cheng1': '撑称', 'cheng2': '乘呈城惩成承橙澄程诚', 'cheng4': '秤', 'chi1': '吃',
    'chi2': '持池迟驰', 'chi3': '侈尺齿', 'chi4': '斥炽赤', 'chong1': '充冲', 'chong2': '虫', 'chou1': '抽',
    'chou4': '臭', 'chu1': '出初', 'chu2': '厨除雏', 'chu3': '储楚础', 'chu4': '处触', 'chuan1': '川穿',
    'chuan2': '传船', 'chuan4': '串', 'chuang1': '疮窗', 'chuang2': '床', 'chuang3': '闯', 'chuang4': '创',
    'chui1': '吹', 'chui2': '垂锤', 'chun1': '春', 'chun2': '纯醇', 'chuo1': '戳', 'ci2': '瓷磁茨词雌',
    'ci3': '此', 'ci4': '刺次', 'cong1': '葱', 'cong2': '从', 'cou4': '凑', 'cu1': '粗', 'cu4': '促簇醋',
    'cui1': '催', 'cui4': '粹萃', 'cun1': '村', 'cun2': '存', 'cun4': '寸', 'cuo4': '措错', 'da1': '搭',
    'da2': '答达', 'da3': '打', 'da4': '大', 'dai4': '代带待怠袋', 'dan1': '丹单担', 'dan4': '但弹氮淡蛋',
    'dang1': '当', 'dang3': '挡', 'dang4': '档荡', 'dao1': '刀氘', 'dao3': '导岛', 'dao4': '倒到稻道',
    'de2': '得德', 'de5': '的', 'deng1': '灯登', 'deng3': '等', 'di1': '低堤滴', 'di2': '敌涤狄笛迪',
    'di3': '底抵', 'di4': '地弟棣第蒂递', 'dian1': '颠', 'dian3': '典点碘', 'dian4': '垫奠店殿淀电', 'diao1': '凋',
    'diao4': '吊掉调', 'die2': '叠迭', 'ding1': '丁叮钉', 'ding3': '顶', 'ding4': '啶定订', 'diu1': '丢',
    'dong1': '东冬', 'dong3': '懂', 'dong4': '冻动洞胨', 'dou1': '兜都', 'dou3': '蚪陡', 'dou4': '斗豆逗',
    'du2': '毒独读', 'du3': '堵笃赌', 'du4': '度杜渡镀', 'duan1': '端', 'duan3': '短', 'duan4': '断段煅',
    'dui1': '堆', 'dui4': '兑对队', 'dun1': '墩蹲', 'dun4': '炖盾钝顿', 'duo1': '多', 'duo3': '朵',
    'duo4': '惰', 'e2': '额', 'e4': '恶轭遏饿', 'en1': '恩', 'er2': '儿而', 'er3': '尔耳饵', 'er4': '二',
    'fa1': '发', 'fa2': '乏砝罚阀', 'fa3': '法', 'fan1': '翻', 'fan2': '矾繁钒', 'fan3': '反返', 'fan4': '泛范',
    'fang1': '坊方芳', 'fang2': '房肪防', 'fang3': '仿纺访', 'fang4': '放', 'fei1': '啡菲非飞', 'fei2': '肥',
    'fei3': '斐', 'fei4': '废沸痱肺费', 'fen1': '分酚', 'fen3': '粉', 'fen4': '份奋粪', 'feng1': '丰封峰疯蜂锋风',
    'feng4': '缝', 'fou3': '否', 'fu1': '夫肤', 'fu2': '伏佛幅弗服氟浮福符辐', 'fu3': '俯腐辅',
    'fu4': '付傅副复富父覆负赋赴附', 'ga1': '伽', 'gai1': '该', 'gai3': '改', 'gai4': '概盖钙', 'gan1': '杆甘肝苷',
    'gan3': '感敢赶', 'gan4': '干', 'gang1': '刚杠纲缸钢', 'gang3': '港', 'gao1': '睾膏高', 'gao3': '稿',
    'gao4': '告', 'ge1': '割咯哥戈搁歌', 'ge2': '格隔骼', 'ge4': '个各铬', 'gei3': '给', 'gen1': '根跟',
    'geng1': '耕', 'geng3': '梗', 'geng4': '更', 'gong1': '供公功工弓恭攻', 'gong3': '巩拱汞', 'gong4': '共贡',
    'gou1': '勾沟钩', 'gou4': '够构购', 'gu1': '估孤', 'gu3': '古股谷钴骨', 'gu4': '固故顾', 'gua1': '刮瓜',
    'gua4': '挂', 'guai3': '拐', 'guan1': '关冠官观', 'guan3': '管馆', 'guan4': '惯灌罐贯', 'guang1': '光',
    'guang3': '广', 'gui1': '归瑰硅规', 'gui3': '轨', 'gui4': '桂炔', 'gun3': '滚', 'gun4': '棍',
    'guo1': '锅', 'guo2': '国', 'guo3': '果裹', 'guo4': '过', 'ha1': '哈', 'hai2': '孩还', 'hai3': '海',
    'hai4': '害', 'han2': '函含寒涵焓', 'han3': '罕', 'han4': '旱汉', 'hang1': '夯', 'hang2': '航',
    'hao2': '毫', 'hao3': '好', 'hao4': '号耗', 'he1': '喝', 'he2': '何合和核河盒荷', 'he4': '褐赫', 'hei1': '黑',
    'hen2': '痕', 'hen3': '很', 'heng2': '恒横衡', 'hong1': '轰', 'hong2': '宏洪红鸿', 'hou2': '侯',
    'hou4': '候厚后', 'hu1': '乎呼忽', 'hu2': '壶弧湖糊胡', 'hu3': '琥', 'hu4': '互户护沪', 'hua1': '花',
    'hua2': '华滑', 'hua4': '划化画话', 'huai4': '坏', 'huan2': '环', 'huan3': '缓', 'huan4': '幻患换',
    'huang1': '荒', 'huang2': '皇簧蝗黄', 'hui1': '徽恢挥灰', 'hui2': '回', 'hui3': '毁', 'hui4': '会惠慧汇绘讳',
    'hun1': '婚', 'hun2': '浑魂', 'hun4': '混', 'huo1': '豁', 'huo2': '活', 'huo3': '火', 'huo4': '惑或获货霍',
    'ji1': '击圾基机激积肌饥鸡', 'ji2': '即及吉急极疾籍级脊辑集', 'ji3': '几己挤', 'ji4': '剂季寄忌技既济纪继绩计记迹际',
    'jia1': '佳加夹家镓', 'jia3': '假甲钾', 'jia4': '价嫁架驾', 'jian1': '兼坚尖监肩间', 'jian3': '减剪捡检碱简',
    'jian4': '件健建渐溅箭舰荐见践鉴键', 'jiang1': '将江浆疆', 'jiang3': '奖讲', 'jiang4': '酱降', 'jiao1': '交焦礁胶蕉',
    'jiao3': '侥搅矫脚角铰', 'jiao4': '叫教窖较酵', 'jie1': '接揭皆阶', 'jie2': '截拮捷洁结节', 'jie3': '姐解',
    'jie4': '介借戒界', 'jin1': '今筋金', 'jin3': '仅尽紧谨', 'jin4': '劲晋浸烬禁近进', 'jing1': '惊晶睛精经茎',
    'jing3': '井景肼警阱颈', 'jing4': '净境径敬竞镜静', 'jiong3': '迥', 'jiu1': '究纠', 'jiu3': '久九酒',
    'jiu4': '就救旧', 'ju1': '居', 'ju2': '局菊', 'ju3': '举矩', 'ju4': '具剧句巨拒据聚距锯', 'juan3': '卷',
    'juan4': '倦', 'jue2': '决掘爵绝觉诀', 'jun1': '军均菌', 'ka1': '咖', 'ka3': '卡', 'kai1': '开',
    'kan1': '刊', 'kan3': '坎槛', 'kan4': '看', 'kang1': '康', 'kang4': '亢抗', 'kao3': '拷考', 'kao4': '靠',
    'ke1': '柯磕科苛蝌颗', 'ke2': '壳', 'ke3': '可渴', 'ke4': '克刻客课', 'ken3': '啃', 'keng1': '吭坑',
    'kong1': '空', 'kong3': '孔', 'kong4': '控', 'kou3': '口', 'kou4': '扣', 'ku1': '枯', 'ku4': '库',
    'kua1': '夸', 'kua4': '跨', 'kuai4': '块快', 'kuan1': '宽', 'kuan3': '款', 'kuang1': '框',
    'kuang2': '狂', 'kuang4': '况矿', 'kui1': '亏', 'kui4': '溃馈', 'kun3': '捆', 'kun4': '困',
    'kuo4': '廓扩括阔', 'la1': '垃拉', 'la3': '喇', 'la4': '腊蜡', 'lai2': '来莱', 'lai4': '赖',
    'lan2': '兰拦栏篮蓝', 'lan3': '懒览', 'lan4': '滥烂', 'lang2': '狼螂', 'lang3': '朗', 'lang4': '浪',
    'lao1': '捞', 'lao2': '劳牢', 'lao3': '老', 'le4': '乐', 'le5': '了', 'lei1': '勒', 'lei2': '雷',
    'lei3': '垒', 'lei4': '类累', 'leng2': '棱楞', 'leng3': '冷', 'li2': '厘璃离黎', 'li3': '李理礼里锂',
    'li4': '例利力励历厉立粒', 'lian2': '联连镰', 'lian3': '敛', 'lian4': '炼练链', 'liang2': '梁粮良',
    'liang3': '两', 'liang4': '亮晾量', 'liao2': '疗聊', 'liao4': '料', 'lie4': '列劣烈猎裂', 'lin2': '临林淋磷邻',
    'ling2': '灵聆菱铃零龄', 'ling3': '领', 'ling4': '令另呤', 'liu2': '流浏留瘤硫馏', 'liu3': '柳', 'liu4': '六',
    'long2': '隆龙', 'long3': '拢', 'lou2': '楼', 'lou4': '漏', 'lu2': '卢炉芦', 'lu3': '卤鲁',
    'lu4': '录路陆露', 'luan3': '卵', 'luan4': '乱', 'lun2': '仑伦纶轮', 'lun4': '论', 'luo2': '罗萝螺逻',
    'luo3': '裸', 'luo4': '洛络落', 'lv3': '吕旅铝', 'lv4': '律氯滤率绿虑', 'lve4': '略', 'ma1': '妈', 'ma2': '麻',
    'ma3': '码蚂马', 'ma5': '吗', 'mai3': '买', 'mai4': '卖脉麦', 'man2': '馒', 'man3': '满', 'man4': '慢曼漫',
    'mang2': '忙盲', 'mao1': '猫', 'mao2': '毛锚', 'mao4': '冒帽貌', 'me5': '么', 'mei2': '媒枚梅没煤玫眉酶霉',
    'mei3': '每美镁', 'mei4': '妹', 'men2': '门', 'men5': '们', 'meng2': '萌蒙', 'meng3': '猛锰',
    'meng4': '孟', 'mi2': '弥谜醚', 'mi3': '米', 'mi4': '密幂泌秘', 'mian2': '棉眠绵', 'mian3': '免',
    'mian4': '面', 'miao2': '描瞄苗', 'miao3': '秒', 'miao4': '妙', 'mie4': '灭', 'min2': '民',
    'min3': '敏皿', 'ming2': '名明铭鸣', 'ming4': '命', 'miu4': '谬', 'mo1': '摸', 'mo2': '摩模磨膜',
    'mo4': '墨末沫漠莫陌默', 'mou3': '某', 'mu3': '姆母', 'mu4': '幕木牧目', 'n2': '嗯', 'na2': '拿', 'na3': '哪',
    'na4': '呐纳那钠', 'nai3': '奶', 'nai4': '耐', 'nan2': '南男难', 'nang2': '囊', 'nao3': '脑', 'ne5': '呢',
    'nei4': '内', 'neng2': '能', 'ni2': '尼泥', 'ni3': '你拟', 'ni4': '匿昵逆', 'nian2': '年黏', 'nian4': '念',
    'niao3': '鸟', 'niao4': '尿脲', 'nie1': '捏', 'nie4': '涅镍', 'nin2': '您', 'ning2': '凝宁拧',
    'niu2': '牛', 'niu3': '扭纽钮', 'nong2': '农浓', 'nong4': '弄', 'nu3': '努', 'nuan3': '暖', 'nuo4': '诺',
    'nv3': '女', 'o2': '哦', 'ou1': '欧', 'ou3': '偶耦', 'pa2': '爬', 'pa4': '帕', 'pai1': '拍',
    'pai2': '排牌', 'pai4': '派', 'pan2': '盘', 'pan4': '判盼', 'pang1': '乓', 'pang2': '旁', 'pang4': '胖',
    'pao1': '抛', 'pao3': '跑', 'pao4': '泡', 'pei1': '胚', 'pei2': '培赔陪', 'pei4': '佩配', 'pen1': '喷',
    'peng1': '烹', 'peng2': '朋棚硼膨蓬', 'peng4': '碰', 'pi1': '劈批', 'pi2': '皮', 'pi3': '匹',
    'pian1': '偏篇', 'pian4': '片', 'piao1': '漂', 'piao4': '嘌票', 'pin1': '拼', 'pin2': '贫频',
    'pin3': '品', 'ping1': '乒', 'ping2': '凭坪屏平瓶苹评', 'po1': '坡泊泼', 'po4': '珀破迫', 'pou1': '剖',
    'pu1': '扑', 'pu2': '葡蒲', 'pu3': '普谱', 'pu4': '铺', 'qi1': '七期栖漆', 'qi2': '其奇旗歧淇齐', 'qi3': '企启起',
    'qi4': '器契弃气汽', 'qia4': '恰', 'qian1': '千牵签迁铅', 'qian2': '前潜钱', 'qian3': '浅', 'qian4': '嵌',
    'qiang1': '腔蜣', 'qiang2': '墙强', 'qiang3': '抢羟', 'qiao1': '敲跷', 'qiao2': '桥', 'qiao3': '巧',
    'qiao4': '峭撬翘鞘', 'qie1': '切', 'qie3': '且', 'qin1': '亲侵钦', 'qin2': '勤禽', 'qing1': '倾氢清轻青',
    'qing2': '情擎晴氰', 'qing3': '请', 'qing4': '庆', 'qiong2': '琼穷', 'qiu1': '丘秋蚯', 'qiu2': '求球',
    'qu1': '区曲趋躯驱', 'qu2': '渠', 'qu3': '取龋', 'qu4': '去趣', 'quan1': '圈', 'quan2': '全权泉诠醛',
    'que1': '缺', 'que4': '却确雀', 'qun2': '群', 'ran2': '然燃', 'ran3': '染', 'rang3': '壤', 'rang4': '让',
    'rao3': '扰', 'rao4': '绕', 're4': '热', 'ren2': '人仁', 'ren4': '任葚认饪', 'reng2': '仍', 'ri4': '日',
    'rong2': '容溶熔蝾融', 'rong3': '冗', 'rou2': '柔', 'rou4': '肉', 'ru2': '如', 'ru3': '乳', 'ru4': '入',
    'ruan3': '软', 'rui3': '蕊', 'rui4': '瑞锐', 'run4': '润', 'ruo4': '弱若', 'sa1': '撒', 'sa3': '洒',
    'sa4': '萨', 'sai1': '塞', 'sai4': '赛', 'san1': '三', 'san3': '伞', 'san4': '散', 'sang1': '桑',
    'sang4': '丧', 'sao3': '扫', 'se4': '瑟色', 'sen1': '森', 'sha1': '刹杀沙砂', 'shai1': '筛',
    'shai4': '晒', 'shan1': '删山', 'shan3': '闪', 'shan4': '善扇擅膳', 'shang1': '伤商熵', 'shang3': '赏',
    'shang4': '上尚', 'shao1': '烧稍', 'shao3': '少', 'she1': '奢', 'she3': '舍', 'she4': '射摄涉社设麝',
    'shen1': '伸深申身', 'shen2': '什神', 'shen3': '审沈', 'shen4': '慎渗肾', 'sheng1': '升声牲生', 'sheng2': '绳',
    'sheng3': '省', 'sheng4': '剩盛胜', 'shi1': '失师施湿诗', 'shi2': '十实时石蚀识食', 'shi3': '使史始矢驶',
    'shi4': '世事似势噬士室市式拭是氏示视试适释饰', 'shi5': '匙', 'shou1': '收', 'shou3': '守手首', 'shou4': '受售寿授瘦',
    'shu1': '书叔枢梳殊疏舒蔬输', 'shu2': '熟', 'shu3': '属暑署薯鼠', 'shu4': '数术束树竖述', 'shua1': '刷',
    'shuai1': '衰', 'shuai3': '甩', 'shuang1': '双霜', 'shuang3': '爽', 'shui2': '谁', 'shui3': '水',
    'shui4': '睡税', 'shun4': '瞬顺', 'shuo1': '说', 'shuo4': '硕', 'si1': '丝司思斯私', 'si3': '死',
    'si4': '四', 'song1': '凇松', 'song4': '宋诵送', 'sou1': '搜', 'su1': '苏', 'su2': '俗',
    'su4': '塑宿溯素诉速', 'suan1': '酸', 'suan4': '算', 'sui1': '虽', 'sui2': '随', 'sui3': '髓',
    'sui4': '岁碎隧', 'sun1': '孙', 'sun3': '损', 'suo1': '缩羧', 'suo3': '所琐索锁', 'ta1': '他她它',
    'ta3': '塔', 'tai1': '胎', 'tai2': '台抬苔', 'tai4': '太态汰泰肽酞钛', 'tan1': '坍摊滩瘫', 'tan2': '坛谈',
    'tan3': '坦', 'tan4': '探炭碳', 'tang1': '汤羰', 'tang2': '堂塘糖', 'tang4': '烫趟', 'tao2': '淘萄逃陶',
    'tao3': '讨', 'tao4': '套', 'te4': '特', 'teng2': '腾', 'ti1': '剔梯', 'ti2': '提蹄题', 'ti3': '体',
    'ti4': '屉惕替', 'tian1': '天添', 'tian2': '填甜田', 'tiao1': '挑', 'tiao2': '条', 'tiao4': '跳',
    'tie1': '贴', 'tie3': '铁', 'ting1': '听烃', 'ting2': '停庭', 'ting3': '艇', 'tong1': '通',
    'tong2': '同童酮铜', 'tong3': '桶筒统', 'tong4': '痛', 'tou1': '偷', 'tou2': '头投骰', 'tou4': '透',
    'tu1': '凸秃突', 'tu2': '图徒涂菟途', 'tu3': '吐土', 'tu4': '兔', 'tuan2': '团', 'tui1': '推', 'tui4': '褪退',
    'tun1': '吞', 'tun2': '豚', 'tuo1': '托拖脱', 'tuo2': '砣', 'tuo3': '妥椭', 'tuo4': '拓', 'wa1': '挖',
    'wa3': '瓦', 'wai4': '外', 'wan1': '弯豌', 'wan2': '丸完烷玩顽', 'wan3': '晚', 'wan4': '万', 'wang2': '亡',
    'wang3': '往网', 'wang4': '忘望', 'wei1': '危微', 'wei2': '唯围维违韦', 'wei3': '伟伪委尾苇',
    'wei4': '为位卫味喂未胃', 'wen1': '温', 'wen2': '文纹蚊闻', 'wen3': '稳紊', 'wen4': '问', 'wo1': '涡窝',
    'wo3': '我', 'wo4': '握沃', 'wu1': '乌污钨', 'wu2': '无', 'wu3': '五伍午武舞', 'wu4': '务勿悟戊物误雾',
    'xi1': '吸希息悉晰析汐烯熄牺稀膝西锡', 'xi2': '习', 'xi3': '喜洗', 'xi4': '戏系细隙', 'xia1': '瞎', 'xia2': '狭瑕',
    'xia4': '下夏', 'xian1': '仙先纤酰鲜', 'xian2': '嫌弦衔闲', 'xian3': '显藓险', 'xian4': '献现线腺限陷',
    'xiang1': '厢湘相箱镶香', 'xiang2': '详', 'xiang3': '享响想', 'xiang4': '像向橡象项', 'xiao1': '消硝销鸮',
    'xiao2': '淆', 'xiao3': '小晓', 'xiao4': '效校', 'xie1': '些', 'xie2': '协携斜谐', 'xie3': '写',
    'xie4': '卸屑械泄谢', 'xin1': '心新芯辛锌', 'xin4': '信', 'xing1': '兴星', 'xing2': '型形行', 'xing3': '醒',
    'xing4': '姓幸性', 'xiong1': '兄凶胸', 'xiong2': '雄', 'xiu1': '休修', 'xiu4': '溴锈', 'xu1': '虚需须',
    'xu3': '许', 'xu4': '叙序絮绪续蓄', 'xuan1': '暄', 'xuan2': '悬旋', 'xuan3': '选', 'xuan4': '渲眩',
    'xue2': '学穴', 'xue3': '雪', 'xue4': '血', 'xun2': '寻循询', 'xun4': '训迅逊', 'ya1': '压鸭',
    'ya2': '崖牙芽', 'ya3': '哑雅', 'ya4': '亚', 'ya5': '呀', 'yan1': '淹烟', 'yan2': '严岩延沿炎盐研言颜',
    'yan3': '掩演眼衍', 'yan4': '厌焰燕验', 'yang1': '央', 'yang2': '扬杨洋羊阳', 'yang3': '仰养氧', 'yang4': '样',
    'yao1': '腰邀', 'yao2': '摇遥', 'yao3': '咬', 'yao4': '药要钥', 'ye2': '爷耶', 'ye3': '也冶野',
    'ye4': '业叶夜液页', 'yi1': '一依医衣', 'yi2': '仪宜疑移胰遗', 'yi3': '乙以已蚁', 'yi4': '义亦异弈忆意抑易溢疫益绎缢翼艺议译逸',
    'yin1': '因阴音', 'yin2': '银', 'yin3': '引蚓隐饮', 'yin4': '印', 'ying1': '应英鹰', 'ying2': '盈荧营蝇迎',
    'ying3': '影', 'ying4': '映硬', 'yong1': '拥', 'yong3': '永泳涌', 'yong4': '用', 'you1': '优',
    'you2': '尤油游由邮', 'you3': '友有', 'you4': '又右幼诱', 'yu2': '于余渔逾鱼', 'yu3': '与予宇羽语雨',
    'yu4': '域御愈浴育遇阈预驭', 'yuan2': '元原员园圆援源缘螈', 'yuan3': '远', 'yuan4': '愿', 'yue1': '约',
    'yue4': '月粤越跃阅', 'yun2': '云匀', 'yun3': '允', 'yun4': '蕴运', 'za1': '匝', 'za2': '杂', 'zai1': '灾',
    'zai4': '再在载', 'zan4': '暂赞', 'zao3': '早藻', 'zao4': '噪灶燥皂造', 'ze2': '则择责', 'zen3': '怎',
    'zeng1': '增', 'zeng4': '赠', 'zha1': '扎渣', 'zha2': '札闸', 'zha4': '炸', 'zhai1': '摘斋',
    'zhai3': '窄', 'zhai4': '债', 'zhan1': '沾粘詹', 'zhan3': '展盏', 'zhan4': '占战栈站绽蘸', 'zhang1': '张章',
    'zhang3': '掌涨', 'zhang4': '胀账障', 'zhao3': '找爪', 'zhao4': '召照罩赵', 'zhe1': '遮', 'zhe2': '哲折辄',
    'zhe3': '者', 'zhe4': '浙蔗这', 'zhe5': '着', 'zhen1': '帧甄真针', 'zhen3': '枕诊', 'zhen4': '振阵震',
    'zheng1': '争征蒸', 'zheng3': '整', 'zheng4': '正症证', 'zhi1': '之支枝知织脂芝', 'zhi2': '值执植殖直',
    'zhi3': '只址指止纸酯', 'zhi4': '制帜志掷智治滞秩置至致蛭质', 'zhong1': '中忠终钟', 'zhong3': '种肿', 'zhong4': '仲众重',
    'zhou1': '周舟', 'zhou2': '轴', 'zhou4': '宙昼皱骤', 'zhu1': '株猪珠蛛', 'zhu2': '烛逐', 'zhu3': '主煮',
    'zhu4': '住助柱注祝筑著驻', 'zhua1': '抓', 'zhuai1': '拽', 'zhuan1': '专砖', 'zhuan3': '转', 'zhuan4': '撰赚',
    'zhuang1': '装', 'zhuang4': '撞状', 'zhui1': '追锥', 'zhui4': '坠缀', 'zhun3': '准', 'zhuo1': '桌',
    'zhuo2': '浊灼', 'zi1': '兹咨姿滋资', 'zi3': '紫', 'zi4': '字自', 'zi5': '子', 'zong1': '棕综踪',
    'zong3': '总', 'zong4': '纵', 'zou3': '走', 'zou4': '奏', 'zu1': '租', 'zu2': '族足', 'zu3': '组阻',
    'zuan1': '钻', 'zui3': '嘴', 'zui4': '最罪', 'zun1': '遵', 'zuo3': '左', 'zuo4': '作做坐座',
}
_FALLBACK_COMMON_HANZI_PINYIN: dict[str, str] = {
    ch: py for py, chars in _FALLBACK_PINYIN_GROUPS.items() for ch in chars
}

_CJK_OR_OTHER_RE = re.compile(r"([\u3400-\u9fff]+)")


@lru_cache(maxsize=1)
def _optional_misaki_zh_g2p():
    if importlib.util.find_spec("misaki") is None:
        return None
    if importlib.util.find_spec("pypinyin") is None or importlib.util.find_spec("jieba") is None:
        return None
    try:
        from misaki import zh as misaki_zh  # type: ignore

        return misaki_zh.ZHG2P(version="1.1", en_callable=clean_en_g2p)
    except Exception:
        return None


def text_to_kokoro_phonemes(text: str, *, language: str = "zh") -> str:
    """Convert bilingual Chinese/English text into Kokoro v1.1-zh phoneme string."""
    cleaned = (text or "").strip().translate(_ZH_PUNCT_MAP)
    if not cleaned:
        return ""
    has_cjk = bool(_CJK_OR_OTHER_RE.search(cleaned))
    if not has_cjk and language.lower().startswith("en"):
        return clean_en_g2p(cleaned)

    # Prefer misaki.zh (Apache-2.0) + clean_en_g2p when voice-local vendor packages exist
    zh_g2p = _optional_misaki_zh_g2p()
    if zh_g2p is not None and has_cjk:
        try:
            phonemes, _ = zh_g2p(cleaned)
            if isinstance(phonemes, str) and phonemes.strip():
                return phonemes.strip()
        except Exception:
            pass

    # Pure-Python pypinyin (MIT) or compact fallback -> Kokoro Bopomofo + clean_en_g2p
    has_pypinyin = importlib.util.find_spec("pypinyin") is not None
    parts: list[str] = []
    for seg in _CJK_OR_OTHER_RE.split(cleaned):
        if not seg:
            continue
        if _CJK_OR_OTHER_RE.fullmatch(seg):
            if has_pypinyin:
                from pypinyin import Style, lazy_pinyin  # type: ignore

                syllables = lazy_pinyin(
                    seg,
                    style=Style.TONE3,
                    neutral_tone_with_five=True,
                    v_to_u=False,
                    errors=lambda item: [_FALLBACK_COMMON_HANZI_PINYIN.get(c, "de5") for c in item],
                )
                normalized: list[str] = []
                for syl in syllables:
                    s = str(syl or "").strip()
                    if not s:
                        continue
                    if len(s) == 1 and _CJK_OR_OTHER_RE.fullmatch(s):
                        s = _FALLBACK_COMMON_HANZI_PINYIN.get(s, "de5")
                    elif s[-1] not in "12345":
                        s = f"{s}5"
                    normalized.append(_pinyin_syllable_to_kokoro(s))
                parts.append("".join(normalized))
            else:
                parts.append(
                    "".join(
                        _pinyin_syllable_to_kokoro(_FALLBACK_COMMON_HANZI_PINYIN.get(ch, "de5"))
                        for ch in seg
                    )
                )
        else:
            en_ph = clean_en_g2p(seg)
            if en_ph:
                parts.append(en_ph)
    return " ".join(p for p in parts if p).strip()


def phonemes_to_token_ids(phonemes: str, vocab: dict[str, int]) -> list[int]:
    return [vocab[ch] for ch in phonemes if ch in vocab]


def chunk_phonemes_for_kokoro(
    phonemes: str, vocab: dict[str, int], *, max_tokens: int = 440
) -> list[list[int]]:
    """Split long phoneme strings into <= 440-token chunks (Kokoro max style index is 510)."""
    ids = phonemes_to_token_ids(phonemes, vocab)
    if not ids:
        return []
    if len(ids) <= max_tokens:
        return [ids]
    # Prefer splitting at sentence punctuation token IDs
    break_ids = {vocab[p] for p in (".", "!", "?", ";", ",", " ") if p in vocab}
    chunks: list[list[int]] = []
    start = 0
    n = len(ids)
    while start < n:
        end = min(n, start + max_tokens)
        if end < n:
            cut = -1
            for idx in range(end - 1, start + max_tokens // 2, -1):
                if ids[idx] in break_ids:
                    cut = idx + 1
                    break
            if cut > start:
                end = cut
        chunk = ids[start:end]
        if chunk:
            chunks.append(chunk)
        start = end
    return chunks
