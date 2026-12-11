/**
 * Compatibility facade for Pyodide WASM execution & deterministic code grading.
 *
 * Delegates all runtime execution, double-layer iframe+Worker isolation, offline
 * `/pyodide/` asset bridging, and 16GB-laptop memory governance to
 * `@/lib/pyodide-runtime` while preserving every historical export symbol.
 */

export {
  ALLOWED_PYODIDE_MIRROR_HOSTS,
  DEFAULT_PYODIDE_INDEX_URL,
  FASTLY_PYODIDE_INDEX_URL,
  LOCAL_PYODIDE_INDEX_URL,
  PASS3_PYODIDE_TEMPLATES,
  abortCurrentPyodideRun,
  buildSandboxIframeHtml,
  detectRequiredPyodidePackages,
  getPyodideIndexUrl,
  getPyodideKernelState,
  gradePythonCodeInPyodide,
  isAllowedPyodideIndexUrl,
  isLocalPyodideIndexUrl,
  isSafePyodideAssetFilename,
  normalizePyodideIndexUrl,
  probePyodideIndexUrl,
  resetPyodideWorker,
  runPyodideCode,
  setPyodideIndexUrl,
  subscribePyodideKernelState,
  type AllowedPyodidePackage,
  type PyodideCodeGradeVerdict,
  type PyodideKernelState,
  type PyodideRunOptions,
  type PyodideRunResult,
  type PyodideStage,
  type PyodideStageEvent,
  type PyodideTableOutput,
  type PyodideTemplate,
} from "@/lib/pyodide-runtime";
