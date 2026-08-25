import { useRef, useState } from "react";
import type { Answer, QuestionType } from "@/shared/api/types";
import { isPrefill } from "@/shared/api/types";
import { PENDING_SCORE } from "@/shared/api/queries";
import { BANK_BY_ID } from "@/shared/lib/questionBank.generated";
import { OptionChips } from "@/features/intake/interview/OptionChips";
import { useFlip } from "@/shared/lib/flip";
import {
  cn,
  formatAnswerValue,
  formatRelevancePct,
  PREFILL_GATE,
  relevanceColorVar,
  relevanceExplain,
  SOURCE_BADGE,
} from "@/shared/lib/format";
import { display, full } from "@/shared/lib/questionText";
import { IconCheck, IconFile, IconPencil, IconX } from "@/shared/ui/icons";
import { Tooltip } from "@/shared/ui/Tooltip";
import { AnswerCitation } from "@/features/intake/interview/AnswerCitation";

interface AnswerLedgerProps {
  answers: Answer[];
  busyQuestionId?: string | null;
  /** Writes through POST /answer — the only way an answer ever changes. */
  onSubmit: (questionId: string, value: unknown) => void;
  readOnly?: boolean;
  /** documentId -> filename, so an artifact answer can name the file it
   * rests on rather than showing a raw uuid. */
  documentNames?: Record<string, string>;
  /** "flat" (default) is the dense divided list every other screen already
   * uses — unchanged, so nothing there shifts under this. "cards" is a
   * deliberately roomier, separated-card treatment for contexts where each
   * answer is its own decision worth its own surface (the confirm gate),
   * not a row in a long audit list. Same data, same handlers, same
   * accept/edit/reject logic underneath either way — only the shell differs. */
  cardStyle?: "flat" | "cards";
}

/** Unscored (null/undefined) sorts as if fully confident — the common case
 * today is a deterministic direct answer that's always had a real score, so
 * treating "no score yet" as urgent would be a false alarm, not caution. */
function byRelevanceAscending(a: Answer, b: Answer): number {
  const av = a.relevanceScore ?? 1;
  const bv = b.relevanceScore ?? 1;
  return av - bv;
}

/** The relevance ring — a small SVG progress ring, the same donut motif the
 * app already uses for "how resolved is this" elsewhere, scaled up and given
 * the score's own colour arc. A number alone answers "how sure"; a ring
 * answers it at a glance from across the card, the way a battery icon reads
 * faster than "62%" does. The number stays, in neutral ink — legible is not
 * optional, the ring is the addition, not the number's replacement. */
function RelevanceRing({ score }: { score: number }) {
  const pct = Math.round(score * 100);
  const r = 15;
  const c = 2 * Math.PI * r;
  return (
    <Tooltip content={relevanceExplain(score)} style={{ display: "inline-flex" }}>
      <span className="conf-ring-wrap" aria-label={`Answer match ${pct} percent`}>
        <small>Match</small>
        <span className="conf-ring" style={{ ["--conf-color" as string]: relevanceColorVar(score) }}>
          <svg width="36" height="36" viewBox="0 0 36 36" aria-hidden>
            <circle cx="18" cy="18" r={r} fill="none" stroke="var(--line)" strokeWidth="3" />
            <circle
              cx="18"
              cy="18"
              r={r}
              fill="none"
              stroke="var(--conf-color)"
              strokeWidth="3"
              strokeLinecap="round"
              strokeDasharray={c}
              strokeDashoffset={c - (c * pct) / 100}
              transform="rotate(-90 18 18)"
            />
          </svg>
          <b className="conf-ring-pct">{pct}%</b>
        </span>
      </span>
    </Tooltip>
  );
}

/**
 * Everything on record, and where each piece came from.
 *
 * Machine-derived answers (a document pre-fill, an AI inference) are rendered
 * as proposals: they carry their evidence and relevance score, and a human has
 * to accept, edit or reject each one. Rejecting writes `null`, which the
 * routing engine reads as "still unanswered" — so nothing is ever routed off
 * an unconfirmed guess.
 *
 * Both groups sort least-confident first: the answer most worth a second
 * look — a prefill the model wasn't sure of, a typed answer that scored as
 * vague — sits closest to the top of its group. The ones nothing needs to be
 * done about sink toward the bottom, exactly where "greyed out and out of
 * the way" belongs.
 */
