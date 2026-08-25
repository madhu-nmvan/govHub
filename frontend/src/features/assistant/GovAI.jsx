/* eslint-disable react-hooks/exhaustive-deps */
import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, post } from "@/shared/api/taskAdmin";
import { ReportChart } from "@/features/taskforce/TaskForceReportingBridge";
import PinnedReportGrid, { defaultPinnedReportPrompts, reportIsPinned, togglePinnedReport } from "@/features/assistant/PinnedReportGrid";
import { curatedReportWaitRemaining, waitForReportReveal } from "@/features/assistant/reportRevealDelay";
import { planningChartType } from "@/features/assistant/assistantHistory";
import ShellIcons, { ShellIcon } from "@/shared/ui/ShellIcons";
import "@/features/assistant/role-context-chat.css";

async function refreshReport(user, artifact) {
  if (!artifact.query) return artifact;
  const result = artifact.agentic?.reportSpec
    ? await post("/api/assistant/reports/render", {
        message: artifact.query,
        chartType: artifact.chartType,
        reportSpec: artifact.agentic.reportSpec,
      })
    : user.role === "taskforce-lead" && artifact.agentic?.plan
    ? await post("/api/taskforce/reports/render", { message: artifact.query, plan: artifact.agentic.plan })
    : await post("/api/assistant", { message: artifact.query });
  return result.blocks?.find((block) => block.type === "chart")?.artifact || artifact;
}

