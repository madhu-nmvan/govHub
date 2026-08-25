import { memo, useCallback, useEffect, useRef, useState } from "react";
import type { AgentState, TeamQuestion, TriggeredTeam } from "@/shared/api/types";
import { isPrefill } from "@/shared/api/types";
import { ENGAGEMENT_META, cn, plural, slaLabel } from "@/shared/lib/format";
import { useFlip } from "@/shared/lib/flip";
import { TEAM_BY_ID } from "@/shared/lib/teamRegistry.generated";
import { IconCheck, IconChevron } from "@/shared/ui/icons";
import { truncated } from "@/shared/lib/questionText";
import { Tooltip } from "@/shared/ui/Tooltip";
import { LedgerRow } from "@/features/intake/interview/AnswerLedger";
import { ConfirmAbove } from "@/features/intake/interview/ConfirmAbove";

interface TeamQuestionMapProps {
  state: AgentState;
  currentQuestionId: string | null;
  busyQuestionId?: string | null;
  onAnswer: (questionId: string, value: unknown) => void;
  /** Bulk accept. Absent = the threshold controls are not offered at all,
   * which is what a read-only render wants. */
  onConfirm?: (questionIds: string[]) => void;
  confirming?: boolean;
}

interface Group {
  team: TriggeredTeam;
  questions: TeamQuestion[];
  answered: number;
}

/** Unscored sorts as fully confident — see AnswerLedger's note. */
const scoreOf = (q: TeamQuestion) => q.existingAnswer?.relevanceScore ?? 1;

/**
 * The order a submitter actually works in, within one team.
 *
 *   0  the question being asked on the right, so the two panes agree on
 *      where you are
 *   1  prefills, LEAST confident first — the ones most likely to be wrong are
 *      the ones worth a human's attention, and burying them under the safe
 *      ones is how a bad extraction reaches a reviewer unchallenged
 *   2  still unanswered
 *   3  settled — typed or already confirmed; nothing left to do about them
 *
 * Bank order, which this replaces, put a 100%-confident carry-over above a
 * 40% guess purely because the workbook happened to list it first.
 */
function workOrder(q: TeamQuestion, currentQuestionId: string | null): number {
  if (q.questionId === currentQuestionId) return 0;
  if (q.existingAnswer && isPrefill(q.existingAnswer)) return 1;
  if (!q.existingAnswer) return 2;
  return 3;
}

function byWorkOrder(currentQuestionId: string | null) {
  return (a: TeamQuestion, b: TeamQuestion) => {
    const ra = workOrder(a, currentQuestionId);
    const rb = workOrder(b, currentQuestionId);
    if (ra !== rb) return ra - rb;
    // Within the prefill band only: ascending relevance. Everywhere else the
    // bank's own order is the meaningful one and is left alone.
    if (ra === 1) return scoreOf(a) - scoreOf(b);
    return 0;
  };
}

/**
 * The three numbers for one team: how many questions it asks at all, how many
 * this request type triggers, and how many are answered.
 *
 * All three are needed together or none of them mean anything. EDOM has 56
 * questions in its questionnaire and exactly ONE that applies to Expansion of
 * Data Use — showing "0/1" alone reads as though 55 questions were dropped on
 * the floor, which is the single most reasonable thing to conclude and the
 * wrong one. Showing "1 of 56 apply here" says it plainly.
 *
 * The catalog figure is deliberately quiet: it is reassurance, not a number
 * anyone has to act on. Only `answered / relevant` is live work.
 */
function TeamCounts({
  team,
  answered,
  done,
}: {
  team: TriggeredTeam;
  answered: number;
  done: boolean;
}) {
  const catalog = team.questionCounts?.catalog ?? 0;
  const relevant = team.questionCounts?.relevant ?? 0;
  // Only worth saying when the two genuinely differ — on a team where every
  // question applies, "12 of 12 apply here" is noise.
  const narrowed = catalog > relevant && catalog > 0;

  return (
    <Tooltip
      className="tqm-counts"
      content={
        narrowed
          ? `${team.teamName} asks ${catalog} questions in total. ${relevant} of them apply to this request type — the other ${catalog - relevant} are for other request types. ${answered} answered so far.`
          : `All ${relevant} of ${team.teamName}'s questions apply to this request type. ${answered} answered so far.`
      }
    >
      <span className={cn("tqm-count", done && "done")}>
        {done ? <IconCheck size={9} /> : `${answered}/${relevant}`}
      </span>
      {narrowed && <span className="tqm-catalog">of {catalog}</span>}
    </Tooltip>
  );
}

const TRUNCATE_AT = 78;

/** Presentation only — see lib/questionText. Strips the boilerplate prefix
 * every artifact question repeats and cuts to fit the rail; the verbatim
 * text is one hover away. */
