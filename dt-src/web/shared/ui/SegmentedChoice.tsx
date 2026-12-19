import type { LucideIcon } from "lucide-react";
import Tooltip from "./Tooltip";
import type { KeyboardEvent } from "react";

/** A single tab stop with immediate selection on arrow, Home and End. */
export function SegmentedChoice<T extends string>({
  label, value, options, onChange, iconsOnly = false, includeOrigin = false,
}: {
  label: string;
  value?: T | null;
  iconsOnly?: boolean;
  includeOrigin?: boolean;
  options: readonly { value: T; label: string; icon?: LucideIcon }[];
  onChange: (value: T, origin?: { x: number; y: number }) => void;
}) {
  const selected = Math.max(0, options.findIndex(option => option.value === value));
  function move(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = options.length - 1;
    const target = { ArrowLeft: index ? index - 1 : last, ArrowUp: index ? index - 1 : last,
      ArrowRight: index === last ? 0 : index + 1, ArrowDown: index === last ? 0 : index + 1,
      Home: 0, End: last }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    const targetBtn = event.currentTarget.closest('[role="radiogroup"]')?.querySelectorAll("button")[target];
    targetBtn?.focus();
    if (includeOrigin) {
      const rect = targetBtn?.getBoundingClientRect();
      onChange(
        options[target].value,
        rect ? { x: Math.round(rect.left + rect.width / 2), y: Math.round(rect.top + rect.height / 2) } : undefined,
      );
    } else {
      onChange(options[target].value);
    }
  }
  return (
    <div className={iconsOnly ? "lk-seg dt-layout-options" : "lk-seg max-w-full flex-wrap"} role="radiogroup" aria-label={label}>
      {options.map((option, index) => {
        const Icon = iconsOnly && option.icon;
        const control = <button key={option.value} type="button" role="radio" aria-checked={value === option.value}
          tabIndex={index === selected ? 0 : -1} onKeyDown={event => move(event, index)}
          onClick={(event) => {
            if (includeOrigin) {
              const rect = event.currentTarget.getBoundingClientRect();
              const pointerHit = event.clientX > 0 || event.clientY > 0;
              onChange(option.value, {
                x: pointerHit ? event.clientX : Math.round(rect.left + rect.width / 2),
                y: pointerHit ? event.clientY : Math.round(rect.top + rect.height / 2),
              });
            } else {
              onChange(option.value);
            }
          }}
          className="text-xs focus-visible:outline-2 focus-visible:outline-ring">
          {Icon ? <><Icon size={16} aria-hidden /><span className="sr-only">{option.label}</span></> : option.label}
        </button>;
        return Icon ? <Tooltip key={option.value} label={option.label}>{control}</Tooltip> : control;
      })}
    </div>
  );
}
