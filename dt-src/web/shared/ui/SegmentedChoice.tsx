import type { KeyboardEvent } from "react";

/** A single tab stop with immediate selection on arrow, Home and End. */
export function SegmentedChoice<T extends string>({
  label, value, options, onChange,
}: {
  label: string;
  value?: T | null;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  const selected = Math.max(0, options.findIndex(option => option.value === value));
  function move(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = options.length - 1;
    const target = { ArrowLeft: index ? index - 1 : last, ArrowUp: index ? index - 1 : last,
      ArrowRight: index === last ? 0 : index + 1, ArrowDown: index === last ? 0 : index + 1,
      Home: 0, End: last }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    event.currentTarget.parentElement?.querySelectorAll("button")[target]?.focus();
    onChange(options[target].value);
  }
  return (
    <div className="lk-seg max-w-full flex-wrap" role="radiogroup" aria-label={label}>
      {options.map((option, index) => (
        <button key={option.value} type="button" role="radio" aria-checked={value === option.value}
          tabIndex={index === selected ? 0 : -1} onKeyDown={event => move(event, index)}
          onClick={() => onChange(option.value)}
          className="text-xs focus-visible:outline-2 focus-visible:outline-ring">
          {option.label}
        </button>
      ))}
    </div>
  );
}
