/**
 * KaTeX control-sequence names, extracted from the bundled `katex` build.
 *
 * Used to decide whether a backslash token in prose is a real formula or just
 * a stray escape — `\overline{A+B}` is maths, `C:\Users\frank` is a path. Only
 * names of three characters or more are listed: one- and two-letter control
 * sequences (`\i`, `\to`, `\ne`) are accepted unconditionally because the
 * short list is dominated by them, and a fragment still needs at least one
 * *trigger* command (below) before anything is rewritten.
 *
 * Regenerate with:
 *   node -e 'const s=require("fs").readFileSync("node_modules/katex/dist/katex.mjs","utf8");
 *     const n=new Set();for(const m of s.matchAll(/["'`]\\\\([a-zA-Z]{1,20})["'`]/g))n.add(m[1]);
 *     console.log([...n].filter(x=>x.length>=3).sort().join(" "))'
 */
const KATEX_COMMAND_SOURCE = [
  "Alpha And Bbb Bbbk Beta Big Bigg Biggl Biggm Biggr Bigl Bigm Bigr Box",
  "Bra Braket Bumpeq Cap Chi Colonapprox Coloneq Coloneqq Colonsim Complex",
  "Cup DOTSB DOTSI DOTSX Dagger Darr Delta Diamond Doteq Downarrow Epsilon",
  "Eqcolon Eqqcolon Eta Finv Game Gamma Harr Huge Iota Join KaTeX Kappa Ket",
  "LARGE LaTeX Lambda Large Larr Leftarrow Leftrightarrow Lleftarrow",
  "Longleftarrow Longleftrightarrow Longrightarrow Lrarr Lsh Omega Omicron",
  "Overrightarrow Phi Psi Rarr Reals Relbar Rho Rightarrow Rrightarrow Rsh",
  "Set Sigma Subset Supset Tau TeX TextOrMath Theta Uarr Uparrow",
  "Updownarrow Upsilon Vdash Vert Vvdash Zeta above acute alef alefsym",
  "aleph allowbreak alpha amalg angl angle angln approx approxcolon",
  "approxcoloncolon approxeq arccos arcctg arcsin arctan arctg arg argmax",
  "argmin arraystretch ast asymp atop backepsilon backprime backsim",
  "backsimeq backslash bar barwedge bcancel because begin begingroup beta",
  "beth between bgroup big bigcap bigcirc bigcup bigg biggl biggm biggr",
  "bigl bigm bigodot bigoplus bigotimes bigr bigsqcup bigstar",
  "bigtriangledown bigtriangleup biguplus bigvee bigwedge binom",
  "blacklozenge blacksquare blacktriangle blacktriangledown",
  "blacktriangleleft blacktriangleright blue blueA blueB blueC blueD blueE",
  "bmod bold boldsymbol bot bowtie boxdot boxed boxminus boxplus boxtimes",
  "bra brace brack braket breve bull bullet bumpeq cal cancel cap",
  "cdleftarrow cdlongequal cdot cdotp cdots cdrightarrow centerdot cfrac",
  "char check checkmark chi choose circ circeq circlearrowleft",
  "circlearrowright circledR circledS circledast circledcirc circleddash",
  "clap clubs clubsuit cnums colon colonapprox coloncolon coloncolonapprox",
  "coloncolonequals coloncolonminus coloncolonsim coloneq coloneqq",
  "colonequals colonminus colonsim color colorbox complement cong coprod",
  "copyright cos cosec cosh cot cotg coth csc ctg cth cup curlyeqprec",
  "curlyeqsucc curlyvee curlywedge curvearrowleft curvearrowright dArr dag",
  "dagger daleth darr dashleftarrow dashrightarrow dashv dbinom dblcolon",
  "ddag ddagger ddddot dddot ddot ddots def deg degree delta det dfrac",
  "diagdown diagup diamond diamonds diamondsuit digamma dim displaystyle",
  "div divideontimes dot doteq doteqdot dotplus dots dotsb dotsc dotsi",
  "dotsm dotso dotsx doublebarwedge doublecap doublecup downarrow",
  "downdownarrows downharpoonleft downharpoonright edef egroup ell emph",
  "empty emptyset end endgroup enskip enspace epsilon eqcirc eqcolon",
  "eqqcolon eqsim eqslantgtr eqslantless equalscolon equalscoloncolon equiv",
  "errmessage eta eth exist exists exp expandafter fallingdotseq fbox",
  "fcolorbox flat footnotesize forall frac frak frown futurelet gamma gcd",
  "gdef genfrac geq geqq geqslant gets ggg gggtr gimel global gnapprox gneq",
  "gneqq gnsim goldA goldB goldC goldD goldE grave gray grayA grayB grayC",
  "grayD grayE grayF grayG grayH grayI green greenA greenB greenC greenD",
  "greenE gtrapprox gtrdot gtreqless gtreqqless gtrless gtrsim gvertneqq",
  "hArr harr hat hbar hbox hdashline hearts heartsuit hline hom",
  "hookleftarrow hookrightarrow hphantom href hskip hslash hspace htmlClass",
  "htmlData htmlId htmlStyle huge idotsint iff iiiint iiint iint image",
  "imageof imath impliedby implies includegraphics inf infin infty injlim",
  "int intercal intop iota isin jmath kaBlue kaGreen kappa ker kern ket",
  "lArr lBrace lVert lambda land lang langle large larr lbrace lbrack lceil",
  "ldotp ldots leadsto left leftarrow leftarrowtail leftharpoondown",
  "leftharpoonup leftleftarrows leftrightarrow leftrightarrows",
  "leftrightharpoons leftrightsquigarrow leftthreetimes leq leqq leqslant",
  "lessapprox lessdot lesseqgtr lesseqqgtr lessgtr lesssim let lfloor",
  "lgroup lhd lim liminf limits limsup llap llbracket llcorner lll llless",
  "lmoustache lnapprox lneq lneqq lnot lnsim log long longleftarrow",
  "longleftrightarrow longmapsto longrightarrow looparrowleft",
  "looparrowright lor lozenge lparen lrArr lrarr lrcorner ltimes lvert",
  "lvertneqq maltese mapsto maroonA maroonB maroonC maroonD maroonE mathbb",
  "mathbf mathbin mathcal mathchoice mathclap mathclose mathellipsis",
  "mathfrak mathinner mathit mathllap mathnormal mathop mathopen mathord",
  "mathpunct mathrel mathring mathrlap mathrm mathscr mathsf mathsfit",
  "mathsterling mathstrut mathtt max measuredangle medspace message mho mid",
  "middle min mintA mintB mintC minuscolon minuscoloncolon minuso mkern mod",
  "models mskip multimap nLeftarrow nLeftrightarrow nRightarrow nVDash",
  "nVdash nabla natnums natural ncong nearrow neg negmedspace negthickspace",
  "negthinspace neq newcommand newline nexists ngeq ngeqq ngeqslant ngtr",
  "nleftarrow nleftrightarrow nleq nleqq nleqslant nless nmid nobreak",
  "nobreakspace noexpand nolimits nonumber normalsize not notag notin notni",
  "nparallel nprec npreceq nrightarrow nshortmid nshortparallel nsim",
  "nsubseteq nsubseteqq nsucc nsucceq nsupseteq nsupseteqq ntriangleleft",
  "ntrianglelefteq ntriangleright ntrianglerighteq nvDash nvdash nwarrow",
  "odot oiiint oiint oint omega omicron ominus operatorname oplus orange",
  "ordinarycolon origof oslash otimes over overbrace overgroup",
  "overleftarrow overleftharpoon overleftrightarrow overline",
  "overlinesegment overrightarrow overrightharpoon overset owns parallel",
  "partial perp phantom phase phi pink pitchfork plim plusmn pmb pmod pod",
  "pounds prec precapprox preccurlyeq preceq precnapprox precneqq precnsim",
  "precsim prime prod projlim propto providecommand psi purple purpleA",
  "purpleB purpleC purpleD purpleE qquad quad rArr rBrace rVert raisebox",
  "rang rangle rarr ratio rbrace rbrack rceil real reals red redA redB redC",
  "redD redE relax relbar renewcommand restriction rfloor rgroup rhd rho",
  "right rightarrow rightarrowtail rightharpoondown rightharpoonup",
  "rightleftarrows rightleftharpoons rightrightarrows rightsquigarrow",
  "rightthreetimes risingdotseq rlap rmoustache rparen rrbracket rtimes",
  "rule rvert scriptscriptstyle scriptsize scriptstyle sdot searrow sec",
  "sect set setminus sharp shortmid shortparallel show sigma sim simcolon",
  "simcoloncolon simeq sin sinh sixptsize small smallfrown smallint",
  "smallsetminus smallsmile smash smile sout space spades spadesuit",
  "sphericalangle sqcap sqcup sqrt sqsubset sqsubseteq sqsupset sqsupseteq",
  "square stackrel star sub sube subset subseteq subseteqq subsetneq",
  "subsetneqq substack succ succapprox succcurlyeq succeq succnapprox",
  "succneqq succnsim succsim sum sup supe supset supseteq supseteqq",
  "supsetneq supsetneqq surd swarrow tag tan tanh tau tbinom tealA tealB",
  "tealC tealD tealE text textasciicircum textasciitilde textbackslash",
  "textbar textbardbl textbf textbraceleft textbraceright textcircled",
  "textcolor textcopyright textdagger textdaggerdbl textdegree textdollar",
  "textellipsis textemdash textendash textgreater textit textless textmd",
  "textnormal textquotedblleft textquotedblright textquoteleft",
  "textquoteright textregistered textrm textsf textsterling textstyle",
  "texttt textunderscore textup tfrac therefore theta thetasym thickapprox",
  "thicksim thickspace thinspace tilde times tiny tmspace top triangle",
  "triangledown triangleleft trianglelefteq triangleq triangleright",
  "trianglerighteq twoheadleftarrow twoheadrightarrow uArr uarr ulcorner",
  "underbar underbrace undergroup underleftarrow underleftrightarrow",
  "underline underlinesegment underrightarrow underset unlhd unrhd uparrow",
  "updownarrow upharpoonleft upharpoonright uplus upsilon upuparrows",
  "urcorner url utilde vDash varDelta varGamma varLambda varOmega varPhi",
  "varPi varPsi varSigma varTheta varUpsilon varXi varcoppa varepsilon",
  "varinjlim varkappa varliminf varlimsup varnothing varphi varpi",
  "varprojlim varpropto varrho varsigma varsubsetneq varsubsetneqq",
  "varsupsetneq varsupsetneqq vartheta vartriangle vartriangleleft",
  "vartriangleright varvdots vcentcolon vcenter vdash vdots vec vee veebar",
  "verb vert vphantom wedge weierp widecheck widehat widetilde xLeftarrow",
  "xLeftrightarrow xRightarrow xcancel xdef xhookleftarrow xhookrightarrow",
  "xleftarrow xleftequilibrium xleftharpoondown xleftharpoonup",
  "xleftrightarrow xleftrightharpoons xlongequal xmapsto xrightarrow",
  "xrightequilibrium xrightharpoondown xrightharpoonup xrightleftarrows",
  "xrightleftharpoons xtofrom xtwoheadleftarrow xtwoheadrightarrow yen zeta",].join(" ");

