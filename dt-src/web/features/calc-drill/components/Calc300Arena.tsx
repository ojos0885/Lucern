"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  HelpCircle,
  Loader2,
  RefreshCw,
  Send,
  Sparkles,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { Tooltip } from "@/shared/ui/Tooltip";
import {
  createCalcSession,
  fetchCalcCurriculum,
  gradeCalcAttempt,
  type CalcCurriculumResponse,
  type CalcGradeResponse,
  type CalcLevelSummary,
  type CalcSessionResponse,
  type CalcTrack,
} from "../transport/calc-drill-api";

export interface Calc300ArenaProps {
  initialLevel?: number | null;
  initialTrack?: "M1" | "M2" | "M3";
  onTrackChange?: (track: "M1" | "M2" | "M3") => void;
  onAttemptGraded?: (result: CalcGradeResponse) => void;
  directorSessionId?: string;
  directorItemId?: string;
  workspaceId?: string;
}

const TRACK_OPTIONS: readonly { id: CalcTrack; count: number }[] = [
  { id: "M1", count: 300 },
  { id: "M2", count: 260 },
  { id: "M3", count: 272 },
];

function wrapDisplayLatex(raw: string): string {
  const trimmed = (raw || "").trim();
  if (!trimmed) return "";
  const unwrapped = trimmed
    .replace(/^\$\$([\s\S]+)\$\$$/, "$1")
    .replace(/^\$([\s\S]+)\$$/, "$1")
    .replace(/^\\\[([\s\S]+)\\\]$/, "$1")
    .replace(/^\\\(([\s\S]+)\\\)$/, "$1")
    .trim();
  if (!unwrapped) return "";
  const body = unwrapped.includes("\\displaystyle")
    ? unwrapped
    : `\\displaystyle ${unwrapped}`;
  return `$$${body}$$`;
}

