export { FormulaAnatomyDialog } from "./components/FormulaAnatomyDialog";
export {
  FormulaAnatomyHost,
  closeFormulaAnatomy,
  useFormulaAnatomyOpen,
} from "./components/FormulaAnatomyHost";
export { MarkdownFormulaTriggerBridge } from "./components/MarkdownFormulaTriggerBridge";
export {
  FORMULA_ANATOMY_OPEN_EVENT,
  FORMULA_STEP_DRILL_EVENT,
  dispatchDrillFormulaStep,
  dispatchOpenFormulaAnatomy,
  type DrillFormulaStepDetail,
  type FormulaAnatomyEntrySource,
  type OpenFormulaAnatomyDetail,
} from "./model/events";
export {
  buildFormulaCacheKey,
  clearFormulaAnatomyCache,
  readCachedFormulaAnatomy,
  writeCachedFormulaAnatomy,
} from "./model/cache";
export {
  buildHighlightedHeroLatex,
  extractFormulaFromSelection,
  extractPrimaryDisplayFormula,
  normalizeClientLatex,
  normalizeStepAttempt,
} from "./model/formula-detect";
export {
  analyzeFormulaAnatomy,
  type FormulaAnatomyRequest,
  type FormulaAnatomyResponse,
  type FormulaCrossPageOrigin,
  type FormulaDerivationStep,
  type FormulaQuadrantAnalogy,
  type FormulaQuadrants,
  type FormulaSpan,
  type FormulaSymbolItem,
  type FormulaSympyVerification,
  type SympyCheckDetail,
} from "./transport/formula-anatomy-client";
