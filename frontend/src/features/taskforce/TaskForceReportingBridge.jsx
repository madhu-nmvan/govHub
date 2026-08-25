/* eslint-disable react/only-export-components */
import React, { useEffect, useRef, useState } from "react";
import "@/styles/dynamic-runtime.css";

const palette = ["#173f7a", "#2f73df", "#48b7e8", "#16a394", "#78bd8d", "#edb447", "#d85c72", "#7a89a2"];
const REPORT_TEMPLATE_BY_CHART = Object.freeze({
  ticker: "metric-ticker",
  bar: "ranked-bars",
  deadline: "deadline-bars",
  timeline: "timeline-bars",
  donut: "distribution-donut",
  pie: "distribution-pie",
  line: "trend-line",
  "multi-line": "multi-trend-line",
  progress: "progress-bars",
  "stacked-bar": "stacked-bars",
  "grouped-bar": "grouped-bars",
  dashboard: "split-summary",
});

export function resolveReportTemplate(artifact) {
  const chartType = Object.hasOwn(REPORT_TEMPLATE_BY_CHART, artifact?.chartType) ? artifact.chartType : "bar";
  return { chartType, templateId: REPORT_TEMPLATE_BY_CHART[chartType] };
}

function formatTime(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Live data" : date.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function displayValue(value, format, unit = "") {
  if (value == null || value === "") return "—";
  if (format === "percent") return `${value}%`;
  if (format === "date") {
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" });
  }
  return `${value}${unit}`;
}

function DonutChart({ data, label = "Total" }) {
  const total = data.reduce((sum, item) => sum + (Number(item.value) || 0), 0);
  let offset = 0;
  const segments = data.map((item, index) => {
    const percentage = total ? (Number(item.value) || 0) / total * 100 : 0;
    const segment = { item, index, percentage, offset };
    offset += percentage;
    return segment;
  });
  return <div className="restored-donut-layout">
    <div className="restored-donut"><svg viewBox="0 0 120 120" role="img" aria-label={`${label}: ${total}`}><circle className="track" cx="60" cy="60" r="45" pathLength="100" />{segments.map(({ item, index, percentage, offset: segmentOffset }) => <circle key={item.label} className="segment" cx="60" cy="60" r="45" pathLength="100" stroke={palette[index % palette.length]} style={{ "--segment-length": percentage, "--segment-gap": 100 - percentage, "--segment-offset": -segmentOffset, "--segment-delay": `${index * 90}ms` }} />)}</svg><span><strong>{total}</strong><small>{label}</small></span></div>
    <div className="restored-chart-legend">{data.map((item, index) => <div key={item.label}><i style={{ background: palette[index % palette.length] }}></i><span>{item.label}</span><strong>{displayValue(item.value, null, item.unit)}</strong></div>)}</div>
  </div>;
}

function piePoint(angle, radius = 50) {
  const radians = (angle - 90) * Math.PI / 180;
  return { x: 60 + radius * Math.cos(radians), y: 60 + radius * Math.sin(radians) };
}

function pieSlicePath(startAngle, endAngle) {
  const start = piePoint(startAngle);
  const end = piePoint(endAngle);
  const sweep = endAngle - startAngle;
  if (sweep >= 359.999) return "M 60 10 A 50 50 0 1 1 59.999 10 Z";
  return `M 60 60 L ${start.x} ${start.y} A 50 50 0 ${sweep > 180 ? 1 : 0} 1 ${end.x} ${end.y} Z`;
}

function ChartTooltip({ item, total }) {
  if (!item) return null;
  const detail = item.tooltip || {};
  const summary = detail.summary?.length
    ? detail.summary
    : [{ label: "Share", value: `${Math.round((Number(item.value) || 0) / Math.max(1, total) * 100)}%` }];
  return <div className="restored-chart-tooltip" role="status" tabIndex="0" aria-label={`${item.label} drill-down details`} onClick={(event) => event.stopPropagation()}>
    <header><span>{item.label}</span><strong>{displayValue(item.value, null, item.unit)}</strong></header>
    <div className="restored-chart-tooltip-summary">{summary.map((row) => <span key={row.label}><small>{row.label}</small><b>{row.value}</b></span>)}</div>
    {detail.breakdown?.map((section) => <section key={section.label}>
      <strong>{section.label}</strong>
      <div>{section.items.map((row) => <span key={row.label}><small>{row.label}</small><b>{row.value}</b></span>)}</div>
    </section>)}
  </div>;
}

