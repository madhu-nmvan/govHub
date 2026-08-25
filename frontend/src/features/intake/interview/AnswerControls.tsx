import { useEffect, useRef, useState } from "react";
import type { QuestionType } from "@/shared/api/types";
import { cn } from "@/shared/lib/format";
import { elaborationFor } from "@/shared/lib/elaboration";
import { IconArrowUp, IconCheck, IconUpload } from "@/shared/ui/icons";

interface AnswerControlsProps {
  questionId: string;
  type: QuestionType;
  options: string[];
  disabled?: boolean;
  autoFocus?: boolean;
  /** The question and its guidance, so a closed question can offer the way
   * out its own help text promises. See lib/elaboration. */
  questionText?: string;
  helpText?: string | null;
  /** Free text on a CLOSED question goes here, not to `onSubmit`. It routes
   * through the assistant turn, which reads the message against the whole
   * pending bank and works out what it actually answers — "not sure, it's the
   * claims adjudication function" is not a boolean, and forcing it into one
   * would record a value the submitter never chose. Absent = no escape
   * offered, which is correct in the field-block editor. */
  onElaborate?: (text: string) => void;
  /** A chip click is already unambiguous structured input — submitted as the
   * literal value, no model call, no latency. */
  onSubmit: (value: unknown) => void;
  /** Present only where a document is a legitimate answer — team artifact
   * questions, which literally ask you to attach something. Without this the
   * composer promised "describe what you're attaching" while offering nowhere
   * to attach it, and the only upload control sat in the far-left rail. */
  onFiles?: (files: File[]) => void;
  uploading?: boolean;
}

/**
 * The fast, deterministic path for one question: Yes/No for booleans, option
 * chips for selects, multi-select chips plus a confirm for multiselects, a
 * typed field for everything else. Free text lives separately (FreeTextDock)
 * because it is never scoped to just the question on screen.
 */
export function AnswerControls({
  questionId,
  type,
  options,
  disabled,
  autoFocus,
  questionText,
  helpText,
  onElaborate,
  onSubmit,
  onFiles,
  uploading,
}: AnswerControlsProps) {
  const [multi, setMulti] = useState<string[]>([]);
  const [text, setText] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Answering blurs the field, because disabling a focused element blurs it —
  // and `autoFocus` is mount-only while this component is never remounted (it
  // resets via seenId instead). So after every single answer the caret was
  // silently gone and the next thing typed went nowhere. With ~160 team
  // questions that is 160 forced mouse trips back to the box.
  useEffect(() => {
    if (!disabled) inputRef.current?.focus();
  }, [disabled, questionId]);

  // Reset transient input when the question changes underneath us.
  const [seenId, setSeenId] = useState(questionId);
  if (seenId !== questionId) {
    setSeenId(questionId);
    setMulti([]);
    setText("");
  }

  /** Chips stay the primary path — a click is unambiguous, deterministic and
   * costs no model call. The escape sits under them, never in place of them. */
  const withEscape = (chips: React.ReactNode) =>
    onElaborate ? (
      <div className="ctl col">
        {chips}
        <Elaborate
          questionId={questionId}
          questionText={questionText ?? ""}
          helpText={helpText}
          disabled={disabled}
          onSend={onElaborate}
        />
      </div>
    ) : (
      chips
    );

  if (type === "boolean") {
    return withEscape(
      <div className="ctl">
        <button className="opt yes" disabled={disabled} onClick={() => onSubmit(true)}>
          Yes
        </button>
        <button className="opt no" disabled={disabled} onClick={() => onSubmit(false)}>
          No
        </button>
      </div>,
    );
  }

  if (type === "select" && options.length > 0) {
    return withEscape(
      <div className="ctl wrap">
        {options.map((opt) => (
          <button key={opt} className="opt" disabled={disabled} onClick={() => onSubmit(opt)}>
            {opt}
          </button>
        ))}
      </div>,
    );
  }

  if (type === "multiselect" && options.length > 0) {
    return (
      <div className="ctl col">
        <div className="ctl wrap">
          {options.map((opt) => {
            const on = multi.includes(opt);
            return (
              <button
                key={opt}
                className={cn("opt multi", on && "on")}
                disabled={disabled}
                aria-pressed={on}
                onClick={() =>
                  setMulti((prev) => (on ? prev.filter((o) => o !== opt) : [...prev, opt]))
                }
              >
                <span className="box">{on && <IconCheck size={9} />}</span>
                {opt}
              </button>
            );
          })}
        </div>
        <div className="ctl-foot">
          <span className="cnt">
            {multi.length === 0 ? "Select all that apply" : `${multi.length} selected`}
          </span>
          <button
            className="bk"
            disabled={disabled || multi.length === 0}
            onClick={() => {
              onSubmit(multi);
              setMulti([]);
            }}
          >
            Confirm selection
            <IconArrowUp size={12} />
          </button>
        </div>
        {onElaborate && (
          <Elaborate
            questionId={questionId}
            questionText={questionText ?? ""}
            helpText={helpText}
            disabled={disabled}
            onSend={onElaborate}
          />
        )}
      </div>
    );
  }

  const submitTyped = () => {
    const v = text.trim();
    if (!v) return;
    setText("");
    onSubmit(type === "number" ? Number(v) : v);
  };

  const typed = (
    <div className="ctl">
      {onFiles && (
        <>
          <input
            ref={fileRef}
            type="file"
            multiple
            accept=".docx,.pptx,.pdf"
            hidden
            onChange={(e) => {
              const files = Array.from(e.target.files ?? []);
              // Cleared so re-picking the same file still fires a change
              // event — otherwise a failed upload cannot be retried with the
              // same document, which is the most likely thing to retry.
              e.target.value = "";
              if (files.length) onFiles(files);
            }}
          />
          <button
            type="button"
            className={cn("ctl-attach", uploading && "busy")}
            disabled={disabled}
            title="Attach the artifact this team asked for"
            onClick={() => fileRef.current?.click()}
          >
            <IconUpload size={13} />
            {uploading ? "Reading…" : "Attach"}
          </button>
        </>
      )}
      <input
        ref={inputRef}
        className="ctl-input"
        value={text}
        autoFocus={autoFocus}
        disabled={disabled}
        placeholder={
          type === "date"
            ? "YYYY-MM-DD"
            : type === "number"
              ? "Enter a number"
              : onFiles
                ? "Attach a file, or describe what you're providing"
                : "Type your answer"
        }
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") submitTyped();
        }}
      />
      <button className="send" disabled={disabled || !text.trim()} onClick={submitTyped}>
        <IconArrowUp size={14} />
      </button>
    </div>
  );

  return typed;
}

