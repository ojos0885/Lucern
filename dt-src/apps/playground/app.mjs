import { gradeStep } from "./grader.mjs";

const DESKTOP_RELEASES = {
  version: "1.1.0",
  win: {
    labelZh: "下载 Windows x64 安装包 (v1.1.0)",
    labelEn: "Download Windows x64 (v1.1.0)",
    osZh: "当前平台: Windows x64",
    osEn: "Detected: Windows x64",
    url: "https://github.com/lucern-ai/lucern/releases/tag/v1.1.0",
    shaNoteZh: "校验方式: 发行页 SHA256SUMS.txt",
    shaNoteEn: "Verify via release SHA256SUMS.txt",
  },
  macArm: {
    labelZh: "下载 macOS Apple Silicon (v1.1.0)",
    labelEn: "Download macOS Apple Silicon (v1.1.0)",
    osZh: "当前平台: macOS (Apple Silicon)",
    osEn: "Detected: macOS (Apple Silicon)",
    url: "https://github.com/lucern-ai/lucern/releases/tag/v1.1.0",
    shaNoteZh: "校验方式: 发行页 SHA256SUMS.txt",
    shaNoteEn: "Verify via release SHA256SUMS.txt",
  },
  macIntel: {
    labelZh: "下载 macOS Intel (v1.1.0)",
    labelEn: "Download macOS Intel (v1.1.0)",
    osZh: "当前平台: macOS (Intel x64)",
    osEn: "Detected: macOS (Intel x64)",
    url: "https://github.com/lucern-ai/lucern/releases/tag/v1.1.0",
    shaNoteZh: "校验方式: 发行页 SHA256SUMS.txt",
    shaNoteEn: "Verify via release SHA256SUMS.txt",
  },
};

const UI_COPY = {
  zh: {
    title: "Lucern · 澄灯在线实验台",
    subtitle: "零后端纯静态运行 · 14 个旗舰 STEM 单元 · 本地离线数学渲染与判题",
    privacy: "0 后端 · 0 遥测",
    convertHeadline: "需要本地 PDF 精读、3,992 知识点图谱与私有错题库？升级桌面完整版：",
    altDownload: "全平台与 SHA256SUMS.txt",
    filterAll: "全部 (14)",
    filterCn: "国内 (10)",
    filterIntl: "国际 (4)",
    labHeading: "交互实验台与图解",
    problemHeading: "分步脚手架与即时判题",
    feynmanHeading: "费曼直觉卡片",
    followupHeading: "苏格拉底追问树",
    checkBtn: "核对本步",
    hintBtn: "分步提示",
    nextStepBtn: "进入下一步",
    inputPlaceholder: "输入数值、分数 (3/4)、科学计数法 (1.5e-3)、集合 {1,-1} 或区间 (-inf, 2]",
    labEmpty: "该知识点为概念推演型，请在右侧完成分步推理并查看费曼直觉卡片。",
    webgpuTitle: "可选本地 WebGPU AI 追问（默认零加载）",
    webgpuDesc: "未点击前 0 字节外部模型请求；仅在点击后本地检测 WebGPU 适配器。",
    webgpuBtn: "启用本地 WebGPU",
    webgpuUnsupported: "当前浏览器未暴露 navigator.gpu，已保持 100% 离线确定性追问树。",
    webgpuChecking: "正在本地检测 WebGPU 硬件适配器（不下载外部权重）...",
    webgpuReady: "本地 WebGPU 适配器已就绪（{info}）。出于零流量保护，外部权重仍保持未下载；您可直接使用上方瞬时追问树或下载桌面端本地引擎。",
    webgpuNoAdapter: "未检测到可用 WebGPU 适配器，继续使用内置零延时追问树。",
    stepLabel: "步骤",
    unitCompleted: "本单元当前题型已全部完成！可在上方下载 Lucern Desktop 完整版解锁全部 121 模块。",
    intuitionLabel: "30 秒直觉",
    whyInventLabel: "为什么引入 / 生活类比",
    boundaryLabel: "成立边界与反例",
    pitfallsLabel: "高频易错点",
    misconceptionPrefix: "错因诊断",
    bridgePrefix: "纠偏桥梁",
    kcCountSuffix: "个知识点",
  },
  en: {
    title: "Lucern STEM Playground",
    subtitle: "100% Static Zero-Backend Lab · 14 Flagship STEM Units · Offline KaTeX & Grader",
    privacy: "0 Backend · 0 Telemetry",
    convertHeadline: "Want full local PDF reading, 3,992-KC Mastery Atlas & private vault?",
    altDownload: "All Platforms & SHA256SUMS.txt",
    filterAll: "All (14)",
    filterCn: "CN (10)",
    filterIntl: "Intl (4)",
    labHeading: "Interactive Visualizer",
    problemHeading: "Step Scaffold & Grader",
    feynmanHeading: "Feynman Intuition Card",
    followupHeading: "Socratic Follow-up Tree",
    checkBtn: "Check Step",
    hintBtn: "Show Hint",
    nextStepBtn: "Next Step",
    inputPlaceholder: "Enter number, fraction (3/4), sci (1.5e-3), set {1,-1}, or interval (-inf, 2]",
    labEmpty: "This knowledge point focuses on symbolic/conceptual reasoning on the right.",
    webgpuTitle: "Optional Local WebGPU AI Follow-up",
    webgpuDesc: "0 bytes of external weights fetched unless you explicitly click to probe WebGPU.",
    webgpuBtn: "Enable Local WebGPU",
    webgpuUnsupported: "navigator.gpu is unavailable in this browser; deterministic follow-up tree stays active.",
    webgpuChecking: "Checking local WebGPU hardware adapter (0 external bytes fetched)...",
    webgpuReady: "Local WebGPU adapter detected ({info}). External weights remain un-fetched by default; use the instant tree above or download Lucern Desktop for local inference.",
    webgpuNoAdapter: "No WebGPU adapter available; built-in instant follow-up tree remains active.",
    stepLabel: "Step",
    unitCompleted: "All steps solved! Download Lucern Desktop for all 121 modules & local PDF reading.",
    intuitionLabel: "30s Intuition",
    whyInventLabel: "Motivation & Analogy",
    boundaryLabel: "Boundary & Counterexample",
    pitfallsLabel: "Common Pitfalls",
    misconceptionPrefix: "Misconception",
    bridgePrefix: "Repair Bridge",
    kcCountSuffix: "KCs",
  },
};