function PieChart({ data, label = "Requests", title = "" }) {
  const [activeIndex, setActiveIndex] = useState(null);
  const pieRef = useRef(null);
  useEffect(() => {
    if (activeIndex == null) return undefined;
    const closeOutside = (event) => {
      if (!pieRef.current?.contains(event.target)) setActiveIndex(null);
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, [activeIndex]);
  const total = data.reduce((sum, item) => sum + (Number(item.value) || 0), 0);
  let angle = 0;
  const slices = data.map((item, index) => {
    const value = Number(item.value) || 0;
    const sweep = total ? value / total * 360 : 0;
    const slice = { item, index, value, start: angle, end: angle + sweep };
    angle += sweep;
    return slice;
  });
  return <div className="restored-pie-chart">
    {title && <strong className="restored-pie-title">{title}</strong>}
    <div className="restored-pie-layout" onClick={() => setActiveIndex(null)}>
      <div className="restored-pie" ref={pieRef}><svg viewBox="0 0 120 120" role="img" aria-label={`${label} by category; ${total} total`}><title>{`${label} by category`}</title><desc>{data.map((item) => `${item.label}: ${item.value}`).join("; ")}</desc>{slices.map(({ item, index, value, start, end }) => <path key={`${item.label}-${index}`} d={pieSlicePath(start, end)} fill={palette[index % palette.length]} className={activeIndex === index ? "active" : ""} style={{ "--slice-delay": `${index * 80}ms` }} tabIndex="0" aria-label={`${item.label}: ${value}`} aria-pressed={activeIndex === index} onClick={(event) => { event.stopPropagation(); setActiveIndex((current) => current === index ? null : index); }} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); event.stopPropagation(); setActiveIndex((current) => current === index ? null : index); } }}><title>{`${item.label}: ${value}`}</title></path>)}</svg><ChartTooltip item={activeIndex == null ? null : data[activeIndex]} total={total} /></div>
      <div className="restored-chart-legend restored-pie-legend">
        <div className="restored-pie-total"><span><small>Total</small>{label}</span><strong>{total}</strong></div>
        {data.map((item, index) => <div key={item.label}><i style={{ background: palette[index % palette.length] }}></i><span>{item.label}<small>{total ? Math.round((Number(item.value) || 0) / total * 100) : 0}%</small></span><strong>{displayValue(item.value, null, item.unit)}</strong></div>)}
      </div>
    </div>
  </div>;
}

export function buildBarAxisTicks(maxValue) {
  const max = Math.max(1, Number(maxValue) || 0);
  const step = Number.isInteger(max) ? Math.max(1, Math.ceil(max / 4)) : max / 4;
  const ticks = [];
  for (let value = 0; value < max; value += step) ticks.push(Number(value.toFixed(2)));
  if (ticks.at(-1) !== max) ticks.push(max);
  return ticks;
}

function BarChart({ data, mode = "bar" }) {
  const max = Math.max(1, ...data.map((item) => Number(item.value) || 0));
  const ticks = buildBarAxisTicks(max);
  return <div className={`restored-bar-chart is-${mode}`} role="img" aria-label={`${mode} chart`}>
    {data.length > 0 && <div className="restored-bar-axis" aria-hidden="true"><span /><div>{ticks.map((tick, index) => <i key={`${tick}-${index}`} style={{ "--tick-position": `${tick / max * 100}%` }}>{tick}</i>)}</div><span /></div>}
    {data.length ? data.map((item, index) => <div className="restored-bar-row" key={`${item.label}-${index}`}>
    <span title={item.label}>{item.label}<small>{item.meta}</small></span>
    <div className="restored-bar-track" title={`${item.label}: ${displayValue(item.value, null, item.unit)}`}><i style={{ "--bar-size": `${Math.max(item.value ? 3 : 0, (Number(item.value) || 0) / max * 100)}%`, "--bar-color": item.status === "overdue" ? "#d64562" : palette[index % palette.length], "--bar-delay": `${index * 70}ms` }}></i></div>
    <strong>{displayValue(item.value, null, item.unit)}</strong>
    {item.status && <em>{item.status}</em>}
  </div>) : <p className="restored-report-empty">No records match this report right now.</p>}</div>;
}

function ProgressChart({ data }) {
  return <div className="restored-progress-chart">{data.length ? data.map((item, index) => {
    const value = Math.max(0, Number(item.value) || 0);
    const width = Math.min(100, value);
    const danger = value >= 100 || String(item.status || "").toLowerCase().includes("overdue");
    return <div key={`${item.label}-${index}`}><header><span><strong>{item.label}</strong><small>{item.meta || item.status}</small></span><b>{displayValue(item.value, null, item.unit)}</b></header><div><i className={danger ? "danger" : ""} style={{ "--progress-size": `${width}%`, "--progress-delay": `${index * 80}ms` }}></i></div>{item.status && <em>{item.status}</em>}</div>;
  }) : <p className="restored-report-empty">No records match this report right now.</p>}</div>;
}