export const KATEX_COMMANDS: ReadonlySet<string> = new Set(
  KATEX_COMMAND_SOURCE.split(" "),
);

/**
 * Commands weak enough that finding one is not, on its own, evidence that the
 * surrounding text is maths. Colour and markup helpers appear in prose about
 * LaTeX far more often than in a formula a tutor actually wrote.
 */
const WEAK_TRIGGERS = new Set(
  (
    "red blue green orange pink purple gray teal gold maroon mint " +
    "redA redB redC redD redE blueA blueB blueC blueD blueE " +
    "greenA greenB greenC greenD greenE goldA goldB goldC goldD goldE " +
    "grayA grayB grayC grayD grayE grayF grayG grayH grayI " +
    "maroonA maroonB maroonC maroonD maroonE mintA mintB mintC " +
    "purpleA purpleB purpleC purpleD purpleE tealA tealB tealC tealD tealE " +
    "kaBlue kaGreen KaTeX LaTeX TeX url href verb relax show message " +
    "errmessage includegraphics htmlClass htmlData htmlId htmlStyle " +
    "text textrm textbf textit textnormal textup textmd textsf texttt"
  ).split(" "),
);

const TWO_LETTER_MATH_TRIGGERS = new Set(["ce", "pu", "dv", "dd"]);