const state = {
  lang: "zh",
  trackFilter: "all",
  index: null,
  shardCache: new Map(),
  activeUnitId: "",
  activeKcIndex: 0,
  activeStepIndex: 0,
  selectedOption: "",
  textInput: "",
  hintLevel: 0,
  solvedSteps: new Set(),
  lastFeedback: null,
  activeFollowupIdx: -1,
};

const el = {
  title: document.getElementById("pg-title"),
  subtitle: document.getElementById("pg-subtitle"),
  privacyText: document.getElementById("pg-privacy-text"),
  langZh: document.getElementById("pg-lang-zh"),
  langEn: document.getElementById("pg-lang-en"),
  convertHeadline: document.getElementById("pg-convert-headline"),
  convertOsLabel: document.getElementById("pg-convert-os-label"),
  shaDisplay: document.getElementById("pg-sha-display"),
  downloadPrimary: document.getElementById("pg-download-primary"),
  downloadLabel: document.getElementById("pg-download-label"),
  downloadAltLabel: document.getElementById("pg-download-alt-label"),
  filterAll: document.getElementById("pg-filter-all"),
  filterCn: document.getElementById("pg-filter-cn"),
  filterIntl: document.getElementById("pg-filter-intl"),
  unitList: document.getElementById("pg-unit-list"),
  unitTitle: document.getElementById("pg-unit-title"),
  unitMeta: document.getElementById("pg-unit-meta"),
  unitLicense: document.getElementById("pg-unit-license"),
  kcPills: document.getElementById("pg-kc-pills"),
  labHeading: document.getElementById("pg-lab-heading"),
  iframeWrap: document.getElementById("pg-iframe-wrap"),
  kitFrame: document.getElementById("pg-kit-frame"),
  svgBox: document.getElementById("pg-svg-box"),
  framesList: document.getElementById("pg-frames-list"),
  labEmpty: document.getElementById("pg-lab-empty"),
  problemHeading: document.getElementById("pg-problem-heading"),
  stem: document.getElementById("pg-stem"),
  stepTabs: document.getElementById("pg-step-tabs"),
  stepPrompt: document.getElementById("pg-step-prompt"),
  stepInputArea: document.getElementById("pg-step-input-area"),
  checkBtn: document.getElementById("pg-check-btn"),
  hintBtn: document.getElementById("pg-hint-btn"),
  nextStepBtn: document.getElementById("pg-next-step-btn"),
  feedbackBox: document.getElementById("pg-feedback-box"),
  hintBox: document.getElementById("pg-hint-box"),
  feynmanHeading: document.getElementById("pg-feynman-heading"),
  feynmanBox: document.getElementById("pg-feynman-box"),
  followupHeading: document.getElementById("pg-followup-heading"),
  followupChips: document.getElementById("pg-followup-chips"),
  followupAnswer: document.getElementById("pg-followup-answer"),
  webgpuTitle: document.getElementById("pg-webgpu-title"),
  webgpuDesc: document.getElementById("pg-webgpu-desc"),
  webgpuBtn: document.getElementById("pg-webgpu-btn"),
  webgpuBtnLabel: document.getElementById("pg-webgpu-btn-label"),
  webgpuStatus: document.getElementById("pg-webgpu-status"),
};