export function AnswerLedger({
  answers,
  busyQuestionId,
  onSubmit,
  readOnly,
  documentNames,
  cardStyle = "flat",
}: AnswerLedgerProps) {
  const ref = useRef<HTMLDivElement>(null);
  useFlip(ref);

  if (answers.length === 0) {
    return <div className="empty2">Nothing on record yet — the first answer lands here.</div>;
  }
  const pending = [...answers.filter(isPrefill)].sort(byRelevanceAscending);
  const settled = [...answers.filter((a) => !isPrefill(a))].sort(byRelevanceAscending);

  return (
    <div className={cn("ledger", cardStyle === "cards" && "ledger-cards")} ref={ref}>
      {pending.map((a) => (
        <LedgerRow
          key={a.questionId}
          answer={a}
          busy={busyQuestionId === a.questionId}
          onSubmit={onSubmit}
          readOnly={readOnly}
          documentNames={documentNames}
          cardStyle={cardStyle}
        />
      ))}
      {settled.map((a) => (
        <LedgerRow
          key={a.questionId}
          answer={a}
          busy={busyQuestionId === a.questionId}
          onSubmit={onSubmit}
          readOnly={readOnly}
          documentNames={documentNames}
          cardStyle={cardStyle}
        />
      ))}
    </div>
  );
}

