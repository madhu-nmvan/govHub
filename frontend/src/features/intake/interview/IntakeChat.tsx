import { useEffect } from "react";
import type { ReactNode } from "react";
import type { AgentState, Answer, ChatTurn, Question, TurnProgress, WorkspaceIdentity } from "@/shared/api/types";
import { isPrefill } from "@/shared/api/types";
import { plural, relevanceTier, spokenAnswerValue } from "@/shared/lib/format";
import { asAsked, progressLine, reactionTo } from "@/shared/lib/conversational";
import { BANK_BY_ID, INTAKE_BANK } from "@/shared/lib/questionBank.generated";
import { RelevanceMark } from "@/features/intake/interview/RelevanceMark";
import { InlineChoices } from "@/features/intake/interview/InlineChoices";
import { isInlineChoice } from "@/features/intake/interview/choiceQuestions";
import { QuestionSource } from "@/features/intake/interview/QuestionSource";
import { OutstandingQuestions } from "@/features/intake/interview/OutstandingQuestions";
import { IconAlert } from "@/shared/ui/icons";
import { GOVERNANCE_ASSISTANT_LABEL, engagementRoster, routingSummary } from "@/shared/lib/uiLanguage";

interface IntakeChatProps {
  identity: WorkspaceIdentity;
  state: AgentState;
  question: Question | null;
  lastQuestion?: Question | null;
  lastMessage?: string | null;
  lastReply?: string | null;
  /** The server-written reaction to the answer just recorded. Preferred over
   *  the deterministic `reactionTo` line when present — same sentence, but
   *  written against THIS answer and the question it introduces rather than
   *  picked from a fixed list. Empty while in flight or unavailable. */
  aiReaction?: string;
  lastCaptured?: Answer[];
  archivedTurns?: ChatTurn[];
  thinking?: boolean;
  /** What the in-flight turn is doing right now, authored server-side, or
   *  null when there is nothing honest to report. Same contract as TeamChat. */
  progress?: TurnProgress | null;
  documentRequired?: boolean;
  extracting?: boolean;
  uploadFeedback?: {
    kind: "success" | "error";
    title: string;
    message: string;
  } | null;
  /** A warning about the documents just uploaded, rendered as the assistant's
   *  reply to that upload. Belongs HERE rather than in the panel's banner
   *  slot: the banner sits above the greeting, so a warning about a file the
   *  submitter uploaded thirty seconds ago appeared at the top of the
   *  transcript, detached from the upload and from the "no information was
   *  extracted" message answering the same event. */
  documentNotice?: ReactNode;
  /** Keep the intake transcript mounted after routing, but stop it from
   * rendering a second live question. TeamChat appends the next phase below. */
  historyOnly?: boolean;
  busy?: boolean;
  onAnswer: (questionId: string, value: unknown) => void | Promise<void>;
  onContentChange?: () => void;
}

function AssistantMessage({
  children,
  identity,
  className,
}: {
  children: ReactNode;
  identity: WorkspaceIdentity;
  className?: string;
}) {
  return (
    <article className={className ? `message assistant ${className}` : "message assistant"}>
      <div className="guide-avatar" aria-hidden="true">{identity.assistantAvatar}</div>
      <div className="message-body">
        <div className="message-meta"><strong>{GOVERNANCE_ASSISTANT_LABEL}</strong><time>Now</time></div>
        <div className="assistant-bubble">{children}</div>
      </div>
    </article>
  );
}

function UserMessage({ children, answer }: { children: ReactNode; answer?: Answer }) {
  return (
    <article className="message user">
      <div className="user-message-wrap">
        <div className="message-meta user-meta"><time>Now</time></div>
        <div className="user-bubble">
          <p>{children}</p>
          {/* Only where there is a real answer of record to measure. A typed
              message that has not been captured yet has nothing to score. */}
          {answer && <RelevanceMark answer={answer} />}
        </div>
      </div>
    </article>
  );
}

