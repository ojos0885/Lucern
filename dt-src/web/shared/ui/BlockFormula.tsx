"use client";

import { useCallback, useState, type HTMLAttributes } from "react";
import { useTranslation } from "react-i18next";
import { MathCopyButton } from "./MathCopyButton";

type Props = HTMLAttributes<HTMLSpanElement> & {
  tex?: string;
  onExploreInLab?: (tex: string) => void;
};

/** The typeset body is synchronous, including on the server. Only add actions after
 * checking the enclosing DOM so a quiz option never contains a nested control. */
export function BlockFormula({ tex, onExploreInLab, className, ...body }: Props) {
  const { t } = useTranslation();
  const [interactive, setInteractive] = useState(false);
  const identifyHost = useCallback((node: HTMLSpanElement | null) => {
    if (node) setInteractive(!node.closest('button, a[href], summary, label, [role="button"], [role="radio"], [role="option"], [role="menuitem"]'));
  }, []);
  return (
    <span className="dt-math-display group relative block max-w-full" ref={identifyHost}>
      <span {...body} className={className || "katex-display"}
        tabIndex={interactive ? 0 : undefined} role={interactive ? "group" : undefined}
        aria-label={interactive ? t("Scrollable formula") : undefined} />
      {interactive && tex && <MathCopyButton tex={tex} onExploreInLab={onExploreInLab} />}
    </span>
  );
}