function detectPlatform() {
  const ua = (navigator.userAgent || "").toLowerCase();
  const platform = (navigator.platform || "").toLowerCase();
  if (ua.includes("mac") || platform.includes("mac")) {
    if (ua.includes("intel") && !ua.includes("arm")) {
      return DESKTOP_RELEASES.macIntel;
    }
    return DESKTOP_RELEASES.macArm;
  }
  return DESKTOP_RELEASES.win;
}

function renderMathSafe(container) {
  if (!container || typeof window.renderMathInElement !== "function") return;
  try {
    window.renderMathInElement(container, {
      delimiters: [
        { left: "$$", right: "$$", display: true },
        { left: "$", right: "$", display: false },
        { left: "\\(", right: "\\)", display: false },
        { left: "\\[", right: "\\]", display: true },
      ],
      throwOnError: false,
      strict: false,
    });
  } catch {
    // Graceful fallback to raw LaTeX text if KaTeX fails
  }
}

function sanitizeSvgForMount(rawSvg) {
  const s = String(rawSvg || "").trim();
  if (!s || !/^<svg\b[\s\S]*<\/svg>$/i.test(s)) return "";
  if (/<script\b|<foreignObject\b|\bon[a-z]+\s*=|javascript:|vbscript:/i.test(s)) {
    return "";
  }
  return s;
}

function pickText(zh, en) {
  if (state.lang === "en") return en || zh || "";
  return zh || en || "";
}

function formatTrackLabel(track) {
  const norm = String(track || "").trim().toLowerCase();
  if (state.lang === "zh") {
    if (norm === "cn") return "国内";
    if (norm === "intl") return "国际";
  } else {
    if (norm === "cn") return "CN";
    if (norm === "intl") return "Intl";
  }
  return String(track || "").toUpperCase();
}

function formatLicenseLabel(license) {
  const raw = String(license || "").trim();
  if (state.lang === "zh") {
    if (raw === "Lucern-Dual-License") return "Lucern 双许可";
    if (raw === "Apache-2.0") return "Apache-2.0 开源";
  } else {
    if (raw === "Lucern-Dual-License") return "Lucern Dual-License";
    if (raw === "Apache-2.0") return "Apache-2.0";
  }
  return raw;
}