/**
 * Does this control sequence, found in running prose, argue that a formula
 * starts here? A trigger only opens the search — the whole candidate fragment
 * still has to be made of known commands (see `KATEX_COMMANDS` & `EXTENDED_ACADEMIC_COMMANDS`).
 */
export function isMathTriggerCommand(name: string): boolean {
  if (TWO_LETTER_MATH_TRIGGERS.has(name)) return true;
  return (
    name.length >= 3 &&
    (KATEX_COMMANDS.has(name) || EXTENDED_ACADEMIC_COMMANDS.has(name)) &&
    !WEAK_TRIGGERS.has(name)
  );
}

/**
 * Extended academic LaTeX commands handled by our 4-layer math pipeline:
 * - Layer 1 (`mhchem` + `KATEX_ACADEMIC_MACROS` + legacy environment normalization)
 * - Layer 2 (`\label` / `\eqref` / `\ref` document equation numbering)
 * - Layer 4 (Lazy offline MathJax SVG rescue: `physics`, `enclose`, `mathtools`, `upgreek`, `gensymb`, etc.)
 */
export const EXTENDED_ACADEMIC_COMMANDS: ReadonlySet<string> = new Set(
  (
    "ce pu bm dd dv pdv grad curl abs norm eval Prob Var Cov Corr Bias MSE " +
    "argmax argmin diag rank sgn softmax sigmoid KL indep iid " +
    "label eqref ref nonumber notag mbox " +
    "comm acomm pb qty pqty bqty Bqty vqty vb vu va order flatfrac mel expval ev " +
    "dyad ketbra op ip Tr Res pv PV enclose DeclareMathOperator shoveleft shoveright " +
    "sideset ddddot mathclap mathllap mathrlap hdotsfor " +
    "xRightarrow xLeftarrow xLeftrightarrow " +
    "upalpha upbeta upgamma updelta upepsilon upmu uppi upsigma uptau upomega " +
    "celsius ohm degree micro perthousand"
  ).split(" "),
);

