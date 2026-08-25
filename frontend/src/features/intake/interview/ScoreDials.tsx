import { useId, useState } from "react";
import type { ReactNode } from "react";
import type { QualityScore, RiskScore, RubricItemResult } from "@/shared/api/types";
import { Tooltip } from "@/shared/ui/Tooltip";
import { IconDots } from "@/shared/ui/icons";
import { qualityWhy, riskWhy } from "@/shared/lib/scoreNarrative";

/**
 * Quality-of-Submission and Risk — two dial indicators, built to the dark
 * reference mockup deliberately: this is the one place in the app that
 * intentionally departs from the light theme everywhere else, because that
 * is what was asked for and shown. Everything else on this screen stays
 * light; these two cards are a contained, self-consistent exception, not a
 * second theme creeping in.
 *
 * The numbers are never editorialised further than the rubric config
 * already decided (see backend/src/govhub/engine/seed/{quality,risk}_rubric.json) — this
 * component only renders what scoring_service computed.
 *
 * Explainability comes at two depths, and neither is hidden. The card always
 * states WHY in one line (lib/scoreNarrative.ts), and a control opens the
 * full per-item breakdown — every rubric item, its credit, its weight, the
 * points it earned out of what it could have, and the rationale that earned
 * it. Hover still shows the same breakdown for anyone who finds it, but it is
 * no longer the only way in: a tooltip is not discoverable, and the score
 * under it was being read as unexplained.
 */

const WEIGHT_LABEL: Record<string, string> = { high: "High", medium: "Medium", low: "Low" };

function creditLabel(credit: string): string {
  const c = credit.toLowerCase();
  if (c === "yes") return "Yes";
  if (c === "no") return "No";
  if (c === "full") return "Full credit";
  if (c === "partial") return "Partial credit";
  if (c === "none") return "No credit";
  return credit;
}

function creditGood(credit: string): boolean {
  return credit === "yes" || credit === "full";
}

/** A 270° arc gauge — track drawn first at low opacity, value drawn over it
 * in the dial's own colour. The 90° gap sits at the bottom, the conventional
 * "speedometer" reading: empty pointing down-left, full pointing down-right. */
function Gauge({ pct, color, size = 132, children }: { pct: number; color: string; size?: number; children: ReactNode }) {
  const stroke = 11;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const sweep = 0.75; // 270 of 360 degrees
  const arcLen = c * sweep;
  const valueLen = Math.max(0, Math.min(1, pct / 100)) * arcLen;
  const center = size / 2;
  return (
    <div className="dial-gauge" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden>
        <g transform={`rotate(135 ${center} ${center})`}>
          <circle
            cx={center}
            cy={center}
            r={r}
            fill="none"
            stroke="rgba(255,255,255,0.12)"
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${arcLen} ${c}`}
          />
          <circle
            cx={center}
            cy={center}
            r={r}
            fill="none"
            stroke={color}
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${valueLen} ${c}`}
          />
        </g>
      </svg>
      <div className="dial-gauge-center">{children}</div>
    </div>
  );
}

function RubricTable({ items }: { items: RubricItemResult[] }) {
  return (
    <div className="rubric-bd">
      {items.map((it) => (
        <div className="rubric-bd-row" key={it.id}>
          <div className="rubric-bd-top">
            <span className={creditGood(it.credit) ? "rubric-bd-credit good" : "rubric-bd-credit"}>
              {creditLabel(it.credit)}
            </span>
            <span className="rubric-bd-weight">{WEIGHT_LABEL[it.weight] ?? it.weight} weight</span>
            <span className="rubric-bd-pts">
              +{it.pointsEarned} / {it.pointsPossible}
            </span>
          </div>
          <div className="rubric-bd-q">{it.text}</div>
          <div className="rubric-bd-why">{it.rationale}</div>
        </div>
      ))}
    </div>
  );
}

/**
 * One dial. Both scores render through this so the two can never disagree
 * about how a score is presented — they did once, and the risk card kept a
 * label the quality card had already lost.
 */
function DialCard({
  title,
  pill,
  pillClass,
  cardClass,
  score,
  color,
  why,
  items,
  compact,
  tooltipPlacement,
}: {
  title: string;
  pill: string;
  pillClass: string;
  cardClass: string;
  score: number;
  color: string;
  why: string;
  items: RubricItemResult[];
  compact: boolean;
  tooltipPlacement: "auto" | "bottom-end";
}) {
  const [open, setOpen] = useState(false);
  const panelId = useId();

  return (
    <div className="dial-slot">
      <Tooltip
        content={<RubricTable items={items} />}
        maxWidth={440}
        maxHeight={360}
        placement={tooltipPlacement}
        className="dial-card-anchor"
        aria-label={`${title}. The full breakdown is on the card.`}
      >
        <div className={`dial-card ${cardClass}`}>
          <div className="dial-card-hd">
            <span>{title}</span>
            <IconDots size={14} />
          </div>
          <span className={`dial-pill ${pillClass}`}>{pill}</span>
          <Gauge pct={score} color={color} size={compact ? 76 : 108}>
            <b style={{ color }}>{Math.round(score)}</b>
          </Gauge>
          {/* The line that replaced "N rubric items". It says what happened to
              THIS request instead of how many checks our config contains.
              Lead only, not the model's rationale sentence after the em dash
              — that made the card tall. The rationale isn't gone: it's still
              the first row inside "Show all N checks" below, one click away
              instead of forced onto the card by default. */}
          <p className="dial-why">{why.split(" — ")[0]}</p>
          <button
            type="button"
            className="dial-breakdown-toggle"
            aria-expanded={open}
            aria-controls={panelId}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? "Hide" : "Show"} all {items.length} checks
          </button>
        </div>
      </Tooltip>
      {open && (
        <div className="dial-breakdown" id={panelId}>
          <RubricTable items={items} />
        </div>
      )}
    </div>
  );
}

export function ScoreDials({
  quality,
  risk,
  compact = false,
  tooltipPlacement = "auto",
}: {
  quality: QualityScore;
  risk: RiskScore;
  compact?: boolean;
  tooltipPlacement?: "auto" | "bottom-end";
}) {
  const qualityColor = quality.accepted ? "#3ddc84" : "#e5484d";
  const riskColor = risk.band === "high" ? "#e5484d" : risk.band === "medium" ? "#f5a623" : "#3ddc84";

  return (
    <div className={`score-dials${compact ? " compact" : ""}`}>
      <DialCard
        title="Quality of Submission"
        pill={quality.accepted ? "Accepted" : "Below threshold"}
        pillClass={quality.accepted ? "good" : "bad"}
        cardClass="quality-score-card"
        score={quality.score}
        color={qualityColor}
        why={qualityWhy(quality)}
        items={quality.items}
        compact={compact}
        tooltipPlacement={tooltipPlacement}
      />

      <DialCard
        title="Request risk score"
        pill={`${risk.band === "high" ? "High" : risk.band === "medium" ? "Medium" : "Low"} risk band`}
        pillClass={risk.band}
        cardClass={`risk-score-card ${risk.band}`}
        score={risk.score}
        color={riskColor}
        why={riskWhy(risk)}
        items={risk.items}
        compact={compact}
        tooltipPlacement={tooltipPlacement}
      />
    </div>
  );
}