function renderChrome() {
  const copy = UI_COPY[state.lang];
  document.documentElement.lang = state.lang === "zh" ? "zh-CN" : "en";
  el.title.textContent = copy.title;
  el.subtitle.textContent = copy.subtitle;
  el.privacyText.textContent = copy.privacy;
  el.langZh.setAttribute("aria-pressed", state.lang === "zh" ? "true" : "false");
  el.langEn.setAttribute("aria-pressed", state.lang === "en" ? "true" : "false");

  const plat = detectPlatform();
  el.convertHeadline.textContent = copy.convertHeadline;
  el.convertOsLabel.textContent = state.lang === "zh" ? plat.osZh : plat.osEn;
  el.shaDisplay.textContent = state.lang === "zh" ? plat.shaNoteZh : plat.shaNoteEn;
  el.downloadPrimary.href = plat.url;
  el.downloadLabel.textContent = state.lang === "zh" ? plat.labelZh : plat.labelEn;
  el.downloadAltLabel.textContent = copy.altDownload;

  el.filterAll.textContent = copy.filterAll;
  el.filterCn.textContent = copy.filterCn;
  el.filterIntl.textContent = copy.filterIntl;
  el.filterAll.setAttribute("aria-pressed", state.trackFilter === "all" ? "true" : "false");
  el.filterCn.setAttribute("aria-pressed", state.trackFilter === "cn" ? "true" : "false");
  el.filterIntl.setAttribute("aria-pressed", state.trackFilter === "intl" ? "true" : "false");

  el.labHeading.textContent = copy.labHeading;
  el.problemHeading.textContent = copy.problemHeading;
  el.feynmanHeading.textContent = copy.feynmanHeading;
  el.followupHeading.textContent = copy.followupHeading;
  el.checkBtn.textContent = copy.checkBtn;
  el.hintBtn.textContent = copy.hintBtn;
  el.nextStepBtn.textContent = copy.nextStepBtn;
  el.webgpuTitle.textContent = copy.webgpuTitle;
  el.webgpuDesc.textContent = copy.webgpuDesc;
  el.webgpuBtnLabel.textContent = copy.webgpuBtn;
}

function renderCatalog() {
  if (!state.index) return;
  const copy = UI_COPY[state.lang];
  el.unitList.innerHTML = "";
  const units = state.index.units.filter((u) => state.trackFilter === "all" || u.track === state.trackFilter);

  for (const unit of units) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pg-unit-btn";
    btn.dataset.unitId = unit.unit_id;
    btn.dataset.testid = `pg-unit-${unit.unit_id}`;
    btn.setAttribute("aria-current", unit.unit_id === state.activeUnitId ? "true" : "false");

    const meta = document.createElement("div");
    meta.className = "pg-unit-meta";
    const subjSpan = document.createElement("span");
    subjSpan.textContent = `${pickText(unit.subject_zh, unit.subject_en)} · ${formatTrackLabel(unit.track)}`;
    const countSpan = document.createElement("span");
    countSpan.textContent = `${unit.kc_count} ${copy.kcCountSuffix}`;
    meta.append(subjSpan, countSpan);

    const name = document.createElement("div");
    name.className = "pg-unit-name";
    name.textContent = pickText(unit.title_zh, unit.title_en);

    btn.append(meta, name);
    btn.addEventListener("click", () => selectUnit(unit.unit_id));
    el.unitList.appendChild(btn);
  }
}

function getActiveShard() {
  const unitMeta = state.index?.units.find((u) => u.unit_id === state.activeUnitId);
  if (!unitMeta) return null;
  return state.shardCache.get(unitMeta.shard_path) || null;
}

function renderActiveWorkspace() {
  const shard = getActiveShard();
  const copy = UI_COPY[state.lang];
  if (!shard || !shard.kcs?.length) return;

  el.unitTitle.textContent = `${pickText(shard.subject_zh, shard.subject_en)} — ${pickText(shard.title_zh, shard.title_en)}`;
  el.unitMeta.textContent = `${pickText(shard.subject_zh, shard.subject_en)} · ${shard.kcs.length} ${copy.kcCountSuffix}`;
  el.unitLicense.textContent = formatLicenseLabel(shard.license);

  // KC pills (display first 12 KCs in pill bar with active index always visible)
  el.kcPills.innerHTML = "";
  const kcs = shard.kcs;
  const maxPills = Math.min(kcs.length, 12);
  for (let i = 0; i < maxPills; i++) {
    const kc = kcs[i];
    const pill = document.createElement("button");
    pill.type = "button";
    pill.className = "pg-kc-pill";
    pill.setAttribute("aria-pressed", i === state.activeKcIndex ? "true" : "false");
    pill.textContent = pickText(kc.title_zh, kc.title_en);
    pill.addEventListener("click", () => selectKc(i));
    el.kcPills.appendChild(pill);
  }

  const kc = kcs[state.activeKcIndex] || kcs[0];
  renderVisualizer(kc);
  renderProblem(kc);
  renderFeynman(kc);
  renderFollowups(kc);
}

