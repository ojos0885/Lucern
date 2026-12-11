"""Partition Markdown into lossless prose, code, and math spans."""

from dataclasses import dataclass
import re
from typing import Any

from .spec_loader import academic_spec


@dataclass(frozen=True)
class Span:
    kind: str
    start: int
    end: int
    body: str
    display: bool = False


_FENCE = re.compile(r" {0,3}(\x60{3,}|~{3,})[^\n]*")
_INLINE_CODE = re.compile(r"\x60+")
_ENV = re.compile(
    r"\\begin\{((?:alignedat|alignat|align|equation|gather|multline|flalign|eqnarray)\*?)\}"
)
_START = re.compile(r"(?m)^ {0,3}(?=\x60{3,}|~{3,})|\x60+|\\|\$")
_WINDOWS_PATH_RE = re.compile(
    r"(?:^|[\s(])[A-Za-z]:\\|\\(?:Users|Windows|Program\s+Files|AppData)\\",
    re.IGNORECASE,
)
_LATEX_STRUCTURE_RE = re.compile(r"\\[a-zA-Z]+|[\^_]|\\\\")
_CJK_RE = re.compile(
    r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff\uac00-\ud7af，。、；：？！（）《》「」【】…—]"
)
_MATH_WORDS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "log",
        "ln",
        "exp",
        "lim",
        "max",
        "min",
        "sup",
        "inf",
        "lim",
        "det",
        "dim",
        "ker",
        "gcd",
        "lcm",
        "mod",
        "arg",
        "argmax",
        "argmin",
        "sqrt",
        "abs",
        "sinh",
        "cosh",
        "tanh",
        "arcsin",
        "arccos",
        "arctan",
        "rank",
        "softmax",
        "sigmoid",
        "relu",
        "gelu",
        "var",
        "cov",
        "corr",
        "trace",
        "diag",
        "sgn",
        "prob",
        "bias",
        "mse",
        "norm",
        "grad",
        "curl",
        "div",
        "exp",
        "log",
    }
)
_PROSE_2CHAR_STOPWORDS = frozenset(
    {"to", "or", "per", "for", "and", "by", "at", "in", "on", "of", "is", "as", "if"}
)
_CURRENCY_GAP_RE = re.compile(
    r"^\d[\d.,]*(?:\s*(?:k|m|b|bn|mm))?(?:\s*(?:to|or|vs\.?|and|per|for|in|of|at|by|[-–—,/]|到|至|和|或)\b|\s+)",
    re.IGNORECASE,
)
_KNOWN_KATEX_CMDS = frozenset(
    (
        "Alpha And Bbb Bbbk Beta Big Bigg Biggl Biggm Biggr Bigl Bigm Bigr Box "
        "Bra Braket Bumpeq Cap Chi Colonapprox Coloneq Coloneqq Colonsim Complex "
        "Cup DOTSB DOTSI DOTSX Dagger Darr Delta Diamond Doteq Downarrow Epsilon "
        "Eqcolon Eqqcolon Eta Finv Game Gamma Harr Huge Iota Join KaTeX Kappa Ket "
        "LARGE LaTeX Lambda Large Larr Leftarrow Leftrightarrow Lleftarrow "
        "Longleftarrow Longleftrightarrow Longrightarrow Lrarr Lsh Omega Omicron "
        "Overrightarrow Phi Psi Rarr Reals Relbar Rho Rightarrow Rrightarrow Rsh "
        "Set Sigma Subset Supset Tau TeX TextOrMath Theta Uarr Uparrow "
        "Updownarrow Upsilon Vdash Vert Vvdash Zeta above acute alef alefsym "
        "aleph allowbreak alpha amalg angl angle angln approx approxcolon "
        "approxcoloncolon approxeq arccos arcctg arcsin arctan arctg arg argmax "
        "argmin arraystretch ast asymp atop backepsilon backprime backsim "
        "backsimeq backslash bar barwedge bcancel because begin begingroup beta "
        "beth between bgroup big bigcap bigcirc bigcup bigg biggl biggm biggr "
        "bigl bigm bigodot bigoplus bigotimes bigr bigsqcup bigstar "
        "bigtriangledown bigtriangleup biguplus bigvee bigwedge binom "
        "blacklozenge blacksquare blacktriangle blacktriangledown "
        "blacktriangleleft blacktriangleright blue blueA blueB blueC blueD blueE "
        "bmod bold boldsymbol bot bowtie boxdot boxed boxminus boxplus boxtimes "
        "bra brace brack braket breve bull bullet bumpeq cal cancel cap "
        "cdleftarrow cdlongequal cdot cdotp cdots cdrightarrow centerdot cfrac "
        "char check checkmark chi choose circ circeq circlearrowleft "
        "circlearrowright circledR circledS circledast circledcirc circleddash "
        "clap clubs clubsuit cnums colon colonapprox coloncolon coloncolonapprox "
        "coloncolonequals coloncolonminus coloncolonsim coloneq coloneqq "
        "colonequals colonminus colonsim color colorbox complement cong coprod "
        "copyright cos cosec cosh cot cotg coth csc ctg cth cup curlyeqprec "
        "curlyeqsucc curlyvee curlywedge curvearrowleft curvearrowright dArr dag "
        "dagger daleth darr dashleftarrow dashrightarrow dashv dbinom dblcolon "
        "ddag ddagger ddddot dddot ddot ddots def deg degree delta det dfrac "
        "diagdown diagup diamond diamonds diamondsuit digamma dim displaystyle "
        "div divideontimes dot doteq doteqdot dotplus dots dotsb dotsc dotsi "
        "dotsm dotso dotsx doublebarwedge doublecap doublecup downarrow "
        "downdownarrows downharpoonleft downharpoonright edef egroup ell emph "
        "empty emptyset end endgroup enskip enspace epsilon eqcirc eqcolon "
        "eqqcolon eqsim eqslantgtr eqslantless equalscolon equalscoloncolon equiv "
        "errmessage eta eth exist exists exp expandafter fallingdotseq fbox "
        "fcolorbox flat footnotesize forall frac frak frown futurelet gamma gcd "
        "gdef genfrac geq geqq geqslant gets ggg gggtr gimel global gnapprox gneq "
        "gneqq gnsim goldA goldB goldC goldD goldE grave gray grayA grayB grayC "
        "grayD grayE grayF grayG grayH grayI green greenA greenB greenC greenD "
        "greenE gtrapprox gtrdot gtreqless gtreqqless gtrless gtrsim gvertneqq "
        "hArr harr hat hbar hbox hdashline hearts heartsuit hline hom "
        "hookleftarrow hookrightarrow hphantom href hskip hslash hspace htmlClass "
        "htmlData htmlId htmlStyle huge idotsint iff iiiint iiint iint image "
        "imageof imath impliedby implies includegraphics inf infin infty injlim "
        "int intercal intop iota isin jmath kaBlue kaGreen kappa ker kern ket "
        "lArr lBrace lVert lambda land lang langle large larr lbrace lbrack lceil "
        "ldotp ldots leadsto left leftarrow leftarrowtail leftharpoondown "
        "leftharpoonup leftleftarrows leftrightarrow leftrightarrows "
        "leftrightharpoons leftrightsquigarrow leftthreetimes leq leqq leqslant "
        "lessapprox lessdot lesseqgtr lesseqqgtr lessgtr lesssim let lfloor "
        "lgroup lhd lim liminf limits limsup llap llbracket llcorner lll llless "
        "lmoustache lnapprox lneq lneqq lnot lnsim log long longleftarrow "
        "longleftrightarrow longmapsto longrightarrow looparrowleft "
        "looparrowright lor lozenge lparen lrArr lrarr lrcorner ltimes lvert "
        "lvertneqq maltese mapsto maroonA maroonB maroonC maroonD maroonE mathbb "
        "mathbf mathbin mathcal mathchoice mathclap mathclose mathellipsis "
        "mathfrak mathinner mathit mathllap mathnormal mathop mathopen mathord "
        "mathpunct mathrel mathring mathrlap mathrm mathscr mathsf mathsfit "
        "mathsterling mathstrut mathtt max measuredangle medspace message mho mid "
        "middle min mintA mintB mintC minuscolon minuscoloncolon minuso mkern mod "
        "models mskip multimap nLeftarrow nLeftrightarrow nRightarrow nVDash "
        "nVdash nabla natnums natural ncong nearrow neg negmedspace negthickspace "
        "negthinspace neq newcommand newline nexists ngeq ngeqq ngeqslant ngtr "
        "nleftarrow nleftrightarrow nleq nleqq nleqslant nless nmid nobreak "
        "nobreakspace noexpand nolimits nonumber normalsize not notag notin notni "
        "nparallel nprec npreceq nrightarrow nshortmid nshortparallel nsim "
        "nsubseteq nsubseteqq nsucc nsucceq nsupseteq nsupseteqq ntriangleleft "
        "ntrianglelefteq ntriangleright ntrianglerighteq nvDash nvdash nwarrow "
        "odot oiiint oiint oint omega omicron ominus operatorname oplus orange "
        "ordinarycolon origof oslash otimes over overbrace overgroup "
        "overleftarrow overleftharpoon overleftrightarrow overline "
        "overlinesegment overrightarrow overrightharpoon overset owns parallel "
        "partial perp phantom phase phi pink pitchfork plim plusmn pmb pmod pod "
        "pounds prec precapprox preccurlyeq preceq precnapprox precneqq precnsim "
        "precsim prime prod projlim propto providecommand psi purple purpleA "
        "purpleB purpleC purpleD purpleE qquad quad rArr rBrace rVert raisebox "
        "rang rangle rarr ratio rbrace rbrack rceil real reals red redA redB redC "
        "redD redE relax relbar renewcommand restriction rfloor rgroup rhd rho "
        "right rightarrow rightarrowtail rightharpoondown rightharpoonup "
        "rightleftarrows rightleftharpoons rightrightarrows rightsquigarrow "
        "rightthreetimes risingdotseq rlap rmoustache rparen rrbracket rtimes "
        "rule rvert scriptscriptstyle scriptsize scriptstyle sdot searrow sec "
        "sect set setminus sharp shortmid shortparallel show sigma sim simcolon "
        "simcoloncolon simeq sin sinh sixptsize small smallfrown smallint "
        "smallsetminus smallsmile smash smile sout space spades spadesuit "
        "sphericalangle sqcap sqcup sqrt sqsubset sqsubseteq sqsupset sqsupseteq "
        "square stackrel star sub sube subset subseteq subseteqq subsetneq "
        "subsetneqq substack succ succapprox succcurlyeq succeq succnapprox "
        "succneqq succnsim succsim sum sup supe supset supseteq supseteqq "
        "supsetneq supsetneqq surd swarrow tag tan tanh tau tbinom tealA tealB "
        "tealC tealD tealE text textasciicircum textasciitilde textbackslash "
        "textbar textbardbl textbf textbraceleft textbraceright textcircled "
        "textcolor textcopyright textdagger textdaggerdbl textdegree textdollar "
        "textellipsis textemdash textendash textgreater textit textless textmd "
        "textnormal textquotedblleft textquotedblright textquoteleft "
        "textquoteright textregistered textrm textsf textsterling textstyle "
        "texttt textunderscore textup tfrac therefore theta thetasym thickapprox "
        "thicksim thickspace thinspace tilde times tiny tmspace top triangle "
        "triangledown triangleleft trianglelefteq triangleq triangleright "
        "trianglerighteq twoheadleftarrow twoheadrightarrow uArr uarr ulcorner "
        "underbar underbrace undergroup underleftarrow underleftrightarrow "
        "underline underlinesegment underrightarrow underset unlhd unrhd uparrow "
        "updownarrow upharpoonleft upharpoonright uplus upsilon upuparrows "
        "urcorner url utilde vDash varDelta varGamma varLambda varOmega varPhi "
        "varPi varPsi varSigma varTheta varUpsilon varXi varcoppa varepsilon "
        "varinjlim varkappa varliminf varlimsup varnothing varphi varpi "
        "varprojlim varpropto varrho varsigma varsubsetneq varsubsetneqq "
        "varsupsetneq varsupsetneqq vartheta vartriangle vartriangleleft "
        "vartriangleright varvdots vcentcolon vcenter vdash vdots vec vee veebar "
        "verb vert vphantom wedge weierp widecheck widehat widetilde xLeftarrow "
        "xLeftrightarrow xRightarrow xcancel xdef xhookleftarrow xhookrightarrow "
        "xleftarrow xleftequilibrium xleftharpoondown xleftharpoonup "
        "xleftrightarrow xleftrightharpoons xlongequal xmapsto xrightarrow "
        "xrightequilibrium xrightharpoondown xrightharpoonup xrightleftarrows "
        "xrightleftharpoons xtofrom xtwoheadleftarrow xtwoheadrightarrow yen zeta"
    ).split()
)
_LABEL_RE = re.compile(r"\\label\{([^{}]+)\}")
_TAG_RE = re.compile(r"\\tag\*?\{([^{}]+)\}")
_NONUMBER_RE = re.compile(r"\\(?:nonumber|notag)\b")
_ENV_OPEN_RE = re.compile(r"\\begin\{([A-Za-z]+\*?)\}")
_ENV_CLOSE_RE = re.compile(r"\\end\{([A-Za-z]+\*?)\}")