/** Is this a control sequence supported by KaTeX or our extended 4-layer math pipeline? */
export function isKnownLatexCommand(name: string): boolean {
  return (
    name.length <= 2 ||
    KATEX_COMMANDS.has(name) ||
    EXTENDED_ACADEMIC_COMMANDS.has(name)
  );
}

export const KATEX_MATH_ENVIRONMENTS: ReadonlySet<string> = new Set([
  "aligned",
  "alignedat",
  "align",
  "align*",
  "alignat",
  "alignat*",
  "array",
  "bmatrix",
  "Bmatrix",
  "cases",
  "dcases",
  "rcases",
  "equation",
  "equation*",
  "gather",
  "gather*",
  "gathered",
  "matrix",
  "multline",
  "multline*",
  "pmatrix",
  "smallmatrix",
  "split",
  "subarray",
  "vmatrix",
  "Vmatrix",
  "CD",
  "eqnarray",
  "eqnarray*",
  "flalign",
  "flalign*",
]);

/** Check whether a live expression can be delimited without splitting a TeX operand. */
export function hasCompleteMathOperands(body: string, bracket = false): boolean {
  const text = repairCompactLatex(body).trim();
  // A partial command can have balanced braces ("\\frac{1}") and still
  // cause KaTeX to fail if we synthesize a closing fence.
  if (!text || /[\\$^_+=−×÷*/-]$/.test(text)) return false;
  // A Greek letter or named constant is a complete operand, even at the
  // end of a fragment. Other trailing commands may still be arriving.
  if (
    /\\[a-zA-Z]+$/.test(text) &&
    !/\\(?:alpha|beta|gamma|delta|(?:var)?epsilon|zeta|eta|(?:var)?theta|iota|kappa|lambda|mu|nu|xi|omicron|pi|(?:var)?rho|(?:var)?sigma|tau|upsilon|(?:var)?phi|chi|psi|omega|infty|ell|hbar|partial)$/i.test(text)
  ) return false;
  // Bracketed reference numbers are literal in the final normalizer.
  // Only synthesize a close if it can actually route to the renderer.
  if (bracket && !/\\[a-zA-Z]+|[_^=+*/<>-]/.test(text)) return false;
  if (/(?:^|[^a-zA-Z\\])(?:[dt]?frac\d?|sqrt)$/.test(text)) return false;
  if (/[_^]\s*\{\s*\}/.test(text)) return false;
  // Each group must finish its own arguments and scripts before we
  // can resume the enclosing fraction, radical, or scripted symbol.
  const stack: Array<{ close: string; remaining: number; scripts: string }> = [];
  const tokens = /\\(begin|end)\s*\{([^{}]+)\}|\\sqrt\s*\[|\\[a-zA-Z]+|\\.|[^\s]/g;
  let remaining = 0;
  let scripts = "";
  for (const [token, env, name] of text.matchAll(tokens)) {
    if (
      token === "}" ||
      token === "\\right" ||
      env === "end" ||
      (token === "]" && stack.at(-1)?.close === "]")
    ) {
      const parent = stack.pop();
      if (remaining || !parent || parent.close !== (env ? "\\end" + name : token)) return false;
      remaining = parent.remaining;
      scripts = parent.scripts;
      continue;
    }
    if (token === "^" || token === "_") {
      if (remaining || scripts.includes(token)) return false;
      scripts += token;
      remaining = 1;
      continue;
    }

    if (token === "$" || (env && !KATEX_MATH_ENVIRONMENTS.has(name))) return false;
    if (remaining && token.startsWith("\\sqrt")) return false;
    if (remaining) remaining--;
    else scripts = "";
    if (token === "{" || token === "\\left" || env === "begin") {
      const close = env ? "\\end" + name : token === "{" ? "}" : "\\right";
      stack.push({ close, remaining, scripts });
      scripts = "";
      remaining = 0;
    } else if (token.endsWith("[") && token.startsWith("\\sqrt")) {
      stack.push({ close: "]", remaining: 1, scripts });
      scripts = "";
      remaining = 0;
    } else if (/^\\(?:[dtc]?frac|[dt]?binom|overset|underset|textcolor|colorbox)$/.test(token)) {
      remaining += 2;
    } else if (token === "\\sqrt") {
      remaining++;
    } else if (
      token === "\\begin" ||
      token === "\\end" ||
      (/^\\[a-zA-Z]+$/.test(token) && !isKnownLatexCommand(token.slice(1)))
    ) {
      return false;
    }
  }
  return remaining === 0 && stack.length === 0;
}

// JSON can turn a control word's first two characters into a single byte.
// Only restore a known suffix with a valid boundary or operand.
const DECODED_PREFIX: Record<string, string> = { "\f": "f", "\t": "t", "\b": "b", "\r": "r" };
const DECODED_COMMAND =
  /(?:\frac|\tfrac)(?=[ \t]*[{\d])|\x08(?:eta(?![a-zA-Z])|(?:oxed|egin|ar)(?=[ \t]*\{))|\t(?:imes(?![a-zA-Z])|heta(?![a-zA-Z])|ext(?=[ \t]*\{))|\r(?:ightarrow(?![a-zA-Z])|ight(?=[ \t]*[)\]}|.\\]))/g;
const JOINED_PRODUCT =
  /(?<=[0-9})])(\\times|\\cdot|\times)(?:(sqrt(?=\d)|[dt]?frac(?=\d\d))|(?=[xyznt](?![A-Za-z])))/g;