function ensureLatexDelimiters(raw) {
  const s = String(raw || "").trim();
  if (!s) return "";
  if (s.includes("$") || s.includes("\\(") || s.includes("\\[")) return s;
  if (/\\(?:lim|frac|quad|text|infty|to|implies|left|right|sin|cos|tan|Omega|sqrt|cdot|times|sum|int|approx|neq|le|ge|pm|alpha|beta|theta|pi|sigma|mu|lambda|det|begin|end)\b|\\\{|\\\}|\b[A-Za-z0-9_]+\^\{?[A-Za-z0-9_+\-]+\}?/.test(s)) {
    return `$$${s}$$`;
  }
  return s;
}

function renderVisualizer(kc) {
  const copy = UI_COPY[state.lang];
  const hasSrcdoc = Boolean(kc.srcdoc && kc.srcdoc.trim());
  const safeSvg = sanitizeSvgForMount(kc.diagram_svg);
  const hasFrames = Array.isArray(kc.frames) && kc.frames.length > 0;

  el.iframeWrap.hidden = !hasSrcdoc;
  if (hasSrcdoc) {
    el.kitFrame.setAttribute("sandbox", "allow-scripts");
    el.kitFrame.setAttribute("referrerpolicy", "no-referrer");
    if (el.kitFrame.dataset.kcId !== kc.kc_id) {
      el.kitFrame.style.height = "";
      el.kitFrame.srcdoc = kc.srcdoc;
      el.kitFrame.dataset.kcId = kc.kc_id;
    }
  } else {
    el.kitFrame.style.height = "";
    el.kitFrame.removeAttribute("srcdoc");
    el.kitFrame.dataset.kcId = "";
  }

  el.svgBox.hidden = !safeSvg;
  el.svgBox.innerHTML = safeSvg ? safeSvg : "";

  el.framesList.hidden = !hasFrames;
  el.framesList.innerHTML = "";
  if (hasFrames) {
    for (const fr of kc.frames) {
      const box = document.createElement("div");
      box.className = "pg-frame-item";
      const heading = document.createElement("strong");
      heading.textContent = `${fr.frame_index}. ${fr.keypoint_en}`;
      const body = document.createElement("div");
      body.textContent = ensureLatexDelimiters(fr.board_markdown_en || fr.spoken_narration_en || "");
      box.append(heading, body);
      el.framesList.appendChild(box);
    }
    renderMathSafe(el.framesList);
  }

  el.labEmpty.hidden = hasSrcdoc || Boolean(safeSvg) || hasFrames;
  if (el.labEmpty.hidden === false) {
    el.labEmpty.textContent = copy.labEmpty;
  }
}