function StackedBarChart({ series }) {
  const labels = [...new Set(series.flatMap((item) => item.data.map((point) => point.label)))];
  return <div className="restored-stacked-chart"><div className="restored-series-legend">{series.map((item, index) => <span key={item.name}><i style={{ background: palette[index % palette.length] }} />{item.name}</span>)}</div>{labels.map((label) => {
    const values = series.map((item) => Number(item.data.find((point) => point.label === label)?.value) || 0);
    const total = values.reduce((sum, value) => sum + value, 0);
    return <div className="restored-stack-row" key={label}><span title={label}>{label}</span><div>{values.map((value, index) => <i key={`${label}-${series[index].name}`} style={{ "--stack-size": `${total ? value / total * 100 : 0}%`, "--stack-color": palette[index % palette.length], "--stack-delay": `${index * 90}ms` }} title={`${series[index].name}: ${value}`} />)}</div><strong>{total}d</strong></div>;
  })}</div>;
}

function MultiSeriesChart({ series, chartType }) {
  const labels = [...new Set(series.flatMap((item) => item.data.map((point) => point.label)))];
  const max = Math.max(1, ...series.flatMap((item) => item.data.map((point) => Number(point.value) || 0)));
  if (["multi-line", "line"].includes(chartType)) {
    return <div className="restored-multi-chart"><div className="restored-series-legend">{series.map((item, index) => <span key={item.name}><i style={{ background: palette[index % palette.length] }} />{item.name}</span>)}</div><svg viewBox="0 0 660 280" role="img" aria-label="Multi-series trend">{[0, 1, 2, 3, 4].map((tick) => { const y = 35 + tick * 45; const value = Math.round(max * (1 - tick / 4)); return <g key={tick}><line x1="58" x2="630" y1={y} y2={y} /><text className="axis-value" x="48" y={y + 4}>{value}</text></g>; })}{series.map((item, seriesIndex) => { const points = labels.map((label, index) => { const value = Number(item.data.find((point) => point.label === label)?.value) || 0; return { x: labels.length === 1 ? 344 : 58 + index * (572 / Math.max(1, labels.length - 1)), y: 215 - value / max * 180, value, label }; }); const pointString = points.map((point) => `${point.x},${point.y}`).join(" "); return <g key={item.name} style={{ color: palette[seriesIndex % palette.length], "--series-delay": `${seriesIndex * 160}ms` }}><polyline pathLength="1" points={pointString} />{points.map((point) => <g className="restored-chart-point" key={`${item.name}-${point.label}`}><circle cx={point.x} cy={point.y} r="5" /><title>{`${point.label}: ${point.value}`}</title></g>)}</g>; })}{labels.map((label, index) => <text key={label} x={labels.length === 1 ? 344 : 58 + index * (572 / Math.max(1, labels.length - 1))} y="250">{label}</text>)}</svg></div>;
  }
  return <div className="restored-grouped-chart"><div className="restored-series-legend">{series.map((item, index) => <span key={item.name}><i style={{ background: palette[index % palette.length] }} />{item.name}</span>)}</div>{labels.map((label, labelIndex) => <div key={label}><span>{label}</span><div>{series.map((item, index) => { const value = Number(item.data.find((point) => point.label === label)?.value) || 0; return <i key={`${label}-${item.name}`} style={{ "--column-size": `${Math.max(value ? 8 : 2, value / max * 100)}%`, "--column-color": palette[index % palette.length], "--column-delay": `${labelIndex * 80 + index * 45}ms` }} title={`${item.name}: ${value}`} />; })}</div></div>)}</div>;
}

function ReportTable({ artifact }) {
  const configured = artifact.table || {};
  const columns = configured.columns?.length ? configured.columns : [{ key: "label", label: "Category" }, { key: "value", label: "Value" }];
  const rows = configured.rows?.length ? configured.rows : artifact.data || [];
  return <details className="restored-report-table"><summary>View supporting records <span>{rows.length}</span></summary><div><table><thead><tr>{columns.map((column) => <th key={column.key}>{column.label}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={row.requestId || row.request_id || row.label || index}>{columns.map((column) => <td key={column.key}>{displayValue(row[column.key], column.format)}</td>)}</tr>)}</tbody></table></div></details>;
}

function PinIcon() {
  return <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 3h6l-.5 5 3.5 3v2h-5v8l-2-2v-6H6v-2l3.5-3L9 3Z" /></svg>;
}

function ReportPinButton({ artifact, pinned, onPin, className = "" }) {
  if (!onPin) return null;
  const action = pinned ? "Unpin" : "Pin";
  return <button
    className={`restored-report-pin ${pinned ? "is-active" : ""} ${className}`.trim()}
    type="button"
    onClick={() => onPin(artifact)}
    aria-label={`${action} ${artifact.title}`}
    aria-pressed={pinned}
    title={`${action} report`}
  ><PinIcon /></button>;
}