export default function GovAI({ user, location = "workspace", autoLoadReport = false, pinTargetSelector = null }) {
  const [open, setOpen] = useState(false);
  const [context, setContext] = useState(null);
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [busyMessage, setBusyMessage] = useState("GovAI is thinking within your authorized scope…");
  const [error, setError] = useState("");
  const [pinnedReports, setPinnedReports] = useState([]);
  const [pinTarget, setPinTarget] = useState(null);
  const inputRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    setContext(null);
    setMessages([]);
    setPinnedReports([]);
    setError("");
    api("/api/assistant/context")
      .then(async (result) => {
        if (cancelled) return;
        setContext(result);
        setMessages([{ role: "assistant", text: result.introduction }]);
        const defaultPrompts = defaultPinnedReportPrompts(user.role, result.suggestions, { location, autoLoadReport });
        if (!defaultPrompts.length) return;
        setBusyMessage(defaultPrompts.length > 1 ? "Building your default governed reports…" : "Building your governed report…");
        setBusy(true);
        const requestStartedAt = Date.now();
        const generated = (await Promise.all(defaultPrompts.map(async (prompt) => {
          try {
            const liveResult = await post("/api/assistant", { message: prompt });
            return { prompt, liveResult };
          } catch {
            return null;
          }
        }))).filter(Boolean);
        const revealWait = Math.max(0, ...generated.map(({ liveResult }) => curatedReportWaitRemaining(liveResult, requestStartedAt)));
        await waitForReportReveal(revealWait);
        if (cancelled) return;
        const reportMessages = generated.map(({ liveResult }) => ({
          role: "assistant",
          text: liveResult.reply,
          artifact: liveResult.blocks?.find((block) => block.type === "chart")?.artifact || null,
        }));
        const artifacts = reportMessages.map((message) => message.artifact).filter(Boolean);
        setMessages([
          { role: "assistant", text: result.introduction },
          ...reportMessages,
        ]);
        setPinnedReports(artifacts);
        const updatedContext = generated.find(({ liveResult }) => liveResult.context)?.liveResult.context;
        if (updatedContext) setContext((current) => ({ ...current, ...updatedContext }));
        if (!artifacts.length) setError("Default reports could not be loaded. You can still ask GovAI to create one.");
      })
      .catch((value) => { if (!cancelled) setError(value.message || "Assistant context is unavailable."); })
      .finally(() => { if (!cancelled) setBusy(false); });
    return () => { cancelled = true; };
  }, [autoLoadReport, location, user.role, user.username]);

  useEffect(() => {
    const selector = pinTargetSelector || (location === "command center" ? "#reporting" : null);
    setPinTarget(selector ? document.querySelector(selector) : null);
  }, [location, pinTargetSelector]);

  useEffect(() => {
    if (open) window.requestAnimationFrame(() => inputRef.current?.focus());
  }, [open]);

  const ask = async (prompt = text) => {
    const message = String(prompt || "").trim();
    if (!message || busy) return;
    setOpen(true);
    setText("");
    setBusyMessage(/\breport\b|\b(?:ticker|metric|kpi)\s+pill\b/i.test(message) ? "Building your governed report…" : "GovAI is thinking within your authorized scope…");
    setBusy(true);
    setMessages((current) => [...current, { role: "user", text: message }]);
    try {
      const history = messages.slice(-12).map((item) => ({
        role: item.role,
        text: item.text,
        hasReport: Boolean(item.artifact),
        reportSpec: item.artifact?.agentic?.reportSpec || null,
        chartType: planningChartType(item.artifact?.chartType),
      }));
      const requestStartedAt = Date.now();
      const result = await post("/api/assistant", { message, history });
      await waitForReportReveal(curatedReportWaitRemaining(result, requestStartedAt));
      const artifact = result.blocks?.find((block) => block.type === "chart")?.artifact || null;
      setMessages((current) => [...current, { role: "assistant", text: result.reply, artifact }]);
      if (result.context) setContext((current) => ({ ...current, ...result.context }));
    } catch (value) {
      setMessages((current) => [...current, { role: "assistant", text: value.message || "GovAI is temporarily unavailable." }]);
    } finally {
      setBusy(false);
    }
  };

  const togglePin = (artifact) => {
    const update = togglePinnedReport(pinnedReports, artifact);
    setPinnedReports(update.reports);
    setError(update.limitReached ? "You can pin up to 4 reports." : "");
  };

  const pinnedReportSignature = pinnedReports.map((artifact) => artifact.pinKey || artifact.query || artifact.artifactId).join("|");
  useEffect(() => {
    if (!pinnedReportSignature) return undefined;
    const refreshTimer = window.setInterval(async () => {
      if (document.visibilityState !== "visible") return;
      try {
        const refreshed = (await Promise.all(pinnedReports.map((artifact) => refreshReport(user, artifact)))).filter(Boolean);
        setPinnedReports(refreshed);
      } catch (value) {
        setError(value.message || "Live reports could not be refreshed.");
      }
    }, 30000);
    return () => window.clearInterval(refreshTimer);
  }, [pinnedReportSignature, user.role, user.username]);

  const shell = <div className={`role-chat-root ${open ? "open" : ""}`} data-govai-shell="standard" data-role={user.role} data-location={location}>
    <ShellIcons />
    {pinnedReports.length > 0 && pinTarget
      ? createPortal(<PinnedReportGrid reports={pinnedReports} onToggle={togglePin} className="role-command-report" />, pinTarget)
      : pinnedReports.length > 0 && <PinnedReportGrid reports={pinnedReports} onToggle={togglePin} className="role-chat-pinned" />}
    <aside className="role-chat-panel" aria-label={`${user.roleLabel} GovAI`} aria-hidden={!open}>
      <header>
        <span className="role-chat-mark"><ShellIcon name="spark" /></span>
        <div><strong>{context?.label || "GovAI"}</strong><small>{context?.scope || "Loading your authorized context…"}</small></div>
        <button type="button" onClick={() => setOpen(false)} aria-label="Close GovAI"><ShellIcon name="x" /></button>
      </header>
      <div className="role-chat-context"><ShellIcon name="lock" /><span><strong>{user.name}</strong><small>{user.roleLabel} · {location}</small></span></div>
      <div className="role-chat-messages" aria-live="polite">
        {messages.map((message, index) => <article className={message.role} key={`${message.role}-${index}`}><p>{message.text}</p>{message.artifact && <ReportChart artifact={message.artifact} presentation="preview" pinned={reportIsPinned(pinnedReports, message.artifact)} onPin={togglePin} />}</article>)}
        {busy && <article className="assistant role-chat-waiting"><p><i aria-hidden="true" />{busyMessage}</p></article>}
        {error && <article className="assistant error"><p>{error}</p></article>}
      </div>
      {context?.suggestions?.length > 0 && <div className="role-chat-suggestions">{context.suggestions.map((suggestion) => <button type="button" key={suggestion} onClick={() => ask(suggestion)}>{suggestion}</button>)}</div>}
      <form onSubmit={(event) => { event.preventDefault(); ask(); }}>
        <input ref={inputRef} value={text} onChange={(event) => setText(event.target.value)} placeholder={`Ask within your ${user.roleLabel.toLowerCase()} access…`} />
        <button type="submit" disabled={busy} aria-label="Send to GovAI"><ShellIcon name="send" /></button>
      </form>
      <footer><span><i /> Live PostgreSQL · auto-refreshing</span><small>Allow-listed non-confidential data only</small></footer>
    </aside>
    <button className="role-chat-launcher" type="button" aria-label={`Open ${user.roleLabel} GovAI`} aria-expanded={open} onClick={() => setOpen((current) => !current)}>
      <ShellIcon name={open ? "x" : "spark"} /><span>{open ? "Close" : "Ask GovAI"}</span>
    </button>
  </div>;

  // Render the canonical shell directly under <body> so page-level workspace
  // rules cannot restyle its buttons, icons, typography, or positioning.
  return typeof document === "undefined" ? shell : createPortal(shell, document.body);
}
