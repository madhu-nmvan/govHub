const RING_R = 17;
const RING_C = 2 * Math.PI * RING_R;

export interface RailPod {
  value: string | number;
  label: string;
  color?: string;
}

interface StatRailProps {
  /** 0–100, or null when there are no decisions yet. */
  ringPct: number | null;
  ringLabel: string;
  pods: RailPod[];
}

/**
 * The narrow right-hand rail used on the portfolio screens — a completion ring
 * over a short stack of counts. (The workspace replaces this with the live
 * routing board, which is the whole story there.)
 */
export function StatRail({ ringPct, ringLabel, pods }: StatRailProps) {
  const pct = Math.min(100, Math.max(0, ringPct ?? 0));
  const offset = RING_C - (RING_C * pct) / 100;
  return (
    <div className="rail">
      <div className="railring">
        <svg width="42" height="42">
          <circle cx="21" cy="21" r={RING_R} fill="none" stroke="var(--line2)" strokeWidth="4" />
          <circle
            cx="21"
            cy="21"
            r={RING_R}
            fill="none"
            stroke="var(--eh-navy)"
            strokeWidth="4"
            strokeLinecap="round"
            strokeDasharray={RING_C}
            strokeDashoffset={offset}
            style={{
              transition: "stroke-dashoffset .8s cubic-bezier(.4,0,.2,1)",
              transform: "rotate(-90deg)",
              transformOrigin: "21px 21px",
            }}
          />
        </svg>
        <div className="pc">{ringPct === null ? "0%" : `${Math.round(ringPct)}%`}</div>
      </div>
      <div className="raillbl">{ringPct === null ? "No decisions yet" : ringLabel}</div>
      <div className="prail">
        {pods.map((p, i) => (
          <div key={p.label} style={{ display: "contents" }}>
            {i > 0 && <div className="prule" />}
            <div className="ppod">
              <b style={p.color ? { color: p.color } : undefined}>{p.value}</b>
              <s>{p.label}</s>
            </div>
          </div>
        ))}
      </div>
      <div className="railfoot">
        <div className="sv" />
        <div className="tx">SAVED</div>
      </div>
    </div>
  );
}
