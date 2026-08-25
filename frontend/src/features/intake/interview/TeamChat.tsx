import { useEffect, useRef, useState } from "react";
import type { AgentState, Answer, AnswerDraft, ChatTurn, Question, TurnProgress } from "@/shared/api/types";
import { isPrefill } from "@/shared/api/types";
import { formatAnswerValue, formatRelevancePct, plural, relevanceColorVar, relevanceExplain, relevanceTier, slaLabel, spokenAnswerValue } from "@/shared/lib/format";
import { asAsked, asConditional, reactionTo } from "@/shared/lib/conversational";
import { IconAlert, IconArrowRight, IconCheck, IconSparkle } from "@/shared/ui/icons";
import { OutstandingQuestions } from "@/features/intake/interview/OutstandingQuestions";
import { LedgerRow } from "@/features/intake/interview/AnswerLedger";
import { DraftAnswerCard } from "@/features/intake/interview/DraftAnswerCard";
import { BANK_BY_ID } from "@/shared/lib/questionBank.generated";
import { InlineChoices } from "@/features/intake/interview/InlineChoices";
import { isInlineChoice } from "@/features/intake/interview/choiceQuestions";
import { QuestionSource } from "@/features/intake/interview/QuestionSource";
import { engagementRoster, requestTypeOf, routingSummary } from "@/shared/lib/uiLanguage";

interface TeamChatProps {
  assistantAvatar: string;
  busy?: boolean;
  state: AgentState;
  /** The question on screen, if any. Absent once every team has what it needs. */
  question: Question | null;
  busyQuestionId?: string | null;
  /** What the submitter just said, echoed the instant they said it. */
  lastMessage?: string | null;
  /** The assistant's reply to the last free-text message, if there was one. */
  lastReply?: string | null;
  /** Server-written reaction to the answer just recorded; see IntakeChat. */
  aiReaction?: string;
  lastCaptured?: Answer[];
  /** Immutable snapshot of the question this free-text turn responded to.
   * The live question may advance before the reply lands. */
  lastQuestion?: Question | null;
  archivedTurns?: ChatTurn[];
  /** The round trip is in flight. */
  thinking?: boolean;
  /** What that round trip is doing right now, straight from the server, or
   *  null when there is nothing honest to report. Never a locally invented
   *  stage and never a locally written label — see the busy bubble below. */
  progress?: TurnProgress | null;
  /** When a whole reference-field group is being answered as one form, the
   *  group's name. The chat then asks for the GROUP rather than repeating one
   *  of its fields as a separate question. */
  blockGroup?: string | null;
  /** How many fields that group holds. */
  blockSize?: number;
  /** Told to the panel whenever the transcript grows. */
  onContentChange?: () => void;
  onAnswer: (questionId: string, value: unknown) => void;
  /** An answer the assistant proposed on the last turn, for the submitter to
   * edit or send. Belongs to that turn only — any other action clears it. */
  lastDraft?: AnswerDraft | null;
  /** Send a drafted answer. `edited` distinguishes agreeing with a draft from
   * rewriting it, which is a real difference to whoever reviews this. */
  onSendDraft?: (questionId: string, value: unknown, edited: boolean) => void;
  /** IntakeChat owns the uninterrupted first-phase history in the unified
   * workspace. Keep this opt-in for standalone uses of TeamChat. */
  includeIntakeHistory?: boolean;
  /** Open a still-unanswered question in Form view. Optional: without it the
   *  outstanding list renders as plain text rather than dead buttons. */
  onPickQuestion?: (questionId: string) => void;
  /** Has the submitter dealt with the low-relevance answers? Held by the
   *  panel so it survives this component re-rendering on every turn. */
  thinAcknowledged?: boolean;
  /** They pressed one of the checkpoint's actions. */
  onAcknowledgeThin?: () => void;
}

/** How the assistant SAYS a question — see lib/conversational.
 *
 * Presentation only. The stored text is verbatim enterprise content and is
 * never modified; the ledger, the tooltips and the sealed record all keep it.
 * This turns "Business Owner Supervisor Name" into something a person would
 * actually say out loud, because reading a form label under an avatar is what
 * made the assistant sound like a machine dictating field names. */
function ask(text: string, kind?: string | null): string {
  return asAsked(text, kind);
}

/**
 * What the assistant SAYS out loud.
 *
 * `conversationalText` is the reviewed human phrasing generated for this
 * question; `asAsked` is the deterministic local rewriter that has been doing
 * the job until now. The fallback is not defensive clutter — the phrasing pass
 * runs over the bank offline, so any question it has not reached yet arrives
 * with a null here, and the chat has to keep asking it perfectly well.
 *
 * Neither one is the question of record. `text` is, and <QuestionSource />
 * beside every one of these is how it stays reachable.
 */
