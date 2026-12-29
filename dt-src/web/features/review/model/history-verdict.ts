import type { TFunction } from "i18next";

export function historyVerdictLabel(code: string, t: TFunction): string {
  switch (code) {
    case "independent":
      return t("reviewWorkbench.history.verdict.independent");
    case "hinted":
      return t("reviewWorkbench.history.verdict.hinted");
    case "wrong":
      return t("reviewWorkbench.history.verdict.wrong");
    case "revealed":
      return t("reviewWorkbench.history.verdict.revealed");
    case "appealed":
      return t("reviewWorkbench.history.verdict.appealed");
    case "cram":
      return t("reviewWorkbench.history.verdict.cram");
    case "self_report":
      return t("reviewWorkbench.history.verdict.self_report");
    case "ungraded":
      return t("reviewWorkbench.history.verdict.ungraded");
    default:
      return code;
  }
}