export function LedgerRow({
  answer,
  busy,
  onSubmit,
  readOnly,
  flipId = answer.questionId,
  showQuestion = true,
  documentNames,
  cardStyle = "flat",
  inlineChatEdit = false,
  answerType,
  answerOptions,
}: {
  answer: Answer;
  busy: boolean;
  onSubmit: (questionId: string, value: unknown) => void;
  readOnly?: boolean;
  /** documentId -> filename, for resolving an artifact answer's documentIds.
   * Omitted where the caller has no document context; the ids then simply
   * aren't rendered rather than showing raw uuids. */
  documentNames?: Record<string, string>;
  /** Off when the surrounding context already states the question — in the
   * team-questions chat the AI turn directly above IS the question, so
   * repeating it inside the answer bubble is pure duplication. */
  showQuestion?: boolean;
  /** FLIP identity for this row, or `null` to opt out entirely. Callers that
   * already FLIP an ancestor (TeamQuestionMap flips whole team groups) must
   * pass null: nesting a FLIP target inside another compounds both
   * transforms, and the row visibly drifts away from the block it belongs
   * to for the length of the animation. */
  flipId?: string | null;
  cardStyle?: "flat" | "cards";
  /** The chat already supplies the surrounding bubble. Editing there should
   * feel like changing a message, not opening a miniature form with a second
   * set of Save/Cancel buttons. */
  inlineChatEdit?: boolean;
  answerType?: QuestionType;
  /** The question's published option list, for callers holding a question the
   * intake bank doesn't (team questions). Intake rows resolve their own. */
  answerOptions?: string[];
}) {
  // Falling back to the bank rather than requiring every caller to thread it
  // through: an intake row that doesn't know its own question's type used to
  // save a bare string into a multiselect, which the backend now (rightly)
  // refuses. Resolving it here fixes every intake surface at once.
  const bankQuestion = BANK_BY_ID[answer.questionId];
  const questionType = answerType ?? bankQuestion?.type;
  const questionOptions = answerOptions ?? bankQuestion?.options ?? [];
  const picksFromList =
    (questionType === "select" || questionType === "multiselect") && questionOptions.length > 0;

  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(() => formatAnswerValue(answer.value));
  const saving = answer.relevanceScore === PENDING_SCORE;
  const prefill = isPrefill(answer);
  const badge = SOURCE_BADGE[answer.source];
  const isList = Array.isArray(answer.value);
  const isBool = typeof answer.value === "boolean";
  const blank = answer.value === null || answer.value === undefined || answer.value === "";
  const hasScore = !saving && answer.relevanceScore !== null && answer.relevanceScore !== undefined;

  // Explicit, deliberate paths only: typing into the draft never submits
  // anything by itself (onChange only updates local state below), and this
  // is the ONE function that ever calls onSubmit — reached from a named
  // button click (Accept, Save, or Reject) or the Enter key, never from a
  // blur, a re-render, or a bulk action sweeping past this row. An edited
  // value counts the moment you say so, not before.
  function save(value: unknown) {
    setEditing(false);
    onSubmit(answer.questionId, value);
  }

  function beginEditing() {
    setDraft(blank ? "" : formatAnswerValue(answer.value));
    setEditing(true);
  }

  function saveDraft() {
    const value = draft.trim();
    if (!value) return;
    if (questionType === "boolean") {
      const normalized = value.toLowerCase();
      if (["yes", "true"].includes(normalized)) save(true);
      else if (["no", "false"].includes(normalized)) save(false);
      return;
    }
    if (questionType === "number") {
      const numberValue = Number(value);
      if (Number.isFinite(numberValue)) save(numberValue);
      return;
    }
    if (questionType === "multiselect") {
      const picked = value.split(",").map((item) => item.trim()).filter(Boolean);
      // Only values the question actually offers. Anything else is not a
      // shorter answer, it is a different question's answer — and the backend
      // refuses it now, so sending it would only surface as an error.
      const valid = questionOptions.length
        ? picked.filter((item) => questionOptions.includes(item))
        : picked;
      if (!valid.length) return;
      save(valid);
      return;
    }
    if (questionType === "select" && questionOptions.length && !questionOptions.includes(value)) {
      return;
    }
    save(value);
  }

  const editControl = editing && picksFromList ? (
    // A question with a published option list is edited by picking from it,
    // never by typing. The old free-text box let arbitrary text be filed
    // against a fixed-option governance question — and RBI.7's answer decides
    // which teams the package routes to.
    <div className="lrow-edit">
      <OptionChips
        id={`lrow-edit-${answer.questionId}`}
        label={answer.text || answer.questionId}
        options={questionOptions}
        value={draft}
        multiple={questionType === "multiselect"}
        onChange={setDraft}
      />
      <button className="miniB y" disabled={!draft.trim()} onClick={saveDraft}>
        Save
      </button>
      <button className="miniB n" onClick={() => setEditing(false)}>
        Cancel
      </button>
    </div>
  ) : editing && inlineChatEdit ? (
    <input
      className="lrow-inline-input"
      aria-label="Edit answer. Press Enter to save or Escape to cancel."
      autoFocus
      value={draft}
      placeholder={questionType === "boolean" ? "Type Yes or No and press Enter" : "Type an answer and press Enter"}
      onChange={(event) => setDraft(event.target.value)}
      onKeyDown={(event) => {
        if (event.key === "Enter") saveDraft();
        if (event.key === "Escape") setEditing(false);
      }}
    />
  ) : editing ? (
    <div className="lrow-edit">
      {isBool ? (
        <div className="ctl">
          <button className="opt yes" onClick={() => save(true)}>
            Yes
          </button>
          <button className="opt no" onClick={() => save(false)}>
            No
          </button>
        </div>
      ) : (
        <>
          <input
            className="ctl-input"
            autoFocus
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && draft.trim()) save(draft.trim());
              if (e.key === "Escape") setEditing(false);
            }}
          />
          <button className="miniB y" disabled={!draft.trim()} onClick={() => save(draft.trim())}>
            Save
          </button>
        </>
      )}
      <button className="miniB n" onClick={() => setEditing(false)}>
        Cancel
      </button>
    </div>
  ) : null;

  // A blank value with something in `coverage.givenUp` is not an omission —
  // the submitter WAS asked, repeatedly, and the AI decided further pressing
  // was unproductive (see should_keep_asking, app/coverage.py). Saying "Not
  // answered" here would be false: it reads as nobody having tried, when the
  // opposite happened and the reason is sitting right there in `notes`. Only
  // the requirement(s) actually given up get this treatment — a shorter
  // "Not answered" would still be correct for a row that is blank for some
  // other reason (e.g. genuinely never reached).
  const givenUpIds = answer.coverage?.givenUp ?? [];
  const givenUpNote = blank && givenUpIds.length > 0
    ? givenUpIds.map((id) => answer.coverage?.notes?.[id]).find(Boolean)
    : null;

  const valueDisplay = (
    <div className={cn("lrow-v", blank && "na")}>
      {/* A row only exists for a question that HAS been dealt with, so an
          empty value here is deliberate — not the "Not answered yet" that
          formatAnswerValue returns for the same input where no answer
          exists at all. Saying that to a reviewer would misreport a
          completed question as an omission. */}
      {givenUpNote ?? (blank ? "Not answered" : formatAnswerValue(answer.value))}
    </div>
  );

  const docList = answer.documentIds?.length > 0 && documentNames && (
    <div className="lrow-docs">
      {answer.documentIds.map((id) => (
        <span className="lrow-doc" key={id}>
          <IconFile size={10} />
          {documentNames[id] ?? "attached file"}
        </span>
      ))}
    </div>
  );

  const gate = prefill && !readOnly && !editing && (
    <div className="lrow-gate">
      <span className="gate-q">{PREFILL_GATE[answer.source]}</span>
      <button className="miniB y" disabled={busy} onClick={() => save(answer.value)}>
        <IconCheck size={10} />
        Accept
      </button>
      {!isList && (
        <button className="miniB n" disabled={busy} onClick={beginEditing}>
          <IconPencil size={10} />
          Edit
        </button>
      )}
      <button className="miniB n" disabled={busy} onClick={() => save(null)}>
        <IconX size={10} />
        {isList ? "Ask me instead" : "Reject"}
      </button>
    </div>
  );

  // ---- "cards": a separated, roomier surface — see the type's own comment
  // on AnswerLedgerProps for why this exists as a second shell rather than a
  // recolour of the first. Every handler and every branch above is shared;
  // only the arrangement below differs. ----
  if (cardStyle === "cards") {
    return (
      <div
        className={cn("lrow", "cards", prefill && "prefill", !prefill && "settled", (busy || saving) && "busy")}
        data-flip={flipId ?? undefined}
      >
        <div className="lrow-head">
          {showQuestion && (
            <div className="lrow-q" title={full(answer.text)}>
              {display(answer.text)}
            </div>
          )}
          {saving && <span className="spinner-ring sm" />}
          {hasScore && <RelevanceRing score={answer.relevanceScore as number} />}
        </div>

        {editing ? editControl : valueDisplay}
        {docList}

        <div className="lrow-meta">
          <span className={cn("bd", badge.className)}>
            <span className="dot" />
            {badge.label}
          </span>
          {answer.provenance && <AnswerCitation provenance={answer.provenance} />}
          {saving && (
            <span className="lrow-saving">
              <span className="spinner-ring sm" />
              checking your answer
            </span>
          )}
          {!readOnly && !editing && !prefill && !saving && (
            <button className="lrow-edit-btn" onClick={beginEditing} title="Change this answer">
              <IconPencil size={10} />
              change
            </button>
          )}
        </div>

        {gate}
      </div>
    );
  }

  // ---- "flat": unchanged from before — every other screen using this
  // component renders exactly this, byte for byte. ----
  return (
    <div
      className={cn("lrow", prefill && "prefill", !prefill && "settled", (busy || saving) && "busy")}
      data-flip={flipId ?? undefined}
    >
      {/* `display()`, not the raw stored text. Every other surface cleans the
          question before showing it; this one did not, so an ANSWERED row was
          the only place a submitter ever saw the workbook's own decoration —
          the `§ D.9` section code and the `– YES` trigger marker. The trigger
          marker is the worse half: it states the condition under which the
          question fires, so "…maintained? – YES" sitting above an answer of
          "No" reads as the app contradicting itself. The verbatim text is
          still one hover away, and is what the sealed record carries. */}
      {showQuestion && (
        <div className="lrow-q" title={full(answer.text)}>
          {display(answer.text)}
        </div>
      )}

      {editing ? editControl : valueDisplay}

      {/* The files behind an artifact answer, named. `provenance` also
          mentions them in prose, but a reviewer needs to see WHICH document
          is standing in for a required artifact without reading a sentence. */}
      {docList}

      <div className="lrow-meta">
        <span className={cn("bd", badge.className)}>
          <span className="dot" />
          {badge.label}
        </span>
        {answer.provenance && <AnswerCitation provenance={answer.provenance} />}
        {/* In flight: the answer is on screen the instant it is submitted, but
            its score comes from a live model call ~3s later. Saying so beats
            showing a 0% meter that is about to jump. */}
        {saving && (
          <span className="lrow-saving">
            <span className="spinner-ring sm" />
            checking your answer
          </span>
        )}
        {/* The match score, on hover only.
            A percentage printed under every single answer reads as the system
            grading the submitter, one row at a time, forever — and the number
            is only ever actionable on the few answers that scored badly. The
            assistant's spoken reaction already carries "this one needs a
            second look" in words; this is here for anyone who wants the
            actual figure behind that.
            Hidden with opacity rather than display:none deliberately: the
            width stays reserved so nothing shifts on hover, and it stays in
            the accessibility tree for screen readers, which cannot hover. */}
        {hasScore && (
          <span
            className="lrow-rel"
            aria-label={`Answer match ${formatRelevancePct(answer.relevanceScore as number)}`}
            title={relevanceExplain(answer.relevanceScore as number)}
          >
            Match{" "}
            <b style={{ color: relevanceColorVar(answer.relevanceScore as number) }}>
              {formatRelevancePct(answer.relevanceScore as number)}
            </b>
          </span>
        )}
        {!readOnly && !editing && !prefill && !saving && (
          <button className="lrow-edit-btn" onClick={beginEditing} title="Change this answer">
            <IconPencil size={10} />
            change
          </button>
        )}
      </div>

      {gate}
    </div>
  );
}
