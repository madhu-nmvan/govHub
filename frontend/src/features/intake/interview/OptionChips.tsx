import { cn } from "@/shared/lib/format";
import { IconCheck } from "@/shared/ui/icons";

/**
 * The control a fixed-option question deserves inside the form views.
 *
 * These used to render as a free-text box ("Separate multiple answers with
 * commas"), so any text at all could be filed against a ten-option governance
 * question — and closed types are scored 95% relevant by construction
 * precisely because picking off a published list was assumed to be the only
 * possibility. RBI.7 ("what data will the solution leverage") drives which
 * teams trigger, so a typo there is a routing decision, not a typo.
 *
 * Chips rather than checkboxes so this reads as the same control the
 * conversational flow already uses (AnswerControls) — same classes, no new
 * CSS. Draft state stays the comma-joined string both form views already
 * keep, which round-trips safely because no option text contains a comma.
 */
export function OptionChips({
  id,
  label,
  options,
  value,
  disabled,
  multiple,
  onChange,
}: {
  id: string;
  label: string;
  options: string[];
  /** Comma-joined selection, the form views' existing draft representation. */
  value: string;
  disabled?: boolean;
  multiple: boolean;
  onChange: (next: string) => void;
}) {
  const selected = value.split(",").map((item) => item.trim()).filter(Boolean);

  function toggle(option: string) {
    if (!multiple) {
      onChange(selected.includes(option) ? "" : option);
      return;
    }
    // Rebuilt in the published option order rather than click order, so the
    // same set of answers always reads back the same way.
    const next = selected.includes(option)
      ? selected.filter((item) => item !== option)
      : options.filter((o) => o === option || selected.includes(o));
    onChange(next.join(", "));
  }

  return (
    <div className="ctl wrap" id={id} role="group" aria-label={label}>
      {options.map((option) => {
        const on = selected.includes(option);
        return (
          <button
            key={option}
            type="button"
            className={cn("opt", multiple && "multi", on && "on")}
            disabled={disabled}
            aria-pressed={on}
            onClick={() => toggle(option)}
          >
            {multiple && <span className="box">{on && <IconCheck size={9} />}</span>}
            {option}
          </button>
        );
      })}
    </div>
  );
}