/**
 * A text box under every closed question. Always, not conditionally.
 *
 * An earlier version tried to be clever — open the box only where the
 * question's guidance explicitly invited detail ("If unsure, provide details
 * about the function being modified"), a quiet link everywhere else. That
 * gets the common case right and the judgement call wrong: whether two chips
 * are enough is the SUBMITTER's call, not a regex's, and a governance answer
 * that needs a caveat needs it whether or not the workbook thought to say so.
 * Guessing wrong costs a real answer; showing an extra box costs a row of
 * pixels.
 *
 * What survives from that idea is the placeholder: where the question does
 * name what it wants, it says so in the workbook's own words rather than a
 * generic "type your answer".
 *
 * Routed to the assistant, NOT to `onSubmit`. "Not sure — it's the claims
 * adjudication function" is not a boolean, and coercing it into one would
 * record a Yes or a No the submitter never chose. The assistant turn reads it
 * against the pending bank and works out what it actually answers.
 */
function Elaborate({
  questionId,
  questionText,
  helpText,
  disabled,
  onSend,
}: {
  questionId: string;
  questionText: string;
  helpText?: string | null;
  disabled?: boolean;
  onSend: (text: string) => void;
}) {
  const { invited, placeholder } = elaborationFor(questionText, helpText);
  const [value, setValue] = useState("");

  // Reset per question, or a half-typed answer follows the submitter onto
  // the next one.
  const [seen, setSeen] = useState(questionId);
  if (seen !== questionId) {
    setSeen(questionId);
    setValue("");
  }

  function send() {
    const v = value.trim();
    if (!v) return;
    setValue("");
    onSend(v);
  }

  return (
    <div className={cn("ctl-elab", invited && "invited")}>
      <span className="ctl-elab-cue">
        {invited ? "This question asks for detail:" : "Or answer in your own words:"}
      </span>
      <div className="ctl">
        <input
          className="ctl-input"
          value={value}
          disabled={disabled}
          placeholder={placeholder}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") send();
          }}
        />
        <button className="send" disabled={disabled || !value.trim()} onClick={send}>
          <IconArrowUp size={14} />
        </button>
      </div>
    </div>
  );
}