const SHORT_COMMAND =
  /(?<![a-zA-Z0-9_\\])(?:[dt]?frac(?=\d{2}(?![a-zA-Z0-9_]))|sqrt(?=\d(?![a-zA-Z0-9_])))/g;
const SHORT_FRACTION =
  /(?<!\\)(\\[dt]?frac)(?![a-zA-Z])[ \t]*(\{[^{}$\n]*\}|[0-9a-zA-Z])[ \t]*(\{[^{}$\n]*\}|[0-9a-zA-Z])/g;

function expandMathTokens(text: string): string {
  return text
    .replace(JOINED_PRODUCT, (_, op: string, command?: string) =>
      (op === "\times" ? "\\times" : op) + (command ? "\\" + command : " "),
    )
    .replace(SHORT_COMMAND, "\\$&")
    .replace(SHORT_FRACTION, (match, name: string, top: string, bottom: string) => {
      if (top.startsWith("{") && bottom.startsWith("{")) return match;
      return name + [top, bottom].map((v) => v.startsWith("{") ? v : "{" + v + "}").join("");
    })
    .replace(/(?<!\\)(\\sqrt(?:\[\d+\])?)[ \t]*(\d)/g, "$1{$2}");
}

/** Repair compact TeX tokens outside code, URLs, and textual command arguments. */
export function repairCompactLatex(source: string): string {
  if (!/[\t\f\x08\r]|frac|sqrt|\\(?:times|cdot)/.test(source)) return source;
  const text = source.replace(DECODED_COMMAND, (cmd) => "\\" + DECODED_PREFIX[cmd[0]] + cmd.slice(1));
  const literal = /https?:\/\/[^\s<>]+|\]\([^\n)]*\)|\\(?:text(?:sf|tt|bf|it|rm|normal)?|operatorname|mbox)\s*\{/g;
  let cursor = 0;
  let out = "";
  for (let match; (match = literal.exec(text)); ) {
    out += expandMathTokens(text.slice(cursor, match.index));
    cursor = literal.lastIndex;
    if (match[0].startsWith("\\")) {
      let depth = 1;
      while (depth && cursor < text.length) {
        const ch = text[cursor++];
        if (ch === "\\") cursor++;
        else if (ch === "{") depth++;
        else if (ch === "}") depth--;
      }
      literal.lastIndex = cursor;
    }
    out += text.slice(match.index, cursor);
  }
  return out + expandMathTokens(text.slice(cursor));
}