function spokenAsk(
  conversationalText: string | null | undefined,
  text: string,
  kind?: string | null,
): string {
  const rewritten = conversationalText?.trim();
  if (!rewritten) return ask(text, kind);
  // A conditional still needs its cross-reference resolved even when the
  // phrasing has been reviewed. The phrasing pass did not treat "If you
  // selected yes" as a sheet artifact — it reads like part of the question
  // rather than a pointer at the row above — so the rewrite kept it, and
  // taking the reviewed text as final meant conditionals were the one kind
  // that lost the handling they most needed.
  return kind === "conditional" ? asConditional(rewritten) : rewritten;
}

/**
 * One asked question: the human phrasing, with the literal governance wording
 * parked at the right of the block behind the ⓘ.
 *
 * Every place the assistant asks something renders through here, so the
 * transcript cannot end up with some questions carrying their provenance and
 * others not — a submitter who learns the original is one click away has to
 * find it in the same place every time, or the affordance is worse than
 * useless.
 */
function AskedQuestion({
  spoken,
  literal,
  teams,
  rationale,
}: {
  spoken: string;
  literal: string;
  teams?: string | null;
  rationale?: string | null;
}) {
  return (
    <span className="tchat-q">
      <span className="tchat-q-text">{spoken}</span>
      <QuestionSource text={literal} teams={teams} rationale={rationale} />
    </span>
  );
}

/**
 * Round two as a conversation rather than a form.
 *
 * The question/answer pairs already happened in sequence — rendering them as
 * a transcript is just being honest about that, and it uses the vertical
 * space a single centred question card was wasting. Each answered pair is
 * an AI turn (which team wants what, and why it was activated) followed by
 * your reply, still carrying its source badge, relevance score and edit
 * control — the same LedgerRow the intake ledger and the team rail use, so
 * there is exactly one implementation of "an answer on record" in the app.
 *
 * Ordered by `state.teamQuestions`, which is the questionnaire order returned
 * by the backend. Answer writes and explanation-only turns can arrive in a
 * different insertion order, but they must never reshuffle the interview.
 */