const railText = (text: string) => truncated(text, TRUNCATE_AT);

/**
 * Every activated team and exactly what it still wants from you, grouped by
 * the team that asks — the counterpart to QuestionMap for round two.
 *
 * Segregating by team rather than listing questions flat is the whole point
 * here: routing is locked by this phase, so "which team is waiting on me"
 * is the only remaining live question, and a flat list buries it. Teams
 * that ask for nothing still appear (quietly, at the bottom) — "activated but
 * needs nothing from you" is real, reassuring information that a list of
 * only-questions silently drops.
 *
 * A question shared by several teams renders under each of them; they share
 * one questionId, so answering it in one place fills it everywhere at once —
 * the "answer once, counts for all" guarantee made visible rather than
 * asserted. Answered questions use the same LedgerRow as intake, so editing
 * and the relevance score behave identically in both rounds.
 */
export const TeamQuestionMap = memo(function TeamQuestionMap({
  state,
  currentQuestionId,
  busyQuestionId,
  onAnswer,
  onConfirm,
  confirming,
}: TeamQuestionMapProps) {
  const ref = useRef<HTMLDivElement>(null);
  useFlip(ref);
  const documentNames = Object.fromEntries(
    (state.documents ?? []).map((d) => [d.documentId, d.filename]),
  );
  const [overrides, setOverrides] = useState<Map<string, boolean>>(new Map());

  // Which answers the relevance threshold is currently pointing at.
  const [preview, setPreview] = useState<Set<string>>(new Set());
  // "accept" = these are about to be taken; "rest" = these are what will be
  // left for you. Same mechanism, opposite meanings, so they cannot share a
  // colour — telling those two apart is what this whole control is for.
  const [previewKind, setPreviewKind] = useState<"accept" | "rest">("accept");
  const onPreview = useCallback((ids: string[], kind: "accept" | "rest" = "accept") => {
    setPreview(new Set(ids));
    setPreviewKind(kind);
  }, []);

  // Bring the first one into view when the selection changes.
  //
  // Highlighting rows the submitter cannot see is the same as not
  // highlighting them: the preview only means something if the answers it
  // names are on screen. Keyed on the SET, so re-picking the same threshold
  // does not yank the list while they are reading it.
  const previewKey = [...preview].sort().join(",");
  useEffect(() => {
    if (!previewKey) return;
    const first = previewKey.split(",")[0];
    // TWO frames, not one. Selecting a set also opens the teams holding it,
    // and that expansion is a second render which adds height BELOW the row
    // being scrolled to. Measured on one frame: the row landed at 645 in a
    // scrollport ending at 664 — computed against the collapsed layout, then
    // pushed out of view by the groups opening. The first frame commits the
    // expansion; the second measures what it produced.
    let inner = 0;
    const id = requestAnimationFrame(() => {
      inner = requestAnimationFrame(() => {
      const el = document.querySelector<HTMLElement>(
        `[data-preview-id="${CSS.escape(first)}"]`,
      );
      if (!el) return;
      // Walk to the scrollable ancestor and move it directly. `scrollIntoView`
      // was measured not to land here — same as in the transcript — because
      // the row is inside a column that re-renders as groups expand, and a
      // smooth scroll started mid-render is cancelled by the next one. The
      // group auto-expanding IS that next render, every time.
      let node: HTMLElement | null = el.parentElement;
      while (node && node.scrollHeight <= node.clientHeight) node = node.parentElement;
      if (!node) return;
      const top = el.getBoundingClientRect().top - node.getBoundingClientRect().top;
      node.scrollTo({ top: node.scrollTop + top - node.clientHeight / 3, behavior: "auto" });
      });
    });
    return () => {
      cancelAnimationFrame(id);
      cancelAnimationFrame(inner);
    };
  }, [previewKey]);

  const byTeam = new Map<string, TeamQuestion[]>();
  for (const q of state.teamQuestions) {
    for (const teamId of q.appliesToTeams) {
      const list = byTeam.get(teamId);
      if (list) list.push(q);
      else byTeam.set(teamId, [q]);
    }
  }

  const groups: Group[] = state.routing.triggered.map((team) => {
    const questions = [...(byTeam.get(team.teamId) ?? [])].sort(byWorkOrder(currentQuestionId));
    return { team, questions, answered: questions.filter((q) => q.existingAnswer !== null).length };
  });

  const asking = groups.filter((g) => g.questions.length > 0);
  const silent = groups.filter((g) => g.questions.length === 0);
  const totalAnswered = state.teamQuestions.filter((q) => q.existingAnswer !== null).length;

  return (
    <nav className="qmap" aria-label="Questions by governance team" ref={ref}>
      <div className="qmap-scroll">
        {/* Whole submission. A document fills questions across every team at
            once, so the decision "the confident ones are fine" is naturally
            made once, here — not repeated down the column. */}
        {onConfirm && (
          <ConfirmAbove
            onPreview={onPreview}
            answers={state.teamQuestions.map((q) => q.existingAnswer).filter((a) => a !== null)}
            busy={confirming}
            scopeLabel="across every team"
            onConfirm={onConfirm}
          />
        )}

        <div className="qmap-sec">
          <span className="qmap-lbl">
            Teams asking · {totalAnswered} of {state.teamQuestions.length} answered
          </span>
          <div className="tqm-groups">
            {asking.map(({ team, questions, answered }) => {
              const done = answered === questions.length;
              const ownsCurrent = questions.some((q) => q.questionId === currentQuestionId);
              // A team holding a previewed answer opens itself. The override
              // still wins, so deliberately closing one keeps it closed —
              // the preview may not overrule an explicit choice.
              const ownsPreview = questions.some(
                (q) => q.existingAnswer && preview.has(q.questionId),
              );
              const open = overrides.get(team.teamId) ?? (ownsCurrent || ownsPreview || !done);
              return (
                <section
                  className={cn("tqm-group", done && "done")}
                  key={team.teamId}
                  data-flip={team.teamId}
                >
                  <button
                    className="tqm-head"
                    aria-expanded={open}
                    onClick={() =>
                      setOverrides((prev) => new Map(prev).set(team.teamId, !open))
                    }
                  >
                    <IconChevron className={cn("tqm-ch", open && "on")} size={11} />
                    <span className="tqm-name">{team.teamName}</span>
                    {/* Engagement + SLA ride the header row rather than a line
                        of their own — they're one fact about the team, and a
                        third stacked row cost more height than the question. */}
                    <span className="tqm-sla">
                      {ENGAGEMENT_META[team.engagement].label}{slaLabel(team) ? ` · ${slaLabel(team)}` : ""}
                    </span>
                    <TeamCounts team={team} answered={answered} done={done} />
                  </button>

                  {open && onConfirm && (
                    <ConfirmAbove
                      answers={questions.map((q) => q.existingAnswer).filter((a) => a !== null)}
                      busy={confirming}
                      compact
                      scopeLabel={`for ${team.teamName}`}
                      onConfirm={onConfirm}
                    />
                  )}

                  {open && (
                    <div className="qmap-rows tqm-rows">
                      {questions.map((q) => {
                        const key = `${team.teamId}:${q.questionId}`;
                        if (q.existingAnswer) {
                          const previewed = preview.has(q.questionId);
                          return (
                            <div
                              key={key}
                              data-preview-id={previewed ? q.questionId : undefined}
                              className={cn("tqm-prev-wrap", previewed && "on", previewed && previewKind === "rest" && "rest")}
                            >
                              <LedgerRow
                                answer={q.existingAnswer}
                                busy={busyQuestionId === q.questionId}
                                onSubmit={onAnswer}
                                flipId={null}
                                documentNames={documentNames}
                              />
                            </div>
                          );
                        }
                        const current = q.questionId === currentQuestionId;
                        return (
                          <Tooltip
                            key={key}
                            content={q.text}
                            className={cn("qmap-box", current && "current")}
                          >
                            {current && <span className="qmap-now-tag">Answering now</span>}
                            <span className="qmap-txt">{railText(q.text)}</span>
                            {q.appliesToTeams.length > 1 && (
                              <span className="tqm-shared">
                                also asked by {q.appliesToTeams.length - 1} other{" "}
                                {plural(q.appliesToTeams.length - 1, "team")}
                              </span>
                            )}
                          </Tooltip>
                        );
                      })}
                    </div>
                  )}
                </section>
              );
            })}
          </div>
        </div>

        {silent.length > 0 && (
          <div className="qmap-sec">
            <span className="qmap-lbl">
              Activated · no additional questions ({silent.length})
            </span>
            <p className="tqm-silent-blurb">
              These teams review the package you already have. They have no artifact question —
              nothing here is waiting on you.
            </p>
            <div className="tqm-silent">
              {silent.map(({ team }) => {
                const note = TEAM_BY_ID[team.teamId]?.reviewNote;
                return (
                  <div className="tqm-silent-row" key={team.teamId} data-flip={team.teamId}>
                    <div className="tqm-silent-hd">
                      <span className="tqm-silent-name">{team.teamName}</span>
                      <span className={cn("tag", ENGAGEMENT_META[team.engagement].className)}>
                        {ENGAGEMENT_META[team.engagement].label}
                      </span>
                      {slaLabel(team) && <span className="tqm-sla">{slaLabel(team)}</span>}
                    </div>
                    {note && <p className="tqm-note">{note}</p>}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </nav>
  );
});