/**
 * What round one SAYS, and what it keeps reachable.
 *
 * Same contract as TeamChat: `conversationalText` is the reviewed human
 * phrasing, `asAsked` is the deterministic local rewriter that covers every
 * question the phrasing pass has not reached, and neither is the question of
 * record. Round one's questions decide which governance teams ever hear about
 * this request, so answering a drifted paraphrase of one is not a cosmetic
 * mistake — it routes the whole submission wrong. The literal wording stays
 * one click away for exactly that reason.
 *
 * The ⓘ here shows the workbook text plus `rationale` rather than a team list:
 * routing is what these questions are FOR, so no team owns them yet, and the
 * honest second line is why the agent is asking at all.
 */
function IntakeQuestion({
  conversationalText,
  text,
  rationale,
}: {
  conversationalText?: string | null;
  text: string;
  rationale?: string | null;
}) {
  const rewritten = conversationalText?.trim();
  return (
    <p className="ichat-q">
      <strong className="ichat-q-text">{rewritten ? rewritten : asAsked(text, null)}</strong>
      <QuestionSource text={text} rationale={rationale ?? null} />
    </p>
  );
}

/** The demo conversation markup, rendered from the live backend state. */
export function IntakeChat({
  identity,
  state,
  question,
  lastQuestion,
  lastMessage,
  lastReply,
  aiReaction,
  lastCaptured,
  archivedTurns = [],
  thinking,
  progress,
  documentRequired,
  extracting,
  uploadFeedback,
  documentNotice,
  historyOnly,
  busy,
  onAnswer,
  onContentChange,
}: IntakeChatProps) {
  const intake = state.answers.filter((answer) => answer.questionId in BANK_BY_ID);
  // Only exchanges the submitter actually participated in belong in chat.
  // Auto-confirmed document matches stay visible in Form view and in the
  // extraction summary; rendering forty of them as "you replied" invents a
  // conversation that never happened.
  const turns = intake.filter((answer) => !isPrefill(answer) && answer.source !== "confirmed");
  const processingComplete = !documentRequired && !extracting;

  // THE DROP. This filtered out every answer in `lastCaptured`, on the
  // assumption the pending turn below would redraw them. The pending turn
  // draws exactly ONE exchange — `lastQuestion` and the message that was
  // typed — so a message answering several questions at once lost all but
  // one of them. They vanished from the transcript with nothing to say they
  // had ever been asked, and the ordinals jumped over the hole.
  //
  // A rich opener ("vendor renewal, cloud hosted, no AI") is precisely that
  // case, and the extractor is built to encourage it.
  //
  // So exclude exactly what the pending turn will actually render, and
  // nothing else. Every other answer keeps its place in the transcript.
  // ONE rule decides who draws the last exchange, and it removes the overlap
  // these two lists used to fight over:
  //
  //   captured something -> the ANSWERS draw it. Each one is a turn of record,
  //                         in its own place, with its own stable ordinal.
  //   captured nothing   -> the PENDING block draws it, because there is no
  //                         answer to draw and the question is still open.
  //
  // Before, both drew it: the pending block rendered `lastQuestion` while the
  // historical list dropped everything in `lastCaptured` to avoid the
  // duplicate. A message answering three questions therefore lost two of them
  // outright, and the one the pending block kept was rendered at the END of
  // the transcript carrying the NEXT ordinal — so the numbering jumped a hole
  // and then pointed at the wrong question.
  const capturedSomething = (lastCaptured?.length ?? 0) > 0;
  const pendingWillRender =
    !historyOnly && processingComplete && Boolean(lastMessage) && Boolean(lastQuestion) && !capturedSomething;
  // Nothing is filtered out any more. Every answer of record is a turn.
  const historicalTurns = turns;

  // ONE numbering scheme for the whole transcript, derived at render time.
  //
  // There were two. Answered turns counted their index within
  // `historicalTurns` — which EXCLUDES whatever the last turn captured, so
  // removing an answer renumbered every turn after it — while the pending and
  // archived turns carried a number snapshotted from `state.answers` when the
  // message was sent. Different denominators, so the transcript could read
  // "· 11" and then "· 10" for a LATER question.
  //
  // An answer's ordinal is its position in `turns`, the full list, and it
  // never changes once recorded. Anything still in flight is the next one up.
  const ordinalOf = new Map(turns.map((answer, index) => [answer.questionId, index + 1]));
  const currentOrdinal = turns.length + 1;
  const awaitingReview = intake.filter(isPrefill).length;
  // The live question already has an answer of record.
  //
  // TWO SEPARATE FACTS, and collapsing them into one flag is what broke this.
  //
  // `alreadyAnswered` is about IDENTITY: the question on screen is one the
  // submitter has already answered. The optimistic write puts the answer into
  // state.answers while `currentQuestion` still names it, and a partial-
  // coverage answer keeps that true across turns by design. Whenever it holds,
  // the question must not be drawn again — it is already above, with the reply
  // underneath it.
  //
  // `turnInFlight` is about TIME: a round trip is actually running. Only that
  // may put the busy bubble on screen.
  //
  // These were one flag, gated on `thinking`. That gate was added to stop the
  // bubble sitting on "Processing your request…" forever when a request never
  // landed — a real fix for the second fact, and a regression in the first:
  // the instant thinking went false the question rendered a SECOND time,
  // directly beneath the answer that had just settled it. Answer "Production
  // for Go-Live Deployment" and it is asked again, with chips.
  const alreadyAnswered =
    question !== null && turns.some((answer) => answer.questionId === question.questionId);
  const turnInFlight = Boolean(thinking);

  // reactionTo() already flags a low-relevance answer the submitter typed
  // live, in the same bubble as the next question. A document-extracted
  // answer never goes through that path — it arrives as a prefill, reviewed
  // via the Accept/Edit/Reject gate in Form view, not as a `turn` — so a
  // genuinely thin extracted answer got zero signal in the conversation
  // itself, only a badge on the ledger. This is that missing signal.
  const lowRelevancePrefills = intake.filter(
    (answer) =>
      isPrefill(answer) &&
      answer.relevanceScore !== null &&
      answer.relevanceScore !== undefined &&
      relevanceTier(answer.relevanceScore) === "low",
  );

  // Intake-scoped total, mirroring IntakeFormView's own "what's actually
  // askable for this request" computation (INTAKE_BANK minus state.skipped).
  // Deliberately NOT state.progress.asked/remaining — that pair counts across
  // intake AND team questions together (see the comment on the live kicker
  // below), so it can jump the instant document-derived team-question
  // prefills land, even while this screen is still mid-intake.
  const skippedIntakeCount = state.skipped.filter((item) => item.questionId in BANK_BY_ID).length;
  const totalIntakeQuestions = INTAKE_BANK.length - skippedIntakeCount;
  const remainingIntakeQuestions = Math.max(1, totalIntakeQuestions - intake.length);

  // The pending turn below renders the question a typed message was replying
  // to. When that message captured nothing the question is still current, so
  // the live block would render the very same question again a few lines
  // later. True exactly in that case.
  const repeatsPendingQuestion = Boolean(
    lastMessage && lastQuestion && question && lastQuestion.questionId === question.questionId,
  );

  useEffect(() => {
    onContentChange?.();
  }, [turns.length, question?.questionId, lastMessage, lastReply, thinking, progress?.stage, documentRequired, extracting, uploadFeedback?.title, state.documents.length, state.phase, onContentChange]);

  const documentNames = state.documents.map((document) => document.filename);

  // An archived turn is one whose message captured nothing, so it renders as
  // [their message] + [the reply]. The pending turn that follows opens with
  // its own question bubble — which put two assistant bubbles back to back,
  // the reply stranded in one and the question in the next. Every other turn
  // in this transcript pairs the acknowledgment WITH the question in a single
  // bubble; this carries that last reply forward so the boundary does too.
  const lastArchived = archivedTurns.length ? archivedTurns[archivedTurns.length - 1] : null;
  const carriedReply = lastArchived?.reply || "";
  // Which bubble adopts it. The pending turn takes it when it renders;
  // otherwise the live block does, because SOMETHING assistant-shaped always
  // renders after the archived turns. The first version only covered the
  // pending case, so whenever `lastQuestion` was absent the reply stranded in
  // its own bubble again and the transcript showed two G bubbles in a row.
  const carriedIntoPending = Boolean(carriedReply) && pendingWillRender;
  const carriedIntoLive = Boolean(carriedReply) && !carriedIntoPending;

  return (
    <>
      <AssistantMessage identity={identity}>
        <p>Hi — I’ll help you submit a request.</p>
        <p><strong>Start by uploading the documents that describe your request below — deck, Word write-up, PDF, or several at once.</strong> I’ll reuse what is already documented before asking you anything, so you only need to provide genuinely missing details.</p>
        <p><strong>And no, you won’t have to answer 5,000 questions.</strong> I remove duplicated questions and carry the deck’s answers into the request for you.</p>
        <p>If anything is unclear, just ask—I’ll guide you through each step.</p>
      </AssistantMessage>

      {documentNames.length > 0 && (
        <UserMessage>
          {`Submitted ${documentNames.join(", ")}`}
        </UserMessage>
      )}

      {extracting && (
        <AssistantMessage identity={identity}>
          <div className="document-extraction-progress" role="status" aria-live="polite">
            <span className="spinner-ring" aria-hidden="true" />
            <span className="document-extraction-progress-copy">
              <strong>Extracting information…</strong>
              <small>Reading the deck and matching answers to your request.</small>
            </span>
          </div>
        </AssistantMessage>
      )}

      {uploadFeedback && !extracting && (
        <AssistantMessage identity={identity}>
          <div className={`document-extraction-feedback ${uploadFeedback.kind}`} role={uploadFeedback.kind === "error" ? "alert" : "status"}>
            <strong>{uploadFeedback.title}</strong>
            <span>{uploadFeedback.message}</span>
          </div>
        </AssistantMessage>
      )}

      {documentNotice && !extracting && (
        <AssistantMessage identity={identity}>{documentNotice}</AssistantMessage>
      )}

      {processingComplete && state.phase === "CONFIRM_INTAKE" && (
        <AssistantMessage identity={identity}>
          <p><strong>{routingSummary(state, { includeQuestions: true })}</strong></p>
          {engagementRoster(state.routing.triggered).map((group) => (
            <p className="routing-roles" key={group.label}>
              <small>{group.label}</small>
              {group.teams.map((name) => (
                <span className={`team-chip ${group.engagement}`} key={name}>{name}</span>
              ))}
            </p>
          ))}
          {/* No onPick here: at CONFIRM_INTAKE the team form does not exist
              yet, so this is a preview of what is coming rather than a set of
              links. A button that silently does nothing is worse than text. */}
          <OutstandingQuestions
            state={state}
            teamNames={new Map(state.routing.triggered.map((team) => [team.teamId, team.teamName]))}
          />
          <p>Your document answers were saved automatically. Open Form view to see where each answer came from, why it matched, or change anything.</p>
        </AssistantMessage>
      )}

      {processingComplete && state.phase !== "CONFIRM_INTAKE" && awaitingReview > 0 && uploadFeedback?.kind !== "success" && (
        <AssistantMessage identity={identity}>
          <p><strong>{awaitingReview} {plural(awaitingReview, "answer is", "answers are")} filled in from your documents.</strong></p>
          <p>They are saved automatically. Open Form view to see where each answer came from, why it matched, or change anything.</p>
          {lowRelevancePrefills.length > 0 && (
            <p className="ichat-relevance-flag">
              <IconAlert size={12} aria-hidden="true" />
              {lowRelevancePrefills.length === 1
                ? "One of those looks thin, though — worth a second look in Form view before you submit."
                : `${lowRelevancePrefills.length} of those look thin, though — worth a second look in Form view before you submit.`}
            </p>
          )}
        </AssistantMessage>
      )}

      {historicalTurns.map((answer, index) => {
        const previous = index > 0 ? historicalTurns[index - 1] : null;
        const reaction = previous ? reactionTo(previous) : null;
        return (
          <div key={answer.questionId} className="demo-chat-turn">
            <AssistantMessage identity={identity}>
              {reaction && <p className="ichat-ack">{reaction}</p>}
              <span className="question-kicker">Intake Questions · {ordinalOf.get(answer.questionId) ?? index + 1}</span>
              {/* An Answer carries no `conversationalText` — the wire field
                  lives on the question, not on the record of what was said.
                  `answer.text` IS the wording this answer is filed under, so
                  it is both the fallback phrasing and what the ⓘ reveals. */}
              <IntakeQuestion
                // An Answer carries no phrasing field — only `text`, the
                // wording it is filed under. Without this lookup the question
                // was asked in its reviewed human phrasing and then rewrote
                // itself into raw workbook text the instant it was answered,
                // in the same bubble, while the submitter was still reading
                // it. The bank is the client-side source for that phrasing.
                conversationalText={BANK_BY_ID[answer.questionId]?.conversationalText ?? null}
                text={answer.text}
                rationale={BANK_BY_ID[answer.questionId]?.rationale ?? null}
              />
            </AssistantMessage>
            <UserMessage answer={answer}>{spokenAnswerValue(answer)}</UserMessage>
          </div>
        );
      })}

      {archivedTurns.map((turn, index) => (
        <div key={`explanation-${index}-${turn.question?.questionId ?? "general"}`} className="demo-chat-turn archived-chat-turn">
          {turn.question && (
            <AssistantMessage identity={identity}>
              <span className="question-kicker">Intake Questions · {currentOrdinal}</span>
              <IntakeQuestion
                conversationalText={turn.question.conversationalText}
                text={turn.question.text}
                rationale={turn.question.rationale}
              />
            </AssistantMessage>
          )}
          <UserMessage>{turn.message}</UserMessage>
          {turn.reply && !(carriedReply && index === archivedTurns.length - 1) && (
            <AssistantMessage identity={identity}><p>{turn.reply}</p></AssistantMessage>
          )}
        </div>
      ))}

      {pendingWillRender && (
        // Keyed for the same reason as TeamChat's pending turn: React would
        // otherwise reuse the QuestionSource instance across two messages
        // about different questions and leave a pinned popover showing the
        // previous question's wording.
        <div className="demo-chat-turn pending-turn" key={`pending-${lastQuestion?.questionId ?? "none"}`}>
          {lastQuestion && (
            <AssistantMessage identity={identity}>
              {carriedIntoPending && <p className="ichat-ack">{carriedReply}</p>}
              <span className="question-kicker">Intake Questions · {currentOrdinal}</span>
              <IntakeQuestion
                conversationalText={lastQuestion.conversationalText}
                text={lastQuestion.text}
                rationale={lastQuestion.rationale}
              />
            </AssistantMessage>
          )}
          <UserMessage>{lastMessage}</UserMessage>
        </div>
      )}

      {!historyOnly && processingComplete && lastCaptured && lastCaptured.length > 1 && (
        <AssistantMessage identity={identity}>
          <p><strong>I captured {lastCaptured.length} answers from that message.</strong></p>
          <p>You can review every one of them in Form view.</p>
        </AssistantMessage>
      )}

      {!historyOnly && processingComplete && state.phase !== "CONFIRM_INTAKE" && (turnInFlight ? (
        <AssistantMessage identity={identity}>
          {/* Shown only while a round trip is genuinely running, so it can
              never be the thing left on screen when one never lands.
              It used to be a bare, motionless "Processing your request…" on
              the answer path while the chat path got dots and the server's
              live stage. Nothing about that string moved, so the turn it
              appeared on read as a hung tab. Both are the same event to the
              person waiting, so both say so the same way. `label` is the
              server's wording verbatim; the fallback covers a dropped poll
              rather than inventing a stage. */}
          <p className="tchat-thinking">
            <span className="dots">
              <i />
              <i />
              <i />
            </span>
            <span
              className="tchat-stage"
              key={progress ? `${progress.stage}-${progress.startedAt}` : "static"}
            >
              {progress?.label ?? "Checking what you shared…"}
            </span>
          </p>
        </AssistantMessage>
      ) : question && !alreadyAnswered ? (
        <AssistantMessage identity={identity} className="ichat-arrive" key={`live-${question.questionId}`}>
          {carriedIntoLive && <p className="ichat-ack">{carriedReply}</p>}
          {lastReply && lastReply !== carriedReply ? (
            <p>{lastReply}</p>
          ) : !lastReply ? (
            // `!lastMessage` matters. This fallback exists for the turn after
            // an inline-choice CLICK, which produces no reply — without it the
            // next question opened on silence. But it reacts to
            // `turns[last]`, the most recent ANSWER ON RECORD, which is not
            // the message the submitter just typed if that message captured
            // nothing. Firing it then printed an acknowledgment of an older,
            // unrelated answer directly beneath the new message: type
            // "diamond hill" at "Add users to include in communications" and
            // the reply came back "Medium ($1M-$5M) — got it." A submitter
            // reasonably reads that as the system having understood them.
            // A typed message always has a reply of its own; until it lands,
            // silence is the honest thing to show.
            !lastMessage && turns.length > 0 && (
              // `aiReaction` first: it was written against this exact answer
              // and the question below it. `reactionTo` is the fallback that
              // covers the ~1s before it lands, a failed fetch, and the case
              // where no model is configured at all.
              <p className="ichat-ack">{aiReaction || reactionTo(turns[turns.length - 1])}</p>
            )
          ) : null}
          {/* `intake.length`/`remainingIntakeQuestions`, not
              `state.progress.asked`/`remaining` — that pair is a total across
              intake AND team questions on the wire. It jumps arbitrarily the
              moment routing resolves and document-derived team-question
              prefills get bulk-confirmed into that same array, so a
              submitter mid-intake could see this label leap from "7 down" to
              "124 down" with no 117 questions having been asked. Both values
              here are computed purely off INTAKE_BANK/state.skipped, so they
              can only ever count intake questions. */}
          <span className="question-kicker-live">{progressLine(intake.length, remainingIntakeQuestions)}</span>
          {/* The live ask — where checking the original matters most, because
              this is the wording the answer about to be typed gets filed
              under and routed on.
              Skipped when the pending turn directly above is already showing
              this exact question. That happens whenever a typed message did
              not capture an answer: the turn snapshots the question it was
              replying to, the question stays current because nothing was
              recorded, and the transcript printed it twice in a row with only
              the submitter's message between — which reads as the assistant
              ignoring them and repeating itself. The reply already says what
              was wrong, and the question is still on screen right above it. */}
          {!repeatsPendingQuestion && (
            <IntakeQuestion
              conversationalText={question.conversationalText}
              text={question.text}
              rationale={question.rationale}
            />
          )}
          {isInlineChoice(question) && <InlineChoices question={question} busy={busy} onAnswer={onAnswer} />}
        </AssistantMessage>
      ) : (
        <AssistantMessage identity={identity}>
          <p><strong>Your intake details are complete.</strong></p>
          <p>Everything is saved and ready for the next step.</p>
        </AssistantMessage>
      ))}
    </>
  );
}