function TickerReport({ artifact, pinned, onPin, presentation }) {
  const data = artifact.data || [];
  const fallbackValue = data.reduce((sum, item) => sum + (Number(item.value) || 0), 0);
  const ticker = artifact.ticker || { label: artifact.title, value: fallbackValue, unit: "" };
  return <article
    className={`restored-report-card restored-ticker-pill report-presentation-${presentation} ${pinned ? "is-pinned" : ""}`}
    data-chart-type="ticker"
    data-template-id="metric-ticker"
    data-layout-size="ticker"
    data-generated-at={artifact.generatedAt}
    tabIndex="0"
    aria-label={`${ticker.label}: ${displayValue(ticker.value, null, ticker.unit)}. Hover or focus for details.`}
  >
    <span className="restored-ticker-mark" aria-hidden="true"><i /></span>
    <span className="restored-ticker-copy">
      <small>{ticker.label}</small>
      <strong>{displayValue(ticker.value, null, ticker.unit)}</strong>
      <em>Live PostgreSQL report</em>
    </span>
    <ReportPinButton artifact={artifact} pinned={pinned} onPin={onPin} className="restored-ticker-pin" />
    <aside className="restored-ticker-detail" role="tooltip">
      <header><strong>{artifact.title}</strong><span>{displayValue(ticker.value, null, ticker.unit)}</span></header>
      <p>{artifact.subtitle}</p>
      <div>{data.slice(0, 6).map((item) => <span key={item.label}><small>{item.label}</small><b>{displayValue(item.value, null, item.unit)}</b></span>)}</div>
      <footer>Updated {formatTime(artifact.generatedAt)}</footer>
    </aside>
  </article>;
}

export function ReportChart({ artifact, pinned = false, onPin, presentation = "full" }) {
  const data = artifact.data || [];
  const series = artifact.series || [];
  const { chartType, templateId } = resolveReportTemplate(artifact);
  const compactPreview = presentation === "preview";
  const compactReport = presentation === "preview" || presentation === "tile";
  const hasKpis = artifact.kpis?.length > 0;
  if (chartType === "ticker") {
    return <TickerReport artifact={artifact} pinned={pinned} onPin={onPin} presentation={presentation} />;
  }
  let visual;
  if (chartType === "pie") visual = <PieChart data={data} />;
  else if (chartType === "donut") visual = <DonutChart data={data} />;
  else if (chartType === "progress") visual = <ProgressChart data={data} />;
  else if (chartType === "stacked-bar") visual = <StackedBarChart series={series} />;
  else if (["grouped-bar", "multi-line"].includes(chartType)) visual = <MultiSeriesChart series={series} chartType={chartType} />;
  else if (chartType === "dashboard") visual = compactPreview
    ? <PieChart data={data.length ? data : series[0]?.data || []} label="Open requests" />
    : <div className="restored-inventory-pies"><PieChart data={data} label="Open requests by state" title="By state" /><PieChart data={series[0]?.data || []} label="Open requests by age" title="By age" /></div>;
  else if (chartType === "line") visual = <MultiSeriesChart series={series.length ? series : [{ name: artifact.title, data }]} chartType="line" />;
  else if (chartType === "bar" && series.length) visual = <MultiSeriesChart series={series} chartType="grouped-bar" />;
  else visual = <BarChart data={data} mode={chartType} />;

  return <article className={`restored-report-card report-presentation-${presentation} schema-${artifact.schemaVersion || 1} chart-${chartType} ${pinned ? "is-pinned" : ""}`} data-chart-type={chartType} data-template-id={templateId} data-layout-size={artifact.layoutSize || "auto"} data-generated-at={artifact.generatedAt}>
    <header>
      <div><div className="restored-report-live"><i />{pinned ? "Pinned · live" : "Live PostgreSQL report"}</div><h3>{artifact.title}</h3><p>{artifact.subtitle}</p></div>
      <ReportPinButton artifact={artifact} pinned={pinned} onPin={onPin} />
    </header>
    {hasKpis && !compactReport && <section className="restored-report-kpis" aria-label="Report summary">{artifact.kpis.map((kpi) => <div className={kpi.tone || ""} key={kpi.label}><small>{kpi.label}</small><strong>{displayValue(kpi.value, null, kpi.unit)}</strong></div>)}</section>}
    <section className="restored-report-visual">{visual}</section>
    {!compactReport && artifact.insight && <p className="restored-report-insight"><strong>GovAI readout</strong>{artifact.insight}</p>}
    {!compactReport && <ReportTable artifact={artifact} />}
    {!compactReport && <footer><span className="restored-report-fresh"><i />Updated {formatTime(artifact.generatedAt)}</span><span>{artifact.source?.system || "PostgreSQL"} · {String(artifact.source?.metric || "portfolio").replaceAll("_", " ")}</span></footer>}
  </article>;
}