function delimitBareLevelMath(raw: string): string {
  const text = (raw || "").trim();
  if (!text) return "";
  const parts = text.split(
    /(\$\$[\s\S]+?\$\$|\$[^$\n]+\$|\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\])/g,
  );
  return parts
    .map((part, idx) => {
      if (idx % 2 === 1) return part;
      return part.replace(
        /(^|[\s（(【·：:])([^\s$<>“”"'，。；：、（）【】]*?(?:\^\{|_\{|\\[a-zA-Z]{2,})[^\s$<>“”"'，。；：、（）【】]*)/g,
        (_m, prefix: string, expr: string) => {
          const trailingMatch = expr.match(/([.,;!?]+)$/);
          const trailing = trailingMatch ? trailingMatch[1] : "";
          const core = trailing ? expr.slice(0, -trailing.length) : expr;
          return `${prefix}$${core}$${trailing}`;
        },
      );
    })
    .join("");
}

function formatStudentMisconceptionLabel(
  code: string,
  t: (key: string, options?: Record<string, unknown>) => string,
): string {
  switch (code) {
    case "uc_indef_const_c_missing":
      return t("calcDrill.misconceptions.uc_indef_const_c_missing", {
        defaultValue: "不定积分漏写 +C",
      });
    case "uc_antideriv_abs_ln_miss":
      return t("calcDrill.misconceptions.uc_antideriv_abs_ln_miss", {
        defaultValue: "对数原函数漏写绝对值",
      });
    case "uc_defint_signed_area_mix":
      return t("calcDrill.misconceptions.uc_defint_signed_area_mix", {
        defaultValue: "混淆定积分与几何面积",
      });
    case "uc_defint_sym_wallis_err":
      return t("calcDrill.misconceptions.uc_defint_sym_wallis_err", {
        defaultValue: "对称区间或华里士系数错误",
      });
    case "uc_deriv_def_h_scale_err":
      return t("calcDrill.misconceptions.uc_deriv_def_h_scale_err", {
        defaultValue: "导数定义增量配比有误",
      });
    case "uc_double_int_polar_r":
      return t("calcDrill.misconceptions.uc_double_int_polar_r", {
        defaultValue: "极坐标重积分漏乘 r",
      });
    case "uc_equiv_inf_in_sum":
      return t("calcDrill.misconceptions.uc_equiv_inf_in_sum", {
        defaultValue: "加减项误用等价无穷小",
      });
    case "uc_ibp_sign_or_uv_swap":
      return t("calcDrill.misconceptions.uc_ibp_sign_or_uv_swap", {
        defaultValue: "分部积分符号或 u/dv 选反",
      });
    case "uc_implicit_y_prime_miss":
      return t("calcDrill.misconceptions.uc_implicit_y_prime_miss", {
        defaultValue: "隐函数求导漏乘 y'",
      });
    case "uc_important_lim_form":
      return t("calcDrill.misconceptions.uc_important_lim_form", {
        defaultValue: "重要极限配型有误",
      });
    case "uc_improper_sing_missed":
      return t("calcDrill.misconceptions.uc_improper_sing_missed", {
        defaultValue: "反常积分漏判区间瑕点",
      });
    case "uc_leibniz_binom_miss":
      return t("calcDrill.misconceptions.uc_leibniz_binom_miss", {
        defaultValue: "高阶导数漏组合数系数",
      });
    case "uc_lhopital_not_indet":
      return t("calcDrill.misconceptions.uc_lhopital_not_indet", {
        defaultValue: "非未定式误用洛必达法则",
      });
    case "uc_limit_arith_exist_req":
      return t("calcDrill.misconceptions.uc_limit_arith_exist_req", {
        defaultValue: "未定式未化简直接拆极限",
      });
    case "uc_log_diff_power_base_mix":
    case "uc_log_diff_power_exp_mix":
      return t("calcDrill.misconceptions.uc_log_diff_power_base_mix", {
        defaultValue: "幂指函数求导公式混用",
      });
    case "uc_ode_char_root_mult":
      return t("calcDrill.misconceptions.uc_ode_char_root_mult", {
        defaultValue: "特征方程重根或复根形式有误",
      });
    case "uc_ode_homog_only":
      return t("calcDrill.misconceptions.uc_ode_homog_only", {
        defaultValue: "非齐次微分方程漏加特解",
      });
    case "uc_one_sided_lim_sign":
      return t("calcDrill.misconceptions.uc_one_sided_lim_sign", {
        defaultValue: "左右极限符号或趋向判断有误",
      });
    case "uc_param_d2y_dx2_omit_dt":
      return t("calcDrill.misconceptions.uc_param_d2y_dx2_omit_dt", {
        defaultValue: "参数方程二阶导漏除 x'(t)",
      });
    case "uc_partial_var_not_fixed":
      return t("calcDrill.misconceptions.uc_partial_var_not_fixed", {
        defaultValue: "求偏导未固定其余自变量",
      });
    case "uc_riemann_sum_dx_range":
      return t("calcDrill.misconceptions.uc_riemann_sum_dx_range", {
        defaultValue: "积分和步长或上下限误判",
      });
    case "uc_squeeze_mono_bound_miss":
      return t("calcDrill.misconceptions.uc_squeeze_mono_bound_miss", {
        defaultValue: "夹逼放缩或单调有界条件不足",
      });
    case "uc_trig_subst_back_var":
      return t("calcDrill.misconceptions.uc_trig_subst_back_var", {
        defaultValue: "换元积分后忘回代原变量",
      });
    case "uc_var_upper_int_chain":
      return t("calcDrill.misconceptions.uc_var_upper_int_chain", {
        defaultValue: "变上限积分求导漏乘链式项",
      });
    case "chain_rule_missing_inner":
      return t("calcDrill.misconceptions.chain_rule_missing_inner", {
        defaultValue: "复合函数求导漏乘内层导数",
      });
    case "sign_inversion":
      return t("calcDrill.misconceptions.sign_inversion", {
        defaultValue: "正负号符号反号",
      });
    case "trig_function_swap":
      return t("calcDrill.misconceptions.trig_function_swap", {
        defaultValue: "三角函数求导对象混淆",
      });
    case "integral_bounds_not_updated":
      return t("calcDrill.misconceptions.integral_bounds_not_updated", {
        defaultValue: "定积分换元漏改上下限",
      });
    case "coefficient_dropped":
      return t("calcDrill.misconceptions.coefficient_dropped", {
        defaultValue: "漏写常系数或缩放因子",
      });
    default:
      return t("calcDrill.commonPitfallBadge", {
        defaultValue: "常见易错点",
      });
  }
}

const LEVEL_PAGE_SIZE = 30;

const answerShortcuts = [
  { key: "exp", label: "eˣ", prefix: "e^(", suffix: ")" },
  { key: "log", label: "ln|x|", prefix: "ln|", suffix: "|" },
  { key: "sqrt", label: "√x", prefix: "sqrt(", suffix: ")" },
  { key: "square", label: "x²", prefix: "(", suffix: ")^2" },
  { key: "pi", label: "π", prefix: "π", suffix: "" },
  { key: "infinity", label: "∞", prefix: "∞", suffix: "" },
  { key: "constant", label: "+C", prefix: "+C", suffix: "" },
] as const;

export function Calc300Arena({
  initialLevel = null,
  initialTrack = "M1",
  onTrackChange,
  onAttemptGraded,
  directorSessionId,
  directorItemId,
  workspaceId,
}: Calc300ArenaProps) {
  const { t, i18n } = useTranslation();
  const zh = Boolean(i18n.language?.toLowerCase().startsWith("zh"));

  const [track, setTrack] = useState<CalcTrack>(initialTrack);
  const [curriculum, setCurriculum] = useState<CalcCurriculumResponse | null>(null);
  const [curriculumLoading, setCurriculumLoading] = useState(true);
  const [curriculumError, setCurriculumError] = useState<string | null>(null);

  const [activeDomainId, setActiveDomainId] = useState<string>("ALL");
  const [levelWindowState, setLevelWindowState] = useState<{
    key: string;
    limit: number;
  }>({ key: "", limit: LEVEL_PAGE_SIZE });
  const [selectedLevelNo, setSelectedLevelNo] = useState<number | null>(
    typeof initialLevel === "number" && Number.isFinite(initialLevel)
      ? initialLevel
      : null,
  );

  const [seedNonce, setSeedNonce] = useState<number>(0);
  const [customSeed, setCustomSeed] = useState<number | undefined>(undefined);
  const [session, setSession] = useState<CalcSessionResponse | null>(null);
  const [sessionLoading, setSessionLoading] = useState(false);
  const [sessionError, setSessionError] = useState<string | null>(null);

  const [answer, setAnswer] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const feedbackRef = useRef<HTMLDivElement>(null);
  const [submitting, setSubmitting] = useState(false);
  const [showHint, setShowHint] = useState(false);
  const [gradeResult, setGradeResult] = useState<CalcGradeResponse | null>(null);
  const [gradeError, setGradeError] = useState<string | null>(null);

  const itemShownAtRef = useRef<number>(Date.now());
  const firstInputAtRef = useRef<number | null>(null);
  const gradingEpoch = useRef(0);

  useEffect(() => {
    if (
      typeof initialLevel === "number" &&
      Number.isFinite(initialLevel) &&
      initialLevel >= 1 &&
      initialLevel <= 300
    ) {
      setSelectedLevelNo(initialLevel);
      setGradeResult(null);
      setGradeError(null);
      setAnswer("");
      setShowHint(false);
    }
  }, [initialLevel]);

  useEffect(() => {
    let active = true;
    setCurriculumLoading(true);
    setCurriculumError(null);
    void fetchCalcCurriculum(track, workspaceId)
      .then((res) => {
        if (!active) return;
        setCurriculum(res);
      })
      .catch((err) => {
        if (!active) return;
        setCurriculumError(
          err instanceof Error
            ? err.message
            : t("calcDrill.loadCurriculumError", {
                defaultValue: "Could not load calculation levels.",
              }),
        );
      })
      .finally(() => {
        if (active) setCurriculumLoading(false);
      });
    return () => {
      active = false;
    };
  }, [track, workspaceId, t]);

  const allTrackLevels = useMemo<CalcLevelSummary[]>(() => {
    if (!curriculum) return [];
    return curriculum.domains.flatMap((d) => d.levels);
  }, [curriculum]);

  useEffect(() => {
    if (!curriculum || allTrackLevels.length === 0) return;
    if (
      selectedLevelNo === null ||
      !allTrackLevels.some((lv) => lv.level_no === selectedLevelNo)
    ) {
      setSelectedLevelNo(allTrackLevels[0].level_no);
    }
  }, [allTrackLevels, curriculum, selectedLevelNo]);

  useEffect(() => {
    if (!selectedLevelNo) return;
    let active = true;
    setSubmitting(false);
    setSessionLoading(true);
    setSessionError(null);
    setGradeResult(null);
    setGradeError(null);
    setAnswer("");
    setShowHint(false);
    firstInputAtRef.current = null;

    void createCalcSession(
      selectedLevelNo,
      {
        track,
        ...(customSeed !== undefined ? { seed: customSeed } : {}),
        count: 1,
      },
      workspaceId,
    )
      .then((res) => {
        if (!active) return;
        setSession(res);
        itemShownAtRef.current = Date.now();
      })
      .catch((err) => {
        if (!active) return;
        setSession(null);
        setSessionError(
          err instanceof Error
            ? err.message
            : t("calcDrill.loadSessionError", {
                defaultValue: "Could not generate drill item.",
              }),
        );
      })
      .finally(() => {
        if (active) setSessionLoading(false);
      });
    return () => {
      active = false;
      // An earlier grade belongs to its original question, track and workspace.
      gradingEpoch.current += 1;
    };
  }, [selectedLevelNo, track, customSeed, seedNonce, workspaceId, t]);

  const visibleDomains = useMemo(() => {
    if (!curriculum) return [];
    return curriculum.domains.filter((d) => d.levels.length > 0);
  }, [curriculum]);

  const visibleLevels = useMemo<CalcLevelSummary[]>(() => {
    if (!curriculum) return [];
    if (activeDomainId === "ALL") return allTrackLevels;
    return (
      curriculum.domains.find((d) => d.domain_id === activeDomainId)?.levels ?? []
    );
  }, [activeDomainId, allTrackLevels, curriculum]);

  const levelWindowKey = `${track}:${activeDomainId}`;
  const effectiveLevelLimit =
    levelWindowState.key === levelWindowKey
      ? levelWindowState.limit
      : LEVEL_PAGE_SIZE;

  const displayedLevels = useMemo<CalcLevelSummary[]>(() => {
    if (visibleLevels.length <= effectiveLevelLimit) return visibleLevels;
    const sliced = visibleLevels.slice(0, effectiveLevelLimit);
    if (
      selectedLevelNo !== null &&
      !sliced.some((lv) => lv.level_no === selectedLevelNo)
    ) {
      const selectedItem = visibleLevels.find(
        (lv) => lv.level_no === selectedLevelNo,
      );
      if (selectedItem) return [...sliced, selectedItem];
    }
    return sliced;
  }, [visibleLevels, effectiveLevelLimit, selectedLevelNo]);

  const currentLevelMeta = useMemo<CalcLevelSummary | null>(() => {
    if (selectedLevelNo === null) return null;
    return allTrackLevels.find((lv) => lv.level_no === selectedLevelNo) ?? null;
  }, [allTrackLevels, selectedLevelNo]);

  const nextLevelNo = useMemo<number | null>(() => {
    if (selectedLevelNo === null || allTrackLevels.length === 0) return null;
    const idx = allTrackLevels.findIndex((lv) => lv.level_no === selectedLevelNo);
    if (idx >= 0 && idx + 1 < allTrackLevels.length) {
      return allTrackLevels[idx + 1].level_no;
    }
    return null;
  }, [allTrackLevels, selectedLevelNo]);

  const activeItem = session?.items[0] ?? null;
  // Older runtimes only supplied Chinese text. Prefer the requested language
  // when present while keeping those sessions readable after an upgrade.
  const promptText = (!zh && activeItem?.prompt_en) || activeItem?.prompt_zh;
  const strategyHint = (!zh && activeItem?.hint_en) || activeItem?.hint_zh;
  const formatHint = (!zh && activeItem?.expected_format_hint_en) || activeItem?.expected_format_hint_zh;
  const feedback = (!zh && gradeResult?.feedback_en) || gradeResult?.feedback_zh;
  const correction = (!zh && gradeResult?.zero_spoiler_hint_en) || gradeResult?.zero_spoiler_hint_zh;

  const handleTrackSwitch = useCallback(
    (nextTrack: CalcTrack) => {
      if (nextTrack === track) return;
      setTrack(nextTrack);
      setActiveDomainId("ALL");
      setCustomSeed(undefined);
      setGradeResult(null);
      setGradeError(null);
      onTrackChange?.(nextTrack);
    },
    [onTrackChange, track],
  );

  const handleRerollSeed = useCallback(() => {
    const nextSeed = Math.floor(Math.random() * 1_000_000) + 1;
    setCustomSeed(nextSeed);
    setSeedNonce((n) => n + 1);
  }, []);

  const handleSelectLevel = useCallback((levelNo: number) => {
    setSelectedLevelNo(levelNo);
    setCustomSeed(undefined);
    setGradeResult(null);
    setGradeError(null);
    setAnswer("");
    setShowHint(false);
  }, []);

  function updateAnswer(value: string) {
    firstInputAtRef.current ??= Date.now();
    setAnswer(value);
  }

  function insertShortcut({ prefix, suffix }: (typeof answerShortcuts)[number]) {
    const input = inputRef.current;
    if (!input || submitting) return;
    const start = input.selectionStart ?? answer.length;
    const end = input.selectionEnd ?? start;
    const selected = suffix ? answer.slice(start, end) : "";
    const replacement = prefix + selected + suffix;
    const next = answer.slice(0, start) + replacement + answer.slice(end);
    const cursor = start + (selected ? replacement.length : prefix.length);
    updateAnswer(next);
    requestAnimationFrame(() => {
      if (!input.isConnected || input.disabled || input.value !== next) return;
      input.focus({ preventScroll: true });
      input.setSelectionRange(cursor, cursor);
    });
  }

  useEffect(() => {
    const node = feedbackRef.current;
    if (node && node.getBoundingClientRect().bottom > window.innerHeight - 16) {
      node.scrollIntoView?.({ block: "nearest" });
    }
  }, [gradeResult, gradeError]);

  const handleSubmit = useCallback(async () => {
    if (!activeItem || selectedLevelNo === null || submitting || !answer.trim()) {
      return;
    }
    const epoch = ++gradingEpoch.current;
    setSubmitting(true);
    setGradeError(null);
    const nowMs = Date.now();
    const elapsedSec = Math.max(
      0,
      Number(((nowMs - itemShownAtRef.current) / 1000).toFixed(2)),
    );
    const firstInputMs =
      firstInputAtRef.current !== null
        ? Math.max(0, firstInputAtRef.current - itemShownAtRef.current)
        : undefined;

    try {
      const result = await gradeCalcAttempt(
        selectedLevelNo,
        {
          seed: activeItem.seed,
          answer: answer.trim(),
          elapsed_sec: elapsedSec,
          track,
          workspace_id: workspaceId,
          first_input_ms: firstInputMs,
        },
        workspaceId,
      );
      if (epoch !== gradingEpoch.current) return;
      setShowHint(false);
      setGradeResult(result);
      setCurriculum((prev) => {
        if (!prev) return prev;
        let completedDelta = 0;
        let masteredDelta = 0;
        const nextDomains = prev.domains.map((dom) => {
          let domCompletedDelta = 0;
          const nextLevels = dom.levels.map((lv) => {
            if (lv.level_no !== result.level_no) return lv;
            const wasDone = lv.status === "completed" || lv.status === "mastered";
            const nowDone =
              result.level_progress.status === "completed" ||
              result.level_progress.status === "mastered";
            if (!wasDone && nowDone) {
              completedDelta += 1;
              domCompletedDelta += 1;
            }
            if (
              lv.status !== "mastered" &&
              result.level_progress.status === "mastered"
            ) {
              masteredDelta += 1;
            }
            return {
              ...lv,
              status: result.level_progress.status,
              attempts_count: result.level_progress.attempts_count,
              streak: result.level_progress.streak,
            };
          });
          return {
            ...dom,
            completed_count: dom.completed_count + domCompletedDelta,
            levels: nextLevels,
          };
        });
        return {
          ...prev,
          completed_levels: prev.completed_levels + completedDelta,
          mastered_levels: prev.mastered_levels + masteredDelta,
          domains: nextDomains,
        };
      });
      onAttemptGraded?.(result);
    } catch (err) {
      if (epoch !== gradingEpoch.current) return;
      setGradeError(
        err instanceof Error
          ? err.message
          : t("calcDrill.gradeError", {
              defaultValue: "Could not submit your answer. Please retry.",
            }),
      );
    } finally {
      if (epoch === gradingEpoch.current) setSubmitting(false);
    }
  }, [activeItem, answer, onAttemptGraded, selectedLevelNo, submitting, t, track, workspaceId]);

  const trackLabel = useCallback(
    (id: CalcTrack, count: number) => {
      if (id === "M1") {
        return t("calcDrill.trackM1", {
          count,
          defaultValue: "Math I ({{count}})",
        });
      }
      if (id === "M2") {
        return t("calcDrill.trackM2", {
          count,
          defaultValue: "Math II ({{count}})",
        });
      }
      return t("calcDrill.trackM3", {
        count,
        defaultValue: "Math III ({{count}})",
      });
    },
    [t],
  );

  return (
    <section
      data-testid="calc300-arena"
      className="space-y-4 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-5"
    >
      {/* Header + M1/M2/M3 Track Switcher */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border)] pb-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[16px] font-semibold text-[var(--foreground)]">
              {t("calcDrill.arenaTitle", {
                defaultValue: "300-Level Calculation Drill",
              })}
            </h2>
            {directorSessionId ? (
              <span
                data-testid="calc300-director-badge"
                data-director-item={directorItemId || ""}
                className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--foreground)]"
              >
                <Sparkles size={12} aria-hidden="true" />
                <span>
                  {t("calcDrill.directorWarmupTag", {
                    defaultValue: "Guided Warmup",
                  })}
                </span>
              </span>
            ) : null}
          </div>
          <p className="text-[12.5px] text-[var(--muted-foreground)]">
            {curriculum
              ? t("calcDrill.progressSummary", {
                  completed: curriculum.completed_levels,
                  mastered: curriculum.mastered_levels,
                  total: curriculum.total_levels,
                  defaultValue:
                    "{{completed}} / {{total}} completed · {{mastered}} fluent",
                })
              : t("calcDrill.arenaSubtitle", {
                  defaultValue:
                    "Steady symbolic practice with zero-spoiler hints and no countdown pressure.",
                })}
          </p>
        </div>

        <div
          role="group"
          aria-label={t("calcDrill.trackSwitcherAria", {
            defaultValue: "Exam math track",
          })}
          className="inline-flex flex-wrap items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--background)] p-1"
        >
          {TRACK_OPTIONS.map((opt) => {
            const active = track === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                data-testid={`calc300-track-${opt.id}`}
                aria-pressed={active}
                onClick={() => handleTrackSwitch(opt.id)}
                className={`min-h-[34px] rounded-full px-3 text-[12.5px] font-semibold transition-colors ${
                  active
                    ? "bg-[var(--primary)] text-[var(--primary-foreground)]"
                    : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                }`}
              >
                {trackLabel(opt.id, opt.count)}
              </button>
            );
          })}
        </div>
      </div>

      {/* Domain filter pills */}
      <div
        data-testid="calc300-domain-filter"
        className="flex flex-wrap items-center gap-1.5"
      >
        <button
          type="button"
          data-testid="calc300-domain-ALL"
          aria-pressed={activeDomainId === "ALL"}
          onClick={() => setActiveDomainId("ALL")}
          className={`min-h-[32px] rounded-full border px-3 text-[12px] font-medium transition-colors ${
            activeDomainId === "ALL"
              ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
              : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
          }`}
        >
          {t("calcDrill.allDomains", { defaultValue: "All domains" })}
        </button>
        {visibleDomains.map((dom) => {
          const active = activeDomainId === dom.domain_id;
          return (
            <button
              key={dom.domain_id}
              type="button"
              data-testid={`calc300-domain-${dom.domain_id}`}
              aria-pressed={active}
              onClick={() => setActiveDomainId(dom.domain_id)}
              className={`min-h-[32px] rounded-full border px-3 text-[12px] font-medium transition-colors ${
                active
                  ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              <InlineMathText
                text={delimitBareLevelMath(zh ? dom.title_zh : dom.title_en)}
                inlineDisplayMath
              />
              {" "}
              <span className="tabular-nums text-[var(--muted-foreground)]">
                ({dom.completed_count}/{dom.total_count})
              </span>
            </button>
          );
        })}
      </div>

      {curriculumError ? (
        <div
          role="alert"
          className="rounded-xl border border-[var(--destructive)] bg-[var(--background)] px-4 py-3 text-[13px] text-[var(--danger-text)]"
        >
          {curriculumError}
        </div>
      ) : null}

      <div className="grid min-w-0 grid-cols-1 gap-4 min-[1140px]:grid-cols-12">
        {/* Level selector list */}
        <div className="max-h-[200px] min-w-0 overflow-y-auto min-[1140px]:max-h-[420px] rounded-xl border border-[var(--border)] bg-[var(--background)] p-2.5 min-[1140px]:col-span-5">
          {curriculumLoading ? (
            <div className="flex items-center justify-center gap-2 py-12 text-[13px] text-[var(--muted-foreground)]">
              <Loader2 size={15} className="animate-spin" aria-hidden="true" />
              <span>
                {t("calcDrill.loadingLevels", {
                  defaultValue: "Loading calculation levels…",
                })}
              </span>
            </div>
          ) : visibleLevels.length === 0 ? (
            <p className="py-8 text-center text-[13px] text-[var(--muted-foreground)]">
              {t("calcDrill.emptyDomain", {
                defaultValue: "No levels in this track domain.",
              })}
            </p>
          ) : (
            <div className="grid grid-cols-1 gap-1.5">
              {displayedLevels.map((lv) => {
                const selected = lv.level_no === selectedLevelNo;
                const statusColor =
                  lv.status === "mastered"
                    ? "var(--success)"
                    : lv.status === "completed"
                      ? "var(--warning)"
                      : "var(--muted-foreground)";
                return (
                  <button
                    key={lv.level_no}
                    type="button"
                    data-testid={`calc300-level-${lv.level_no}`}
                    aria-pressed={selected}
                    onClick={() => handleSelectLevel(lv.level_no)}
                    className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left transition-colors ${
                      selected
                        ? "border-[var(--primary)] bg-[var(--card)]"
                        : "border-transparent hover:border-[var(--border)] hover:bg-[var(--card)]"
                    }`}
                  >
                    <span className="flex w-full min-w-0 flex-col gap-1">
                      <span className="flex flex-wrap items-baseline justify-between gap-1.5">
                        <span className="shrink-0 whitespace-nowrap text-xs font-semibold tabular-nums text-[var(--primary)]">
                          {lv.code}
                        </span>
                        <span className="text-xs font-medium" style={{ color: statusColor }}>
                          {lv.status === "mastered"
                            ? t("calcDrill.statusMastered", { defaultValue: "Fluent" })
                            : lv.status === "completed"
                              ? t("calcDrill.statusCompleted", { defaultValue: "Passed" })
                              : t("calcDrill.statusAvailable", { defaultValue: "Ready" })}
                        </span>
                      </span>
                      <span className="text-[13px] font-medium leading-snug text-[var(--foreground)] [overflow-wrap:anywhere]">
                        <InlineMathText
                          text={delimitBareLevelMath(zh ? lv.title_zh : lv.title_en)}
                          inlineDisplayMath
                        />
                      </span>
                    </span>
                  </button>
                );
              })}
              {visibleLevels.length > displayedLevels.length ? (
                <button
                  type="button"
                  data-testid="calc300-load-more-levels"
                  onClick={() =>
                    setLevelWindowState({
                      key: levelWindowKey,
                      limit: effectiveLevelLimit + LEVEL_PAGE_SIZE,
                    })
                  }
                  className="mt-1 inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-xs font-medium tabular-nums text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                >
                  <span>{t("Load more")}</span>
                  <span>
                    ({displayedLevels.length}/{visibleLevels.length})
                  </span>
                </button>
              ) : null}
            </div>
          )}
        </div>

        {/* Active problem & grading panel */}
        <div className="min-w-0 space-y-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 min-[1140px]:col-span-7">
          {currentLevelMeta ? (
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-baseline gap-2">
                  <span className="shrink-0 whitespace-nowrap rounded-md bg-[var(--secondary)] px-2 py-0.5 text-xs font-semibold tabular-nums text-[var(--primary)]">
                    {currentLevelMeta.code}
                  </span>
                  <h3 className="min-w-0 break-words text-[15px] font-semibold text-[var(--foreground)]">
                    <InlineMathText
                      text={delimitBareLevelMath(
                        zh
                          ? currentLevelMeta.title_zh
                          : currentLevelMeta.title_en,
                      )}
                      inlineDisplayMath
                    />
                  </h3>
                </div>
                <p className="mt-1 text-[12px] text-[var(--muted-foreground)] tabular-nums">
                  {t("calcDrill.levelMeta", {
                    difficulty: currentLevelMeta.difficulty,
                    attempts: currentLevelMeta.attempts_count,
                    streak: currentLevelMeta.streak,
                    defaultValue:
                      "Level {{difficulty}} · {{attempts}} attempts · Streak {{streak}}",
                  })}
                </p>
              </div>
              <button
                type="button"
                data-testid="calc300-reroll-btn"
                onClick={handleRerollSeed}
                disabled={sessionLoading}
                className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
              >
                <RefreshCw size={13} aria-hidden="true" />
                <span>
                  {t("calcDrill.rerollSeed", { defaultValue: "New variation" })}
                </span>
              </button>
            </div>
          ) : null}

          {sessionLoading ? (
            <div className="flex items-center justify-center gap-2 py-12 text-[13px] text-[var(--muted-foreground)]">
              <Loader2 size={16} className="animate-spin" aria-hidden="true" />
              <span>
                {t("calcDrill.generatingPrompt", {
                  defaultValue: "Preparing calculation prompt…",
                })}
              </span>
            </div>
          ) : sessionError ? (
            <div
              role="alert"
              className="rounded-lg border border-[var(--destructive)] bg-[var(--card)] px-3.5 py-2.5 text-[13px] text-[var(--danger-text)]"
            >
              {sessionError}
            </div>
          ) : activeItem ? (
            <div className="space-y-2.5">
              <div
                data-testid="calc300-prompt"
                className="rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2"
              >
                {promptText ? (
                  <p className="mb-2 text-[13.5px] leading-relaxed text-[var(--foreground)]">
                    <InlineMathText text={promptText} />
                  </p>
                ) : null}
                <div
                  data-testid="calc300-prompt-formula"
                  className="my-1 flex min-h-[52px] w-full min-w-0 items-center justify-center overflow-x-auto rounded-lg bg-[var(--background)] px-3 py-2 text-center text-[20px] leading-relaxed text-[var(--foreground)]"
                >
                  <div className="min-w-0 max-w-full overflow-x-auto">
                    <InlineMathText text={wrapDisplayLatex(activeItem.prompt_latex)} />
                  </div>
                </div>
                {formatHint ? (
                  <p className="mt-1 text-[12px] text-[var(--muted-foreground)]">
                    {formatHint}
                  </p>
                ) : null}
              </div>

              {strategyHint ? (
                <div>
                  <button
                    type="button"
                    data-testid="calc300-hint-toggle"
                    onClick={() => setShowHint((prev) => !prev)}
                    className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-[var(--warning)] hover:underline"
                  >
                    <HelpCircle size={14} aria-hidden="true" />
                    <span>
                      {showHint
                        ? t("calcDrill.hideHint", { defaultValue: "Hide strategy hint" })
                        : t("calcDrill.showHint", { defaultValue: "Show strategy hint" })}
                    </span>
                  </button>
                  {showHint ? (
                    <div className="mt-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-2.5 text-[12.5px] text-[var(--foreground)]">
                      <InlineMathText text={strategyHint} />
                    </div>
                  ) : null}
                </div>
              ) : null}

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleSubmit();
                }}
                className="space-y-1.5"
              >
                <div
                  role="group"
                  aria-label={t("calcDrill.shortcuts")}
                  data-testid="calc300-symbol-bar"
                  className="flex flex-wrap items-center gap-1"
                >
                  {answerShortcuts.map((shortcut) => (
                    <Tooltip key={shortcut.key} label={t(`calcDrill.insert.${shortcut.key}`)}>
                      <button
                        type="button"
                        disabled={submitting}
                        data-testid={`calc300-symbol-${shortcut.key}`}
                        aria-label={t(`calcDrill.insert.${shortcut.key}`)}
                        onMouseDown={(event) => event.preventDefault()}
                        onClick={() => insertShortcut(shortcut)}
                        className="inline-flex h-7 min-w-8 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--card)] px-2 font-serif text-sm text-[var(--foreground)] hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
                      >
                        {shortcut.label}
                      </button>
                    </Tooltip>
                  ))}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    ref={inputRef}
                    type="text"
                    value={answer}
                    onChange={(event) => updateAnswer(event.target.value)}
                    disabled={submitting}
                    data-testid="calc300-answer-input"
                    aria-label={t("calcDrill.answerAria", {
                      defaultValue: "Calculation answer",
                    })}
                    placeholder={t("calcDrill.answerPlaceholder", {
                      defaultValue: "Enter symbolic expression or number, e.g. 1/2 or ln|x| + C",
                    })}
                    className="min-h-[40px] min-w-0 flex-[1_1_12.5rem] rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-[13.5px] text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
                  />
                  <button
                    type="submit"
                    data-testid="calc300-submit-btn"
                    disabled={submitting || !answer.trim()}
                    className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-4 text-[13px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95 disabled:opacity-50"
                  >
                    {submitting ? (
                      <Loader2 size={14} className="animate-spin" aria-hidden="true" />
                    ) : (
                      <Send size={14} aria-hidden="true" />
                    )}
                    <span>
                      {t("calcDrill.submitBtn", { defaultValue: "Check answer" })}
                    </span>
                  </button>
                </div>
              </form>

              {gradeError ? (
                <div
                  ref={feedbackRef}
                  role="alert"
                  className="rounded-lg border border-[var(--destructive)] bg-[var(--card)] px-3.5 py-2.5 text-[12.5px] text-[var(--danger-text)]"
                >
                  {gradeError}
                </div>
              ) : null}

              {gradeResult ? (
                <div
                  ref={feedbackRef}
                  data-testid="calc300-feedback"
                  role="status"
                  className="scroll-mb-5 space-y-1.5 rounded-xl border bg-[var(--card)] p-3"
                  style={{
                    borderColor: gradeResult.passed ? "var(--success)" : "var(--primary)",
                  }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div
                      className="inline-flex items-center gap-1.5 text-[13.5px] font-semibold"
                      style={{
                        color: gradeResult.passed ? "var(--success)" : "var(--primary)",
                      }}
                    >
                      {gradeResult.passed ? (
                        <CheckCircle2 size={15} aria-hidden="true" />
                      ) : (
                        <HelpCircle size={15} aria-hidden="true" />
                      )}
                      <span>
                        {gradeResult.passed
                          ? t("calcDrill.passedHeading", {
                              defaultValue: "Verified accurate",
                            })
                          : t("calcDrill.retryHeading", {
                              defaultValue: "Check this step",
                            })}
                      </span>
                    </div>
                    {gradeResult.misconception_code ? (
                      <span className="inline-flex min-w-0 flex-wrap items-baseline gap-1.5 text-xs text-[var(--muted-foreground)]">
                        {t("calcDrill.reviewFocus")}
                        <span
                          data-testid="calc300-misconception-code"
                          data-misconception-code={gradeResult.misconception_code}
                          className="rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-0.5 text-[12px] font-medium text-[var(--warning)]"
                        >
                          {formatStudentMisconceptionLabel(
                            gradeResult.misconception_code,
                            t,
                          )}
                        </span>
                      </span>
                    ) : null}
                  </div>

                  <p className="text-[13px] leading-relaxed text-[var(--foreground)]">
                    <InlineMathText text={feedback ?? ""} />
                  </p>

                  {!gradeResult.passed && correction && (!showHint || correction !== strategyHint) ? (
                    <p
                      data-testid="calc300-zero-spoiler-hint"
                      className="rounded-lg bg-[var(--secondary)] px-3 py-2 text-[12.5px] text-[var(--foreground)]"
                    >
                      <InlineMathText text={correction} />
                    </p>
                  ) : null}

                  {gradeResult.passed && gradeResult.expected_latex ? (
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <div
                        data-testid="calc300-expected-latex"
                        className="flex flex-wrap items-baseline gap-1.5 text-[13px] text-[var(--muted-foreground)]"
                      >
                        <span className="font-medium text-[var(--foreground)]">
                          {t("calcDrill.standardAnswerLabel", {
                            defaultValue: "Standard answer:",
                          })}
                        </span>
                        <InlineMathText
                          text={wrapDisplayLatex(gradeResult.expected_latex)}
                          inlineDisplayMath
                        />
                      </div>
                      {nextLevelNo !== null ? (
                        <button
                          type="button"
                          data-testid="calc300-next-level-btn"
                          onClick={() => handleSelectLevel(nextLevelNo)}
                          className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 text-[12.5px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-95"
                        >
                          <span>
                            {t("calcDrill.nextLevelBtn", {
                              defaultValue: "Next level",
                            })}
                          </span>
                          <ArrowRight size={13} aria-hidden="true" />
                        </button>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      </div>
    </section>
  );
}

export default Calc300Arena;