function renderProblem(kc) {
  const copy = UI_COPY[state.lang];
  el.stem.textContent = pickText(kc.stem_zh, kc.stem_en);
  renderMathSafe(el.stem);

  const steps = kc.steps || [];
  el.stepTabs.innerHTML = "";
  steps.forEach((st, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pg-step-tab";
    if (state.solvedSteps.has(`${kc.kc_id}:${idx}`)) {
      btn.classList.add("is-done");
    }
    btn.setAttribute("aria-pressed", idx === state.activeStepIndex ? "true" : "false");
    btn.textContent = `${copy.stepLabel} ${idx + 1}`;
    btn.addEventListener("click", () => {
      state.activeStepIndex = idx;
      state.selectedOption = "";
      state.textInput = "";
      state.hintLevel = 0;
      state.lastFeedback = null;
      renderProblem(kc);
    });
    el.stepTabs.appendChild(btn);
  });

  const step = steps[state.activeStepIndex] || steps[0];
  if (!step) return;

  el.stepPrompt.textContent = pickText(step.prompt_zh, step.prompt_en);
  renderMathSafe(el.stepPrompt);

  el.stepInputArea.innerHTML = "";
  const options = step.options && typeof step.options === "object" ? step.options : {};
  const optEntries = Object.entries(options);

  if (step.answer_type === "choice" && optEntries.length > 0) {
    const list = document.createElement("div");
    list.className = "pg-options";
    for (const [key, val] of optEntries) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "pg-option-btn";
      btn.dataset.optionKey = key;
      btn.dataset.testid = `pg-option-${key}`;
      btn.setAttribute("aria-pressed", state.selectedOption === key ? "true" : "false");

      const badge = document.createElement("span");
      badge.className = "pg-opt-letter";
      badge.textContent = key;

      const label = document.createElement("span");
      label.textContent = val;

      btn.append(badge, label);
      btn.addEventListener("click", () => {
        state.selectedOption = key;
        renderProblem(kc);
      });
      list.appendChild(btn);
    }
    el.stepInputArea.appendChild(list);
    renderMathSafe(list);
  } else {
    const row = document.createElement("div");
    row.className = "pg-input-row";
    const input = document.createElement("input");
    input.type = "text";
    input.className = "pg-input";
    input.id = "pg-answer-input";
    input.setAttribute("data-testid", "pg-answer-input");
    input.placeholder = copy.inputPlaceholder;
    input.value = state.textInput;
    input.addEventListener("input", (e) => {
      state.textInput = e.target.value;
    });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") handleCheckStep();
    });
    row.appendChild(input);
    if (step.unit_suffix) {
      const unitTag = document.createElement("span");
      unitTag.className = "pg-badge";
      unitTag.textContent = step.unit_suffix;
      row.appendChild(unitTag);
    }
    el.stepInputArea.appendChild(row);
  }

  // Next step visibility
  const stepDone = state.solvedSteps.has(`${kc.kc_id}:${state.activeStepIndex}`);
  el.nextStepBtn.hidden = !(stepDone && state.activeStepIndex < steps.length - 1);

  // Feedback box
  if (state.lastFeedback) {
    el.feedbackBox.hidden = false;
    el.feedbackBox.className = `pg-feedback ${state.lastFeedback.correct ? "is-ok" : "is-warn"}`;
    el.feedbackBox.innerHTML = "";
    const mainMsg = document.createElement("div");
    mainMsg.textContent = state.lang === "zh" ? state.lastFeedback.feedbackZh : state.lastFeedback.feedbackEn;
    el.feedbackBox.appendChild(mainMsg);

    if (!state.lastFeedback.correct && state.lastFeedback.misconceptionCode) {
      const tag = document.createElement("div");
      tag.style.marginTop = "4px";
      tag.style.fontSize = "12px";
      tag.textContent = `${copy.misconceptionPrefix}: ${state.lastFeedback.misconceptionCode}`;
      el.feedbackBox.appendChild(tag);
    }
    const bridge = state.lang === "zh" ? state.lastFeedback.bridgeZh : state.lastFeedback.bridgeEn;
    if (!state.lastFeedback.correct && bridge) {
      const bDiv = document.createElement("div");
      bDiv.style.marginTop = "4px";
      bDiv.textContent = `${copy.bridgePrefix}: ${bridge}`;
      el.feedbackBox.appendChild(bDiv);
    }
    if (state.lastFeedback.correct && state.activeStepIndex === steps.length - 1) {
      const doneDiv = document.createElement("div");
      doneDiv.style.marginTop = "6px";
      doneDiv.style.fontWeight = "600";
      doneDiv.textContent = copy.unitCompleted;
      el.feedbackBox.appendChild(doneDiv);
    }
    renderMathSafe(el.feedbackBox);
  } else {
    el.feedbackBox.hidden = true;
  }

  // Hint box
  const hints = step.hints || [];
  if (state.hintLevel > 0 && hints.length > 0) {
    el.hintBox.hidden = false;
    el.hintBox.innerHTML = "";
    const visibleHints = hints.slice(0, state.hintLevel);
    visibleHints.forEach((h, i) => {
      const row = document.createElement("div");
      row.textContent = `${i + 1}. ${pickText(h.prompt_zh, h.prompt_en)}`;
      el.hintBox.appendChild(row);
    });
    renderMathSafe(el.hintBox);
  } else {
    el.hintBox.hidden = true;
  }
}

