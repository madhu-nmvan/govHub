import { useNavigate } from "react-router-dom";
import type { AgentState, ApiDocument, Phase } from "@/shared/api/types";
import { cn, formatSla, plural } from "@/shared/lib/format";
import { DocumentPanel } from "@/features/intake/documents/DocumentPanel";
import { useRail } from "@/shared/layout/railState";
import { routingSummary } from "@/shared/lib/uiLanguage";
import {
  IconAlert,
  IconArrowLeft,
  IconCheck,
  IconChecklist,
  IconChevron,
  IconFile,
  IconFlag,
  IconLock,
  IconSparkle,
  IconUsers,
} from "@/shared/ui/icons";

interface WorkspaceRailProps {
  submissionLabel: string;
  state: AgentState;
  documents: ApiDocument[];
  uploading: boolean;
  onFiles: (files: File[]) => void;
  /** Which stage the centre panel is showing. Normally the live phase; set
   * to an earlier one while the submitter is looking back at it. */
  viewing?: Phase;
  /** Jump the centre panel to a stage already behind you. Absent = the rail
   * is a read-only progress indicator, which is what it used to be. */
  onView?: (phase: Phase) => void;
}

interface StageDef {
  phase: Phase;
  title: string;
  /** Shown on every stage not currently active, so a future stage still says
   * something rather than sitting blank until its turn comes. */
  blurb: string;
  /** Shown once a stage is behind you — a fact, not a progress number, since
   * per-round answer counts aren't separable from the running total. */
  doneLine: string;
}

const STAGES: StageDef[] = [
  { phase: "INTAKE", title: "Intake", blurb: "Tell us about the request", doneLine: "Intake complete" },
  {
    phase: "TEAM_QUESTIONS",
    title: "Team questions",
    blurb: "Asked once, not per team",
    doneLine: "Every team's question answered",
  },
  { phase: "SEAL", title: "Finalize information", blurb: "Check and submit the request", doneLine: "Information finalized" },
  {
    phase: "DISPATCHED",
    title: "Submitted",
    blurb: "Review teams work in parallel",
    doneLine: "Submitted to review teams",
  },
];

/** Median time to answer one intake/team question, from the shape of the
 * bank (mostly single-select and yes/no). A horizon, not a promise. */
const SECONDS_PER_QUESTION = 25;

/** One glyph per stage, so a collapsed rail says WHICH stage rather than only
 *  how many are behind you. A numbered dot is a position; an icon is a place. */
const STAGE_ICON: Record<Phase, (p: { size?: number }) => JSX.Element> = {
  INTAKE: IconChecklist,
  CONFIRM_INTAKE: IconChecklist,
  TEAM_QUESTIONS: IconUsers,
  SEAL: IconCheck,
  DISPATCHED: IconFlag,
};

function estimate(remaining: number): string {
  const mins = Math.max(1, Math.round((remaining * SECONDS_PER_QUESTION) / 60));
  return `~${mins} min`;
}

/** Documents record their contribution in `provenance` as
 * `document:<filename> — "<evidence quote>"`. */
function contributionsByDocument(state: AgentState): Map<string, number> {
  const out = new Map<string, number>();
  for (const a of state.answers) {
    const m = /^document:([^\s—]+)/.exec(a.provenance ?? "");
    if (m) out.set(m[1], (out.get(m[1]) ?? 0) + 1);
  }
  return out;
}