export function TeamChat({
  assistantAvatar,
  onPickQuestion,
  thinAcknowledged,
  onAcknowledgeThin,
  busy,
  state,
  question,
  busyQuestionId,
  lastMessage,
  lastReply,
  aiReaction,
  lastCaptured,
  lastQuestion,
  archivedTurns = [],
  thinking,
  progress,
  blockGroup,
  blockSize,
  onContentChange,
  onAnswer,
  lastDraft,
  onSendDraft,
  includeIntakeHistory = true,
}: TeamChatProps) {
  const endRef = useRef<HTMLDivElement>(null);
  // Which of the flagged answers have been opened. Local because it is pure
  // progress feedback on a list that only exists while the checkpoint is up.
  const [visitedThin, setVisitedThin] = useState<Set<string>>(() => new Set());
  // Reopened after being dealt with. The card never disappears — see below.
  const [thinReopened, setThinReopened] = useState(false);
  const documentNames = Object.fromEntries(
    (state.documents ?? []).map((d) => [d.documentId, d.filename]),
  );
  const byId = new Map(state.teamQuestions.map((q) => [q.questionId, q]));
  const teamById = new Map(state.routing.triggered.map((t) => [t.teamId, t]));
  const intakeTurns = state.answers.filter((answer) =>
    answer.questionId in BANK_BY_ID && !isPrefill(answer) && answer.source !== "confirmed",
  );

  // Everything on record for a team question, in the published questionnaire
  // order. `existingAnswer` is the backend's answer bound to that question,
  // so a later "Why this?" exchange cannot move it to the end of the chat.
  const answered = state.teamQuestions.flatMap((item) => item.existingAnswer ? [item.existingAnswer] : []);

  // The transcript is what the SUBMITTER said, so unconfirmed prefills are
  // not in it.
  //
  // They used to be, and it made the conversation mostly fiction: a document
  // upload can fill dozens of questions at once, and each one rendered as an
  // "AI asked / you replied" pair for an exchange that never happened, with
  // an Accept / Edit / Reject card attached. Scrolling the chat meant
  // scrolling past forty things you never said to reach the one question
  // actually waiting on you.
  //
  // Nothing is lost or hidden: every prefill is still in the left column,
  // with the same LedgerRow and the same accept/edit/reject gate, grouped by
  // the team that asked — which is the right place to review a batch of them.
  // The banner below says how many are waiting there. And the moment one is
  // accepted it stops being a prefill and joins the transcript, because by
  // then it IS something the submitter said.
  // `skipped_by_user` deliberately STAYS in the transcript. It used to be
  // filtered out, from when a skip was something the model inferred and could
  // therefore be wrong about. Now it is a button the submitter pressed, and
  // hiding the result of a deliberate action makes the chat lie about what
  // happened — you press Skip, the question disappears, and there is no
  // longer any evidence you chose that rather than answering it.
  const turns = answered.filter((a) => !isPrefill(a) && a.source !== "confirmed");
  const lastCapturedIds = new Set((lastCaptured ?? []).map((answer) => answer.questionId));
  const historicalTurns = turns.filter((answer) => !lastCapturedIds.has(answer.questionId));
  const autofilled = answered.filter((a) => isPrefill(a) || a.source === "confirmed").length;
  // Same gap as IntakeChat: a document-extracted team-question answer never
  // becomes a `turn`, so reactionTo() never reacts to it — the conversation
  // stayed silent on a genuinely thin autofilled answer, same as round one.
  const lowRelevancePrefills = answered.filter(
    (a) =>
      (isPrefill(a) || a.source === "confirmed") &&
      a.relevanceScore !== null &&
      a.relevanceScore !== undefined &&
      relevanceTier(a.relevanceScore) === "low",
  );
  const answerReviewGroups = state.routing.triggered.map((team) => ({
    team,
    questions: state.teamQuestions.filter((item) =>
      item.appliesToTeams.includes(team.teamId) && item.existingAnswer !== null,
    ),
  })).filter((group) => group.questions.length > 0);

  // Informed teams are triggered too, but a team with nothing to decide
  // asks nothing — the filter above that drops zero-question teams was
  // silently dropping every informed team along with it, and "review by
  // team" ended up naming only the teams a submitter had to answer, with no
  // sign the others were even coming. This is the same {team, questions}
  // shape so it renders through the identical card below; questions is kept
  // (almost always empty) rather than assumed empty, in case an informed
  // team is ever given a question of its own later.
  const informedReviewGroups = state.routing.triggered
    .filter((team) => team.engagement === "informed")
    .map((team) => ({
      team,
      questions: state.teamQuestions.filter((item) =>
        item.appliesToTeams.includes(team.teamId) && item.existingAnswer !== null,
      ),
    }));

  // The optimistic write puts the just-submitted answer into state.answers
  // while `currentQuestion` still names that same question — the server has
  // not replied yet, so it does not know what to ask next. Rendering both
  // would show the question twice: once answered, once still being asked.
  //
  // Gated on `thinking` — WHILE a turn is actually in flight — because this
  // used to be true for exactly one reason: the optimistic write is ahead of
  // the server's confirmed state, a window that only exists mid-mutation.
  // A partial-coverage answer (see app/coverage.py) broke that assumption: a
  // question can now be a REAL, STANDING answer AND still `currentQuestion`
  // at the same time, for as many turns as coverage says something is still
  // missing — not a one-tick race, a legitimate state that persists across
  // reloads. Without the `thinking` gate, `answeredNow` latched permanently
  // true the moment a question got its first partial answer, `busyTurn`
  // followed it, and the turn showed "Checking what you shared…" forever —
  // with no request in flight, on a freshly loaded page, because nothing
  // was ever going to flip a flag that had stopped tracking a real mutation.
  const answeredNow =
    Boolean(thinking) && question !== null && turns.some((a) => a.questionId === question.questionId);

  // Scrolling is owned by the PANEL, which is where the scroll container
  // actually lives (see lib/useStickToBottom). This component only says WHEN
  // the transcript changed; a component that does not own the scrollport
  // guessing at which ancestor to scroll is how the last three attempts at
  // this went wrong.
  useEffect(() => {
    onContentChange?.();
  }, [turns.length, question?.questionId, lastMessage, lastReply, thinking, progress?.stage, onContentChange]);

  // The assistant is mid-turn, from either direction: a chat message is in
  // flight, or a typed answer has landed and the server has not yet said what
  // comes next. Both must suppress the question below — showing the next
  // question while still claiming to be reading the last answer is the single
  // most obviously wrong thing a chat can do.
  const busyTurn = Boolean(thinking) || answeredNow;

  // Shown until dealt with. `onAcknowledgeThin` being absent means the host
  // has not opted in, and an un-dismissable gate is worse than no gate — so
  // without it the checkpoint never renders and nothing is hidden.
  // Two different questions, deliberately separated.
  //
  // `thinCheckpointPresent` — is there anything to say at all. True for as
  // long as low-scoring answers exist, ACKNOWLEDGED OR NOT. Dismissing used to
  // unmount the whole thing, so agreeing to it erased both the list of which
  // seven answers were flagged and any trace that the check had happened.
  //
  // `showThinCheckpoint` — does it still hold the transcript back. Only while
  // it is unacknowledged. After that the card stays, collapsed to one line,
  // and the conversation continues underneath it.
  const thinCheckpointPresent = lowRelevancePrefills.length > 0 && Boolean(onAcknowledgeThin);
  const showThinCheckpoint = thinCheckpointPresent && !thinAcknowledged;
  const thinListVisible = showThinCheckpoint || thinReopened;

  // A normal answer transition is deliberately: user reply → Thinking… →
  // next question. The provider's acknowledgment is useful only when it did
  // not capture an answer (for example, the submitter asked a question).
  const replyToShow = lastReply || null;

  // A chip/inline-choice click never produces a composed `reply` — it isn't
  // a chat message, so there's nothing for the AI to reply TO. Without this,
  // the turn right after clicking an option opened on total silence: no
  // reaction to what was just answered, just the next question, cold. This
  // is exactly the fallback historicalTurns already gets; the live turn
  // needs its own copy because `lastReply` and `turns` update on different
  // schedules (the optimistic write lands before the server's reply does).
  const mostRecentAnswer = turns.length > 0 ? turns[turns.length - 1] : null;
  // `!lastMessage` for the same reason as IntakeChat's copy of this fallback:
  // it reacts to the most recent answer ON RECORD, which is the wrong thing
  // to say under a typed message that captured nothing — it acknowledges an
  // older, unrelated answer as though it were the new message. A typed turn
  // always gets its own reply; silence until then beats a wrong echo.
  const fallbackReaction =
    !replyToShow && !lastMessage && mostRecentAnswer
      ? aiReaction || reactionTo(mostRecentAnswer)
      : null;

  function teamsFor(questionId: string): string {
    const tq = byId.get(questionId);
    const names = (tq?.appliesToTeams ?? []).map((id) => teamById.get(id)?.teamName ?? id);
    return names.join(" · ");
  }

  return (
    <div className="tchat">
      {includeIntakeHistory && intakeTurns.map((answer, index) => (
        <div className="tchat-pair intake-history-turn" key={`intake-${answer.questionId}`}>
          <div className="m ai">
            <div className="av">{assistantAvatar}</div>
            <div className="bb">
              <span className="tchat-team">Intake Questions · {index + 1}</span>
              {/* Round one's turns replayed in the unified workspace. No team
                  owns an intake question, but the wording it was recorded
                  against is exactly as load-bearing here as it is below. */}
              <AskedQuestion
                spoken={asAsked(answer.text, null)}
                literal={answer.text}
                rationale={BANK_BY_ID[answer.questionId]?.rationale ?? null}
              />
            </div>
          </div>
          <div className="m me"><div className="bb">{spokenAnswerValue(answer)}</div></div>
        </div>
      ))}

      <div className="m ai tchat-system-reply">
        <div className="av">{assistantAvatar}</div>
        <div className="bb">
          <b>{routingSummary(state, { includeQuestions: true })}</b>
          {/* The lane this request is in, said where the routing is explained —
              the submitter should never have to open Form view to learn it. */}
          {requestTypeOf(state.answers) && (
            <span className="routing-roles"><small>Request type</small> {requestTypeOf(state.answers)}</span>
          )}
          {engagementRoster(state.routing.triggered).map((group) => (
            <span className="routing-roles" key={group.label}>
              <small>{group.label}</small>
              {group.teams.map((name) => (
                <span className={`team-chip ${group.engagement}`} key={name}>{name}</span>
              ))}
            </span>
          ))}
          {/* The count above is a dead end on its own — "which two?" is the
              next thing anyone asks. */}
          <OutstandingQuestions
            state={state}
            teamNames={new Map(state.routing.triggered.map((team) => [team.teamId, team.teamName]))}
            onPick={onPickQuestion}
          />
          <span>Answer once and it counts for every team that asked.</span>
          {autofilled > 0 && <span>{autofilled} {plural(autofilled, "answer was", "answers were")} filled and saved automatically. Open Form view to see each source, why it matched, or change anything.</span>}
        </div>
      </div>

      {/* THE CHECKPOINT.
          A run of answers a machine pulled out of a deck, several of which it
          is not confident about, is the one moment in this flow where reading
          past something has a real cost — it goes to a governance team either
          way. So the transcript stops here until the submitter has actually
          seen them, rather than printing a warning and carrying on talking
          over it.
          Any of the three actions clears it: opening one, opening the form, or
          saying they are fine. It can never trap — there is no path that
          leaves the conversation hidden with nothing to press. */}
      {thinCheckpointPresent && (
        <div className={`tchat-thin-gate${thinAcknowledged ? " resolved" : ""}`} role="group" aria-label="Answers worth a second look">
          <header>
            <span className="tchat-thin-icon" aria-hidden="true"><IconAlert size={15} /></span>
            <div>
              <b>
                {thinAcknowledged
                  ? `${lowRelevancePrefills.length} ${plural(lowRelevancePrefills.length, "answer")} flagged \u2014 reviewed`
                  : lowRelevancePrefills.length === 1
                    ? "One answer is worth a second look"
                    : `${lowRelevancePrefills.length} answers are worth a second look`}
              </b>
              <small>
                {thinAcknowledged
                  ? "You have been through these. They will be submitted as they are."
                  : `Filled from your documents, but ${lowRelevancePrefills.length === 1 ? "it does" : "they do"} not closely match what was asked. Open ${lowRelevancePrefills.length === 1 ? "it" : "any"} to check or edit before this goes to review.`}
              </small>
            </div>
            {/* The way back in. A resolved check that cannot be reopened is
                just a check that deleted its own evidence. */}
            {thinAcknowledged && (
              <button type="button" className="tchat-thin-toggle" onClick={() => setThinReopened((open) => !open)}>
                {thinReopened ? "Hide" : "Show"}
              </button>
            )}
          </header>

          {thinListVisible && <ul>
            {lowRelevancePrefills.map((answer) => (
              <li key={answer.questionId}>
                <button
                  type="button"
                  title={answer.text}
                  className={visitedThin.has(answer.questionId) ? "visited" : undefined}
                  disabled={!onPickQuestion}
                  // Opens the answer and LEAVES THE LIST UP. Dismissing here
                  // meant opening one of seven destroyed the other six — a
                  // checklist that deletes itself the first time you use it.
                  // Only the explicit "done" below clears the checkpoint.
                  onClick={() => {
                    setVisitedThin((seen) => new Set(seen).add(answer.questionId));
                    onPickQuestion?.(answer.questionId);
                  }}
                >
                  <span className="tchat-thin-q">{ask(answer.text, byId.get(answer.questionId)?.kind)}</span>
                  {/* The score, said as a number rather than only as a colour.
                      It is the reason the row is on this list at all. */}
                  <span className="tchat-thin-score">
                    {formatRelevancePct(answer.relevanceScore as number)}
                  </span>
                  {visitedThin.has(answer.questionId)
                    ? <IconCheck size={12} />
                    : <IconArrowRight size={12} />}
                </button>
              </li>
            ))}
          </ul>}

          {showThinCheckpoint && <footer>
            <small>
              {visitedThin.size > 0
                ? `${visitedThin.size} of ${lowRelevancePrefills.length} opened`
                : `${lowRelevancePrefills.length} to check`}
            </small>
            <button type="button" className="tchat-thin-secondary" onClick={onAcknowledgeThin}>
              {visitedThin.size > 0 ? "Done \u2014 continue" : "They\u2019re fine"}
            </button>
            <button
              type="button"
              className="tchat-thin-primary"
              disabled={!onPickQuestion}
              onClick={() => {
                const first = lowRelevancePrefills.find(
                  (a) => !visitedThin.has(a.questionId),
                ) ?? lowRelevancePrefills[0];
                setVisitedThin((seen) => new Set(seen).add(first.questionId));
                onPickQuestion?.(first.questionId);
              }}
            >
              Review in Form view
            </button>
          </footer>}
        </div>
      )}

      {/* Held back by the checkpoint above. Not unmounted — `historicalTurns`
          and the live question are unchanged underneath and reappear intact
          the moment it is cleared. */}
      {!showThinCheckpoint && historicalTurns.map((a, index) => {
        const tq = byId.get(a.questionId);
        const teamIds = tq?.appliesToTeams ?? [];
        const first = teamById.get(teamIds[0] ?? "");
        // Announce the team only when it's genuinely new — repeating "Compliance
        // - Technology · 15d review time" above every single one of that team's
        // three questions in a row is the spreadsheet-header instinct, and it's
        // exactly what made this read as a form instead of a conversation. A
        // person names who's asking once, then just keeps asking.
        const previous = index > 0 ? historicalTurns[index - 1] : null;
        const teamChanged = !previous || teamsFor(previous.questionId) !== teamsFor(a.questionId);
        // The reaction to what was JUST answered leads the next turn, in the
        // same breath as the question that follows it — "Yes — got it. Next:
        // ..." rather than the two turns sitting in cold silence next to
        // each other. There's nothing to react to before the very first turn.
        const reaction = previous ? reactionTo(previous) : null;
        return (
          <div className="tchat-pair" key={a.questionId}>
            <div className="m ai">
              <div className="av">{assistantAvatar}</div>
              <div className="bb">
                {reaction && <span className="tchat-ack">{reaction}</span>}
                {teamChanged && (
                  <span className="tchat-team">
                    {teamsFor(a.questionId)}
                    {first && slaLabel(first) && <s>{slaLabel(first)} review time</s>}
                  </span>
                )}
                {/* `a` is the Answer of record, so `a.text` IS the wording
                    this answer is filed under — the ⓘ shows the submitter
                    precisely that, not a re-lookup that could disagree. */}
                <AskedQuestion
                  spoken={spokenAsk(tq?.conversationalText, a.text, tq?.kind)}
                  literal={a.text}
                  teams={teamsFor(a.questionId)}
                />
              </div>
            </div>
            <div className="m me tchat-answer" id={`ans-${a.questionId}`}>
              <div className="av">DS</div>
              <div className="bb">
                <LedgerRow
                  answer={a}
                  busy={busyQuestionId === a.questionId}
                  onSubmit={onAnswer}
                  flipId={null}
                  showQuestion={false}
                  documentNames={documentNames}
                  inlineChatEdit
                  answerType={tq?.type}
                  answerOptions={tq?.options}
                />
              </div>
            </div>
          </div>
        );
      })}

      {archivedTurns.map((turn, index) => (
        <div className="tchat-pair archived-chat-turn" key={`explanation-${index}-${turn.question?.questionId ?? "general"}`}>
          {turn.question && (
            <div className="m ai">
              <div className="av">{assistantAvatar}</div>
              <div className="bb">
                <span className="tchat-team">{teamsFor(turn.question.questionId)}</span>
                <AskedQuestion
                  spoken={spokenAsk(
                    turn.question.conversationalText ?? byId.get(turn.question.questionId)?.conversationalText,
                    turn.question.text,
                    byId.get(turn.question.questionId)?.kind,
                  )}
                  literal={turn.question.text}
                  teams={teamsFor(turn.question.questionId)}
                />
              </div>
            </div>
          )}
          <div className="m me tchat-said"><div className="av">DS</div><div className="bb">{turn.message}</div></div>
          {turn.reply && <div className="m ai"><div className="av">{assistantAvatar}</div><div className="bb">{turn.reply}</div></div>}
        </div>
      ))}

      {/* A free-text turn owns the question it answered. The backend can
          advance `currentQuestion` before its response reaches the browser,
          so rendering only the live question made the parent bubble vanish
          as soon as a canned response was clicked. Keep the immutable
          snapshot immediately above the user's reply. */}
      {lastMessage && (
        // Keyed by the question this turn belongs to. Without it React
        // reconciles the SAME QuestionSource instance across two consecutive
        // messages about different questions, so a popover pinned open on the
        // first one stays open showing the first question's wording while the
        // bubble around it has moved on — the ⓘ then actively misinforms.
        // Workspace batches the null-then-set of lastTurn inside one handler,
        // so this block never unmounts on its own.
        <div className="tchat-pair pending-turn" key={`pending-${lastQuestion?.questionId ?? "none"}`}>
          {lastQuestion && (
            <div className="m ai">
              <div className="av">{assistantAvatar}</div>
              <div className="bb">
                <span className="tchat-team">
                  {teamsFor(lastQuestion.questionId)}
                  {(() => {
                    const t = teamById.get(byId.get(lastQuestion.questionId)?.appliesToTeams[0] ?? "");
                    return t && slaLabel(t) ? <s>{slaLabel(t)} review time</s> : null;
                  })()}
                </span>
                <AskedQuestion
                  spoken={spokenAsk(
                    lastQuestion.conversationalText ?? byId.get(lastQuestion.questionId)?.conversationalText,
                    lastQuestion.text,
                    byId.get(lastQuestion.questionId)?.kind,
                  )}
                  literal={lastQuestion.text}
                  teams={teamsFor(lastQuestion.questionId)}
                />
                {isInlineChoice(lastQuestion) && <InlineChoices question={lastQuestion} busy={busy} onAnswer={onAnswer} />}
              </div>
            </div>
          )}
          <div className="m me tchat-said">
            <div className="av">DS</div>
            <div className="bb">{lastMessage}</div>
          </div>
        </div>
      )}

      {/* Capture receipts.
          A count alone ("2 answers") asks the submitter to take our word for
          it, and silent capture is indistinguishable from being ignored —
          which is most of why the assistant read as not listening. Naming
          each question, and letting them click through to the row, is the
          proof. Rendered for a single capture too: one answer recorded
          invisibly is exactly as unverifiable as five. */}
      {lastCaptured && lastCaptured.length > 1 && (
        <div className="m ai multi-turn">
          <div className="av">{assistantAvatar}</div>
          <div className="bb multi">
            <div className="multi-h"><IconSparkle size={11} />{lastCaptured.length === 1 ? "Recorded" : `One message, ${lastCaptured.length} answers`}</div>
            <div className="multi-chips">
              {lastCaptured.map((a) => (
                <button key={a.questionId} type="button" className="rcpt" title={a.text} onClick={() => document.getElementById(`ans-${a.questionId}`)?.scrollIntoView({ behavior: "smooth", block: "center" })}>
                  <IconCheck size={9} />{ask(a.text, byId.get(a.questionId)?.kind)}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Then: being read. A pulse rather than a spinner, because a spinner
          reads as "loading a page" and this is someone considering what you
          said. It replaces itself with the reply, so the transcript never
          jumps — the bubble is already there and its contents change. */}
      {/* ONE assistant turn, in exactly one state.
          Previously this was two independent blocks — "is a reply pending?"
          and "is there a question?" — evaluated separately, which produced two
          things a real chat never does. The thinking indicator did not suppress
          the question, so "Reading that…" sat directly above the answer it was
          supposedly still reading. And an acknowledgment rendered as its own
          avatar+bubble above the question it introduces, so a single assistant
          turn arrived as two speakers in a row.
          A person says "got it — next question is X" once, in one breath. */}
      {!showThinCheckpoint && (busyTurn ? (
        <div className="m ai">
          <div className="av">{assistantAvatar}</div>
          <div className="bb tchat-thinking">
            <span className="dots">
              <i />
              <i />
              <i />
            </span>
            {/* The live beat, when the server has one. `label` is rendered
                verbatim: there is no stage → text map on this side, because a
                second copy of the wording would drift from the work it claims
                to describe the first time either changed.

                `progress` is null whenever nothing can be said honestly — the
                turn is not a chat turn, the poll dropped, the backend predates
                the endpoint — and then this is the line it has always been.
                Keyed by the stage so the fade replays on a REAL transition
                and not on the many re-renders that change nothing. */}
            <span
              className="tchat-stage"
              key={progress ? `${progress.stage}-${progress.startedAt}` : "static"}
            >
              {progress?.label ?? "Checking what you shared…"}
            </span>
          </div>
        </div>
      ) : replyToShow || fallbackReaction || (question && !answeredNow) ? (
        <div className="m ai tchat-now" key={question?.questionId ?? "reply"}>
          <div className="av">{assistantAvatar}</div>
          <div className="bb">
            {/* Real composed reply when there is one (free-text turns);
                otherwise a short, honest reaction to whatever was just
                clicked — same slot either way, so the submitter can never
                tell which path produced it. */}
            {(replyToShow || fallbackReaction) && (
              <span className="tchat-ack">{replyToShow || fallbackReaction}</span>
            )}

            {question && !answeredNow && question.questionId !== lastQuestion?.questionId && (
              <>
                {(!mostRecentAnswer || teamsFor(mostRecentAnswer.questionId) !== teamsFor(question.questionId)) && (
                  <span className="tchat-team">
                    {teamsFor(question.questionId)}
                    {(() => {
                      const t = teamById.get(byId.get(question.questionId)?.appliesToTeams[0] ?? "");
                      return t && slaLabel(t) ? <s>{slaLabel(t)} review time</s> : null;
                    })()}
                  </span>
                )}
                {blockGroup
                  ? // The form below asks for the whole group in one save, so
                    // naming a single one of its fields here asks the same
                    // thing twice, in two different shapes — the submitter
                    // sees "What's the secondary business owner's email?" and
                    // then a three-field card, and cannot tell whether those
                    // are one request or two.
                    `A few details about the ${blockGroup} — ${blockSize ?? 0} ${
                      (blockSize ?? 0) === 1 ? "field" : "fields"
                    }, saved together.`
                  : // The live ask. This is the one the submitter is about to
                    // answer, so it is the one where reaching the literal
                    // wording matters most — they can check what they are
                    // actually signing up to before they type.
                    <AskedQuestion
                      spoken={spokenAsk(
                        question.conversationalText ?? byId.get(question.questionId)?.conversationalText,
                        question.text,
                        byId.get(question.questionId)?.kind,
                      )}
                      literal={question.text}
                      teams={teamsFor(question.questionId)}
                    />}
                {isInlineChoice(question) && <InlineChoices question={question} busy={busy} onAnswer={onAnswer} />}
                {/* Guidance remains part of the question contract, but is not
                    rendered inline. It can return later as a separate,
                    optional explanation module without changing the ask. */}
                {/* `editorialNote` is deliberately NOT rendered — it is the
                    workbook author talking to themselves ("NEW", "ADD THIS
                    QUESTION", "on old form"). The ingest lifts it OFF the
                    question text precisely so this layer can drop it. */}
              </>
            )}

            {/* The drafted answer, when the assistant climbed far enough up the
                clarify ladder to offer one. Same bubble as the reply, because
                it is one assistant turn — "here's what I think, check it" —
                and a second avatar would read as two speakers.

                Deliberately OUTSIDE the guard above, and this is not a style
                choice. That guard hides the question block whenever the live
                question is the one the submitter just messaged about, so the
                question is not asked twice in a row. But a draft ONLY ever
                exists in exactly that state — it is produced by a chat turn,
                about the question that chat turn was about. Nested inside, the
                card was unreachable in every situation it can occur in: the
                backend built it, sent it, and the UI silently dropped it. */}
            {lastDraft && onSendDraft && question && lastDraft.questionId === question.questionId && (
              <DraftAnswerCard draft={lastDraft} busy={busy} onSend={onSendDraft} />
            )}
          </div>
        </div>
      ) : null)}

      {!showThinCheckpoint && state.phase === "SEAL" && !busyTurn && (
        <div className="team-completion-review">
          <div className="m ai finalize-score-turn">
            <div className="av">{assistantAvatar}</div>
            <div className="bb">
              <span className="tchat-team">Questionnaires complete</span>
              <b>You have answered all questions.</b>
              <span>I have created a list of all the questions you answered. Please review them and, when you are ready, click View status to submit your request.</span>
              <span>Remember to monitor the status section in case any clarifications are required.</span>
            </div>
          </div>
          <section className="team-answer-review" aria-label="Answers grouped by review team">
            <header><span>Reviewing Teams</span><b>{answered.length} {plural(answered.length, "Question", "Questions")} Answered</b></header>
            {/* Approver groups and informed groups render as one continuous
                card, not two stacked ones — they were two separate <section>s
                each picking up the card border/shadow, which read as two
                unrelated chat bubbles even though they're one screen's worth
                of "here is who is looking at this and why". The divider below
                is the only seam between them now. */}
            {answerReviewGroups.map(({ team, questions }) => (
              <details className="team-answer-review-group" key={team.teamId}>
                <summary>
                  <span><b>{team.teamName}</b><small>{questions.length} {plural(questions.length, "Question", "Questions")} Answered</small></span>
                  <IconArrowRight size={12} />
                </summary>
                <div className="team-answer-review-list">
                  {questions.map((item) => (
                    <article key={`${team.teamId}-${item.questionId}`}>
                      <small>{item.questionId}</small>
                      <b>{ask(item.text, item.kind)}</b>
                      <p>{formatAnswerValue(item.existingAnswer!.value)}</p>
                      {/* The last look before submitting is exactly where the
                          score matters: this is the list a submitter scans to
                          decide whether anything needs another pass. */}
                      {item.existingAnswer!.relevanceScore !== null
                        && item.existingAnswer!.relevanceScore !== undefined && (
                        <span
                          className="team-answer-review-score"
                          style={{ color: relevanceColorVar(item.existingAnswer!.relevanceScore) }}
                          title={relevanceExplain(item.existingAnswer!.relevanceScore)}
                        >
                          Relevance score {formatRelevancePct(item.existingAnswer!.relevanceScore)}
                        </span>
                      )}
                    </article>
                  ))}
                </div>
              </details>
            ))}

            {informedReviewGroups.length > 0 && (
              <div className="team-answer-review-informed" aria-label="Teams kept informed">
                <header><span>Informed Teams</span><b>No decision needed</b></header>
                {informedReviewGroups.map(({ team, questions }) => (
                <details className="team-answer-review-group informed" key={team.teamId}>
                  {/* No arrow here, unlike the approver rows above: that icon
                      promises an expandable list of real answers, and for an
                      informed team there almost never is one — just the one
                      explanatory sentence below. The row still opens on
                      click; it just does not advertise something to reveal. */}
                  <summary>
                    <span>
                      <b>{team.teamName}</b>
                      <small>{questions.length ? `${questions.length} ${plural(questions.length, "Question", "Questions")} Answered` : "No questions asked"}</small>
                    </span>
                  </summary>
                  <div className="team-answer-review-list">
                    {questions.length ? questions.map((item) => (
                      <article key={`${team.teamId}-${item.questionId}`}>
                        <small>{item.questionId}</small>
                        <b>{ask(item.text, item.kind)}</b>
                        <p>{formatAnswerValue(item.existingAnswer!.value)}</p>
                      </article>
                    )) : (
                      // The common case for an informed team: nothing was asked
                      // of them because nothing needs deciding. Said plainly
                      // rather than leaving the expanded panel blank, which
                      // reads as a loading state that never finishes.
                      <p className="team-answer-review-informed-note">
                        {team.teamName} is kept informed of this request. No decision is required
                        from them, so no questions were asked.
                      </p>
                    )}
                  </div>
                </details>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      <div ref={endRef} />
    </div>
  );
}