function renderFeynman(kc) {
  const copy = UI_COPY[state.lang];
  const fc = kc.feynman_card || {};
  el.feynmanBox.innerHTML = "";

  const blocks = [
    { label: copy.intuitionLabel, text: pickText(fc.intuition_zh, fc.intuition_en) },
    { label: copy.whyInventLabel, text: pickText(fc.why_invent_zh, fc.why_invent_en) },
    { label: copy.boundaryLabel, text: pickText(fc.boundary_zh, fc.boundary_en) },
  ];

  for (const blk of blocks) {
    if (!blk.text) continue;
    const div = document.createElement("div");
    div.className = "pg-feynman-block";
    const strong = document.createElement("strong");
    strong.textContent = blk.label;
    const p = document.createElement("div");
    p.textContent = blk.text;
    div.append(strong, p);
    el.feynmanBox.appendChild(div);
  }

  const pitfalls = state.lang === "en" && fc.pitfalls_en?.length ? fc.pitfalls_en : (fc.pitfalls_zh || []);
  if (pitfalls.length > 0) {
    const div = document.createElement("div");
    div.className = "pg-feynman-block";
    const strong = document.createElement("strong");
    strong.textContent = copy.pitfallsLabel;
    const ul = document.createElement("ul");
    ul.style.margin = "4px 0 0";
    ul.style.paddingLeft = "18px";
    for (const tip of pitfalls) {
      const li = document.createElement("li");
      li.textContent = tip;
      ul.appendChild(li);
    }
    div.append(strong, ul);
    el.feynmanBox.appendChild(div);
  }
  renderMathSafe(el.feynmanBox);
}

function renderFollowups(kc) {
  const tree = kc.followup_tree || [];
  el.followupChips.innerHTML = "";
  tree.forEach((item, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pg-chip-btn";
    btn.setAttribute("aria-pressed", idx === state.activeFollowupIdx ? "true" : "false");
    btn.textContent = pickText(item.question_zh, item.question_en);
    btn.addEventListener("click", () => {
      state.activeFollowupIdx = state.activeFollowupIdx === idx ? -1 : idx;
      renderFollowups(kc);
    });
    el.followupChips.appendChild(btn);
  });

  if (state.activeFollowupIdx >= 0 && tree[state.activeFollowupIdx]) {
    el.followupAnswer.hidden = false;
    const item = tree[state.activeFollowupIdx];
    el.followupAnswer.textContent = pickText(item.answer_zh, item.answer_en);
    renderMathSafe(el.followupAnswer);
  } else {
    el.followupAnswer.hidden = true;
  }
}

function handleCheckStep() {
  const shard = getActiveShard();
  if (!shard) return;
  const kc = shard.kcs[state.activeKcIndex] || shard.kcs[0];
  const step = kc?.steps?.[state.activeStepIndex];
  if (!step) return;

  const userVal = step.answer_type === "choice" && Object.keys(step.options || {}).length > 0
    ? state.selectedOption
    : state.textInput;
  const res = gradeStep(step, userVal, state.lang);
  state.lastFeedback = res;
  if (res.correct) {
    state.solvedSteps.add(`${kc.kc_id}:${state.activeStepIndex}`);
  }
  renderProblem(kc);
}

function handleShowHint() {
  const shard = getActiveShard();
  if (!shard) return;
  const kc = shard.kcs[state.activeKcIndex] || shard.kcs[0];
  const step = kc?.steps?.[state.activeStepIndex];
  const maxHints = (step?.hints || []).length;
  if (maxHints > 0) {
    state.hintLevel = Math.min(maxHints, state.hintLevel + 1);
    renderProblem(kc);
  }
}

function selectKc(idx) {
  state.activeKcIndex = idx;
  state.activeStepIndex = 0;
  state.selectedOption = "";
  state.textInput = "";
  state.hintLevel = 0;
  state.lastFeedback = null;
  state.activeFollowupIdx = -1;
  renderActiveWorkspace();
}