export function WorkspaceRail({
  submissionLabel,
  state,
  documents,
  uploading,
  onFiles,
  viewing,
  onView,
}: WorkspaceRailProps) {
  const navigate = useNavigate();
  const { collapsed } = useRail();
  const { routing, progress, phase, ticketId } = state;

  // CONFIRM_INTAKE sits under the Intake node rather than earning a fifth
  // step. It is the same stage — the intake answers — being confirmed, and a
  // five-step rail would make the process look longer than it is.
  const railPhase: Phase = phase === "CONFIRM_INTAKE" ? "INTAKE" : phase;
  const stageIndex = STAGES.findIndex((s) => s.phase === railPhase);
  const triggered = routing.triggered;
  const decided = progress.teamsDecided;
  const approvers = triggered.filter((t) => t.engagement === "approver").length;
  const informed = triggered.length - approvers;
  const slowest = triggered.reduce<(typeof triggered)[number] | null>(
    (worst, t) => (!worst || t.slaHours > worst.slaHours ? t : worst),
    null,
  );
  const highRisk = triggered.filter((t) => t.riskTier === "HIGH").length;

  // Progress as a proportion, for the collapsed ring. `asked + remaining` is
  // the live denominator — it shrinks as the routing engine retires questions
  // that can no longer change the outcome, so the ring measures the interview
  // actually being run rather than the bank it was drawn from.
  const totalQuestions = Math.max(1, progress.asked + progress.remaining);
  const answeredCount = progress.asked;
  const pct = Math.round((answeredCount / totalQuestions) * 100);

  // The agent's own contribution, stated in its own terms.
  const machineAnswers = state.answers.filter(
    (a) => a.source === "doc_extracted" || a.source === "ai_inferred",
  ).length;
  // Answers that were given once and then stood in for the same fact asked
  // again — by a later team, or by every team that words it differently.
  const reusedAnswers = state.answers.filter((a) => a.source === "cascaded").length;
  const docContrib = contributionsByDocument(state);

  // Collapsed: the stage sequence and nothing else. The progress card, the
  // "done for you" summary and the evidence panel are all reference — worth
  // a click, not worth a fifth of the screen while you are mid-conversation.
  // Which stage you are on is the one fact that stays useful at a glance, so
  // it is the one fact that survives the collapse.
  if (collapsed) {
    return (
      <div className="wr-icons">
        {/* The way out, kept at the top where "All requests" sits when the
            rail is open — collapsing the rail should not cost you the only
            route back to your list. */}
        <button
          type="button"
          className="wri-back"
          title="All requests"
          aria-label="Back to all requests"
          onClick={() => navigate("/requests")}
        >
          <IconArrowLeft size={13} />
        </button>

        {/* Where you are, as one glance.
            A count alone ("2 left") answers "how much more" but not "how far
            in" — and after a document pre-fills thirty answers those are very
            different numbers. The ring carries the proportion, the centre
            carries what is left, and the tooltip carries the arithmetic. */}
        <div
          className="wri-ring"
          title={`${answeredCount} of ${totalQuestions} answered · ${progress.remaining} left · ${estimate(progress.remaining)}`}
          style={{ ["--pct" as string]: `${pct}` }}
        >
          <svg viewBox="0 0 36 36" aria-hidden="true">
            <circle className="wri-ring-track" cx="18" cy="18" r="15.5" />
            <circle
              className="wri-ring-fill"
              cx="18"
              cy="18"
              r="15.5"
              strokeDasharray={`${pct * 0.974} 97.4`}
            />
          </svg>
          <span className="wri-ring-n">{progress.remaining > 0 ? progress.remaining : "✓"}</span>
        </div>

        <div className="wri-steps">
          {STAGES.map((st, i) => {
            const status = i < stageIndex ? "done" : i === stageIndex ? "now" : "next";
            const reachable = Boolean(onView) && i < stageIndex;
            const Glyph = STAGE_ICON[st.phase];
            return (
              <button
                key={st.phase}
                type="button"
                className={cn("wri-step", status, reachable && "reachable")}
                disabled={!reachable}
                title={
                  status === "done"
                    ? `${st.title} — ${st.doneLine}`
                    : status === "now"
                      ? `${st.title} — in progress`
                      : `${st.title} — ${st.blurb}`
                }
                onClick={() => reachable && onView?.(st.phase)}
              >
                <span className="wri-dot">
                  {/* The check earns its place — it says "behind you" in a way
                      a dimmed glyph cannot. Everything else keeps its own icon
                      so the stage is identifiable, not just countable. */}
                  {status === "done" ? <IconCheck size={12} /> : <Glyph size={13} />}
                </span>
                {i < STAGES.length - 1 && <span className="wri-line" />}
              </button>
            );
          })}
        </div>

        {/* The three numbers that still mean something at 52px. Each is a fact
            about what happens next, not a label — the tooltip carries the
            noun so the strip stays quiet. */}
        <div className="wri-facts">
          {triggered.length > 0 && (
            <div
              className="wri-fact"
              title={`${triggered.length} teams activated · ${approvers} must decide, ${informed} kept informed`}
            >
              <IconUsers size={12} />
              <b>{triggered.length}</b>
            </div>
          )}
          {highRisk > 0 && (
            <div className="wri-fact risk" title={`${highRisk} high-risk ${plural(highRisk, "team")}`}>
              <IconAlert size={12} />
              <b>{highRisk}</b>
            </div>
          )}
          {documents.length > 0 && (
            <div
              className="wri-fact"
              title={`${documents.length} ${plural(documents.length, "document")} attached`}
            >
              <IconFile size={12} />
              <b>{documents.length}</b>
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="wr">
        <button className="wr-back" onClick={() => navigate("/requests")}>
          <IconArrowLeft size={12} />
          All requests
        </button>

        <div className="wr-id">
          <div className="wr-name" title={submissionLabel}>
            {submissionLabel}
          </div>
          <div className="wr-ticket">
            {ticketId ? (
              <span className="wr-tk live">
                <IconLock size={9} />
                {ticketId}
              </span>
            ) : (
              <span className="wr-tk">Ticket issued when submitted</span>
            )}
          </div>
        </div>

        {/* ---- The stepper — where you are, live detail lives INSIDE the
            current node instead of a disconnected box beneath it. --------- */}
        <ol className="wr-rail" aria-label={`Stage ${stageIndex + 1} of ${STAGES.length}`}>
          {STAGES.map((s, i) => {
            const status = i < stageIndex ? "done" : i === stageIndex ? "now" : "next";
            // A stage you have been through stays reachable. Intake is the
            // one that matters: after routing settles it is replaced
            // wholesale, so the answers that chose your teams became
            // unreachable at exactly the point they started mattering. This
            // does NOT change phase — phase is derived from graph state and
            // stays where the graph says it is. It only changes which stage
            // the centre panel is showing.
            const revisitable = Boolean(onView) && (status === "done" || status === "now");
            const isViewing = viewing !== undefined && viewing !== railPhase && viewing === s.phase;
            return (
              <li
                key={s.phase}
                className={cn("wr-node", status, revisitable && "can-open", isViewing && "viewing")}
              >
                <div className="wr-spine">
                  <span className="wr-dot">
                    {status === "done" ? <IconCheck size={10} /> : <i>{i + 1}</i>}
                  </span>
                  {i < STAGES.length - 1 && <span className="wr-connector" />}
                </div>
                <div className="wr-node-body">
                  <div className="wr-node-head">
                    {/* The whole head row is the target, and it says so at
                        REST — not only on hover. Shipped as a bare text
                        button whose only affordance was a hover underline,
                        which is indistinguishable from the plain heading
                        beside it: there is no hover on the way IN, so a
                        submitter has no reason to try it. The chevron is the
                        fix; the tinted hover surface is confirmation. */}
                    {revisitable ? (
                      <button
                        type="button"
                        className="wr-node-open"
                        onClick={() => onView?.(s.phase)}
                        aria-current={isViewing || undefined}
                        title={`Open the ${s.title.toLowerCase()} view`}
                      >
                        <span>{s.title}</span>
                        <IconChevron className="wr-node-caret" size={12} />
                      </button>
                    ) : (
                      <b>{s.title}</b>
                    )}
                    {status === "now" && !isViewing && <span className="wr-now-tag">now</span>}
                    {isViewing && <span className="wr-now-tag viewing">viewing</span>}
                  </div>

                  {status === "done" && <p className="wr-node-sub done">{s.doneLine}</p>}
                  {status === "next" && <p className="wr-node-sub">{s.blurb}</p>}

                  {status === "now" && (
                    <div className="wr-node-live">
                      {(s.phase === "INTAKE" || s.phase === "TEAM_QUESTIONS") && (
                        <>
                          <div className="wr-meter">
                            <i
                              style={{
                                width: `${progress.teamsTotal ? (decided / progress.teamsTotal) * 100 : 0}%`,
                              }}
                            />
                          </div>
                          <p className="wr-live-line">
                            <b>{progress.remaining}</b> {plural(progress.remaining, "question")}{" "}
                            left
                            {progress.remaining > 0 && <s>{estimate(progress.remaining)}</s>}
                          </p>
                          <p className="wr-live-sub">
                            {decided} of {progress.teamsTotal} teams checked
                          </p>
                        </>
                      )}
                      {s.phase === "SEAL" && (
                        <p className="wr-live-line">
                          {triggered.length > 0 ? (
                            <>
                              Ready to submit to <b>{triggered.length}</b>{" "}
                              {plural(triggered.length, "team")}
                            </>
                          ) : (
                            "Check the request before submitting"
                          )}
                        </p>
                      )}
                      {s.phase === "DISPATCHED" && (
                        <p className="wr-live-line">
                          {ticketId ? (
                            <>
                              <b>{ticketId}</b>
                            </>
                          ) : (
                            "Submitting…"
                          )}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ol>

        {/* ---- What you are committing to — only once there is something to
            say; a box that only ever reads "no team has been activated yet" is not
            information, it's a placeholder pretending to be one. ---------- */}
        {decided > 0 && (
          <section className="wr-block">
            <header>
              <h4>When you submit</h4>
            </header>
            <div className="wr-figs">
              <div className="wr-fig">
                <b>{triggered.length}</b>
                <s>{plural(triggered.length, "team")}</s>
              </div>
              <div className="wr-fig">
                <b>{approvers}</b>
                <s>must decide</s>
              </div>
              <div className="wr-fig">
                <b className={highRisk ? "hot" : undefined}>{highRisk}</b>
                <s>high risk</s>
              </div>
            </div>
            {slowest && (
              <div className="wr-slowest">
                <div className="wr-slowest-top">
                  <span>Longest review</span>
                  <b>{formatSla(slowest.slaHours)}</b>
                </div>
                <div className="wr-slowest-team" title={slowest.teamName}>
                  {slowest.teamName}
                </div>
              </div>
            )}
            {informed > 0 && (
              <p className="wr-line sub">
                {approvers} must decide · {informed} kept informed
              </p>
            )}
          </section>
        )}

        {/* ---- What the assistant did for you ------------------------------ */}
        {(machineAnswers > 0 || reusedAnswers > 0 || routing.ruledOut.length > 0) && (
          <section className="wr-block ai">
            <header>
              <h4>
                <IconSparkle size={10} />
                Done for you
              </h4>
            </header>
            <ul className="wr-credit">
              {routing.ruledOut.length > 0 && (
                <li>
                  <b>{routing.ruledOut.length}</b> {plural(routing.ruledOut.length, "team")} not
                  involved in this request
                </li>
              )}
              {machineAnswers > 0 && (
                <li>
                  <b>{machineAnswers}</b> {plural(machineAnswers, "answer")} read from your
                  documents
                </li>
              )}
              {reusedAnswers > 0 && (
                <li>
                  <b>{reusedAnswers}</b> {plural(reusedAnswers, "question")} filled from something
                  you already answered — you say it once
                </li>
              )}
            </ul>
          </section>
        )}

        {/* ---- Evidence ----------------------------------------------------- */}
        <section className="wr-block grow">
          <header>
            <h4>Evidence</h4>
            {documents.length > 0 && <span className="wr-pct">{documents.length}</span>}
          </header>
          {documents.length > 0 ? (
            <ul className="wr-docs">
              {documents.map((d) => {
                const n = docContrib.get(d.filename) ?? 0;
                return (
                  <li key={d.documentId}>
                    <span className="nm" title={d.filename}>
                      {d.filename}
                    </span>
                    <span className={cn("ct", n > 0 && "hit")}>
                      {n > 0 ? `${n} ${plural(n, "answer")}` : "no matches"}
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="wr-evidence-hint">
              A charter or architecture deck lets the assistant pre-fill answers instead of
              asking.
            </p>
          )}
          {/* Was `documents={[]}`, which silently suppressed the panel's own
              per-file extraction status — so a file that simply failed to
              parse was indistinguishable from one that parsed fine and
              matched nothing. */}
          <DocumentPanel documents={documents} compact busy={uploading} onFiles={onFiles} />
        </section>

        {routing.complete && (
          <div className="wr-sealed">
            <IconCheck size={11} />
            {routingSummary(state, { includeQuestions: true })}
          </div>
        )}
      </div>
    </>
  );
}