def _braces_balanced(fragment: str) -> bool:
    depth = 0
    i = 0
    n = len(fragment)
    while i < n:
        ch = fragment[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def _commands_are_known(fragment: str) -> bool:
    spec = academic_spec()
    macros = {k.lstrip("\\") for k in (*spec["katex_macros"].keys(), *spec["extended_macros"].keys())}
    for m in re.finditer(r"\\([A-Za-z]+)", fragment):
        cmd = m.group(1)
        if len(cmd) <= 2:
            continue
        if cmd not in _KNOWN_KATEX_CMDS and cmd not in macros:
            return False
    return True


def plausible_math_body(body: str, tight: bool = True) -> bool:
    """Port of `latex-normalize.ts::plausibleMathBody()` rejecting currency & Windows paths."""
    value = (body or "").strip()
    if not value or "\n\n" in value or "@@DTMASK" in value:
        return False
    if _WINDOWS_PATH_RE.search(value):
        return False

    if _LATEX_STRUCTURE_RE.search(value):
        if len(value) > 2400:
            return False
        if _commands_are_known(value):
            return True
        return _braces_balanced(value) and bool(
            re.search(r"\\[A-Za-z]+\s*[({[]", value)
            or re.search(r"\\begin\s*\{", value)
            or re.search(r"[=^_<>+\-*/&]|\\\\", value)
        )

    if len(value) > 60:
        return False

    if _CJK_RE.search(value):
        return bool(tight and len(value) <= 40 and re.search(r"[=+\-*/<>]", value))

    if (
        tight
        and re.search(r"[A-Za-z]", value)
        and re.fullmatch(r"[A-Za-z0-9()+*/=<>.,|'-]+", value)
    ):
        return True

    if _CURRENCY_GAP_RE.search(value) and not re.search(r"[=<>]", value):
        return False

    words = re.findall(r"[A-Za-z]{3,}", value)
    if not all(w.lower() in _MATH_WORDS for w in words):
        return False
    # Allow canonical 2-letter algebra products/membership (`ax + by = c`, `v = u + at`, `x in S`)
    # when the expression has algebraic operator structure or standard set-membership shape,
    # while rejecting currency/prose spans like `5 to `, `50 per `, `10 or `.
    small_words = re.findall(r"\b[a-z]{2}\b", value)
    if not small_words:
        return True
    has_math_op = bool(re.search(r"[=<>+\-*/^_]", value))
    if has_math_op and not re.match(r"^\d[\d.,]*\s+[a-z]", value, re.IGNORECASE):
        return True
    if re.fullmatch(r"[A-Za-z0-9_]+\s+in\s+[A-Za-z0-9_]+", value):
        return True
    return not any(w in _PROSE_2CHAR_STOPWORDS for w in small_words)


def split_display_math_rows(tex: str) -> list[dict[str, Any]]:
    """Split a display math block on top-level `\\\\` and extract per-row `\\label`/`\\tag`/`\\nonumber`."""
    raw = (tex or "").strip()
    env_name = ""
    m = re.match(
        r"^\\begin\{((?:alignedat|alignat|align|equation|gather|multline|flalign|eqnarray)\*?)\}",
        raw,
    )
    if m:
        env_name = m.group(1)
        end_tok = f"\\end{{{env_name}}}"
        if raw.endswith(end_tok):
            inner = raw[m.end() : -len(end_tok)]
            if env_name.rstrip("*") in {"alignat", "alignedat"}:
                inner = re.sub(r"^\s*\{[^{}]*\}", "", inner, count=1)
        else:
            inner = raw[m.end() :]
    elif raw.startswith("$$") and raw.endswith("$$") and len(raw) >= 4:
        inner = raw[2:-2]
    elif raw.startswith(r"\[") and raw.endswith(r"\]") and len(raw) >= 4:
        inner = raw[2:-2]
    else:
        inner = raw

    rows_raw: list[str] = []
    buf: list[str] = []
    brace_depth = 0
    env_depth = 0
    i = 0
    n = len(inner)
    while i < n:
        if inner[i] == "\\":
            if i + 1 < n and inner[i + 1] == "\\" and brace_depth == 0 and env_depth == 0:
                rows_raw.append("".join(buf))
                buf = []
                i += 2
                # Skip optional \\[length] spacing argument
                if i < n and inner[i] == "[":
                    close_b = inner.find("]", i + 1)
                    if close_b != -1:
                        i = close_b + 1
                continue
            om = _ENV_OPEN_RE.match(inner, i)
            if om:
                env_depth += 1
                buf.append(om.group(0))
                i = om.end()
                continue
            cm = _ENV_CLOSE_RE.match(inner, i)
            if cm:
                env_depth = max(0, env_depth - 1)
                buf.append(cm.group(0))
                i = cm.end()
                continue
            buf.append(inner[i : i + 2])
            i += 2
            continue
        ch = inner[i]
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
        buf.append(ch)
        i += 1
    if buf or not rows_raw:
        rows_raw.append("".join(buf))

    out: list[dict[str, Any]] = []
    for idx, row_txt in enumerate(rows_raw):
        labels = [lm.group(1).strip() for lm in _LABEL_RE.finditer(row_txt)]
        tags = [tm.group(1).strip() for tm in _TAG_RE.finditer(row_txt)]
        nonumber = bool(_NONUMBER_RE.search(row_txt))
        out.append(
            {
                "row_index": idx,
                "env_name": env_name,
                "latex": row_txt.strip(),
                "labels": labels,
                "tags": tags,
                "nonumber": nonumber,
            }
        )
    return out


def _code_span(text: str, pos: int) -> Span | None:
    if (pos == 0 or text[pos - 1] == "\n") and (fence := _FENCE.match(text, pos)):
        run = fence[1]
        if run[0] == "~" or chr(96) not in text[fence.end(1) : fence.end()]:
            close = re.compile(r"(?m)^ {0,3}" + run[0] + "{" + str(len(run)) + r",}[ \t]*\r?$")
            last = close.search(text, fence.end())
            end = last.end() if last else len(text)
            return Span("code", pos, end, text[pos:end])
    if opener := _INLINE_CODE.match(text, pos):
        close = re.compile(r"(?<!\x60)" + opener[0] + r"(?!\x60)").search(text, opener.end())
        if close:
            return Span("code", pos, close.end(), text[pos : close.end()])
    return None


def _verb_span(text: str, pos: int) -> Span | None:
    """Match LaTeX ``\\verb<delim>...<delim>`` or ``\\verb*<delim>...<delim>`` on a single line."""
    if not text.startswith("\\verb", pos):
        return None
    after = pos + 5
    has_star = False
    if after < len(text) and text[after] == "*":
        has_star = True
        after += 1
    if after >= len(text):
        return None
    delim = text[after]
    if delim.isspace() or (not has_star and delim.isalpha()):
        return None
    newline = text.find("\n", after + 1)
    close = text.find(delim, after + 1)
    if close == -1 or (newline != -1 and close > newline):
        return None
    return Span("code", pos, close + 1, text[pos : close + 1])


def _unescaped(text: str, token: str, start: int, end: int) -> int:
    while (index := text.find(token, start, end)) >= 0:
        first = index
        while first > 0 and text[first - 1] == "\\":
            first -= 1
        if (index - first) % 2 == 0:
            return index
        start = index + len(token)
    return -1


def _math_span(text: str, pos: int) -> Span | None:
    if env := _ENV.match(text, pos):
        close = r"\end{" + env[1] + "}"
        last = _unescaped(text, close, env.end(), len(text))
        if last != -1:
            end = last + len(close)
            return Span("math", pos, end, text[pos:end], True)
        return None
    for opening, closing, display in (
        ("$$", "$$", True),
        (r"\[", r"\]", True),
        (r"\(", r"\)", False),
        ("$", "$", False),
    ):
        if not text.startswith(opening, pos):
            continue
        start = pos + len(opening)
        limit = len(text)
        if opening == "$":
            if start == limit or text[start].isspace():
                return None
            newline = text.find("\n", start)
            if newline != -1:
                limit = newline
        last = _unescaped(text, closing, start, limit)
        if last <= start:
            return None
        if opening == "$":
            currency = academic_spec()["currency"]
            if currency["inline_requires_nonspace_edges"] and text[last - 1].isspace():
                return None
            if not currency["closing_dollar_before_digit"] and text[last + 1 : last + 2].isdigit():
                return None
            if not plausible_math_body(text[start:last], tight=True):
                return None
        elif _WINDOWS_PATH_RE.search(text[start:last]):
            return None
        return Span("math", pos, last + len(closing), text[start:last], display)
    return None


def scan_spans(text: str):
    """Balance the first opener while refusing math delimiters inside a neighboring code span."""
    from bisect import bisect_right

    code = []
    cursor = 0
    code_start = re.compile(r"(?m)^ {0,3}(?:\x60{3,}|~{3,})|\x60+|\\verb\*?")
    while match := code_start.search(text, cursor):
        start = match.start()
        cursor = match.end()
        if text.startswith("\\verb", start):
            if _unescaped(text, "\\verb", start, start + 5) == start and (
                block := _verb_span(text, start)
            ):
                code.append(block)
                cursor = block.end
        elif _unescaped(text, text[start:cursor], start, cursor) == start and (
            block := _code_span(text, start)
        ):
            code.append(block)
            cursor = block.end
    starts = [b.start for b in code]
    by_start = {b.start: b for b in code}
    cursor = plain = 0
    while match := _START.search(text, cursor):
        start = match.start()
        span = by_start.get(start)
        if span is None:
            span = _math_span(text, start)
            if span:
                n = bisect_right(starts, span.end - 1) - 1
                if (
                    n >= 0
                    and code[n].start > start
                    and (span.end - 1 < code[n].end or "\n" in code[n].body)
                ):
                    span = None
        if span is None:
            escaped = text.startswith("\\", start) and text[start + 1 : start + 2] in (
                "\\",
                "$",
                chr(96),
            )
            unclosed_dd = text.startswith("$$", start)
            cursor = start + 2 if (escaped or unclosed_dd) else max(start + 1, match.end())
            continue
        if start > plain:
            yield Span("prose", plain, start, text[plain:start])
        yield span
        cursor = plain = span.end
    if plain < len(text):
        yield Span("prose", plain, len(text), text[plain:])


def extract_math_islands(text: str) -> list[Span]:
    return [span for span in scan_spans(text) if span.kind == "math"]