async function selectUnit(unitId) {
  const unitMeta = state.index?.units.find((u) => u.unit_id === unitId);
  if (!unitMeta) return;
  state.activeUnitId = unitId;
  renderCatalog();

  if (!state.shardCache.has(unitMeta.shard_path)) {
    const resp = await fetch(`./bundle/${unitMeta.shard_path}`);
    if (!resp.ok) throw new Error(`Failed to load shard ${unitMeta.shard_path}`);
    const shardData = await resp.json();
    state.shardCache.set(unitMeta.shard_path, shardData);
  }

  const shard = state.shardCache.get(unitMeta.shard_path);
  const firstVisualIdx = shard?.kcs?.findIndex((k) => Boolean(k.srcdoc || k.diagram_svg)) ?? 0;
  selectKc(firstVisualIdx >= 0 ? firstVisualIdx : 0);
}

async function handleOptInWebGpu() {
  const copy = UI_COPY[state.lang];
  el.webgpuStatus.hidden = false;
  if (!("gpu" in navigator) || !navigator.gpu) {
    el.webgpuStatus.textContent = copy.webgpuUnsupported;
    return;
  }
  el.webgpuStatus.textContent = copy.webgpuChecking;
  try {
    const adapter = await navigator.gpu.requestAdapter();
    if (!adapter) {
      el.webgpuStatus.textContent = copy.webgpuNoAdapter;
      return;
    }
    const info = adapter.info?.architecture || adapter.info?.vendor || "WebGPU Adapter";
    el.webgpuStatus.textContent = copy.webgpuReady.replace("{info}", String(info));
  } catch {
    el.webgpuStatus.textContent = copy.webgpuNoAdapter;
  }
}

function bindEvents() {
  el.langZh.addEventListener("click", () => {
    state.lang = "zh";
    renderChrome();
    renderCatalog();
    renderActiveWorkspace();
  });
  el.langEn.addEventListener("click", () => {
    state.lang = "en";
    renderChrome();
    renderCatalog();
    renderActiveWorkspace();
  });
  for (const btn of [el.filterAll, el.filterCn, el.filterIntl]) {
    btn.addEventListener("click", () => {
      state.trackFilter = btn.dataset.track || "all";
      renderChrome();
      renderCatalog();
    });
  }
  el.checkBtn.addEventListener("click", handleCheckStep);
  el.hintBtn.addEventListener("click", handleShowHint);
  el.nextStepBtn.addEventListener("click", () => {
    state.activeStepIndex += 1;
    state.selectedOption = "";
    state.textInput = "";
    state.hintLevel = 0;
    state.lastFeedback = null;
    renderActiveWorkspace();
  });
  el.webgpuBtn.addEventListener("click", handleOptInWebGpu);
  window.addEventListener("message", (ev) => {
    if (!el.kitFrame || el.iframeWrap?.hidden) return;
    if (ev.source !== el.kitFrame.contentWindow) return;
    if (ev.origin !== "null" && ev.origin !== window.location.origin) return;
    const data = ev.data;
    if (!data || typeof data !== "object") return;
    if (data.type !== "lucern-kit-height" && data.type !== "lk:height") return;
    const rawH = Number(data.height);
    if (!Number.isFinite(rawH) || rawH <= 0) return;
    const clamped = Math.max(380, Math.min(760, Math.ceil(rawH) + 8));
    el.kitFrame.style.height = `${clamped}px`;
  });
}

async function init() {
  renderChrome();
  bindEvents();
  const resp = await fetch("./bundle/index.json");
  if (!resp.ok) {
    el.unitTitle.textContent = "Failed to load ./bundle/index.json";
    return;
  }
  state.index = await resp.json();
  renderCatalog();
  if (state.index?.units?.length) {
    await selectUnit(state.index.units[0].unit_id);
  }
}

const startPlayground = () => {
  init().catch((err) => {
    el.unitTitle.textContent = String(err?.message || err);
  });
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", startPlayground);
} else {
  startPlayground();
}
