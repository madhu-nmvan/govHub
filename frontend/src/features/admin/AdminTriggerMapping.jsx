import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api } from "@/shared/api/taskAdmin";
import { ShellIcon } from "@/shared/ui/ShellIcons";

function MappingLines({ surfaceRef, teamRef, questionRefs, mappedIds, refreshKey }) {
  const [geometry, setGeometry] = useState({ width: 0, height: 0, paths: [] });
  useLayoutEffect(() => {
    const surface = surfaceRef.current;
    const team = teamRef.current;
    if (!surface || !team) return undefined;
    const update = () => {
      const bounds = surface.getBoundingClientRect();
      const origin = team.getBoundingClientRect();
      const x1 = origin.right - bounds.left;
      const y1 = origin.top + origin.height / 2 - bounds.top;
      const paths = [...mappedIds].map((id) => {
        const target = questionRefs.current.get(id);
        if (!target) return null;
        const box = target.getBoundingClientRect();
        const x2 = box.left - bounds.left;
        const y2 = box.top + box.height / 2 - bounds.top;
        const bend = Math.max(38, (x2 - x1) * .52);
        return { id, d: `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}` };
      }).filter(Boolean);
      setGeometry({ width: surface.clientWidth, height: surface.clientHeight, paths });
    };
    const observer = new ResizeObserver(update);
    observer.observe(surface);
    surface.querySelectorAll(".admin-matrix-scroll").forEach((element) => element.addEventListener("scroll", update));
    window.addEventListener("resize", update);
    update();
    return () => {
      observer.disconnect();
      surface.querySelectorAll(".admin-matrix-scroll").forEach((element) => element.removeEventListener("scroll", update));
      window.removeEventListener("resize", update);
    };
  }, [surfaceRef, teamRef, questionRefs, mappedIds, refreshKey]);
  return <svg className="admin-mapping-lines" width={geometry.width} height={geometry.height} viewBox={`0 0 ${geometry.width} ${geometry.height}`} aria-hidden="true">
    {geometry.paths.map((path) => <path key={path.id} d={path.d} />)}
  </svg>;
}

export default function AdminTriggerMapping({ onToast, onError }) {
  const [data, setData] = useState({ teams: [], questions: [], mappings: {}, source: null });
  const [selectedId, setSelectedId] = useState(null);
  const [draft, setDraft] = useState(new Set());
  const [search, setSearch] = useState("");
  const [teamSearch, setTeamSearch] = useState("");
  const [newQuestion, setNewQuestion] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const surfaceRef = useRef(null);
  const selectedTeamRef = useRef(null);
  const questionRefs = useRef(new Map());

  useEffect(() => {
    let cancelled = false;
    api("/api/admin/trigger-mapping").then((result) => {
      if (cancelled) return;
      setData(result);
      const initial = result.teams[0]?.id || null;
      setSelectedId(initial);
      setDraft(new Set(result.mappings[initial] || []));
    }).catch((error) => onError(error.message)).finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [onError]);

  const chooseTeam = (teamId) => {
    if (dirty && !window.confirm("Discard unsaved mapping changes?")) return;
    setSelectedId(teamId);
    setDraft(new Set(data.mappings[teamId] || []));
    setDirty(false);
  };
  const toggle = (questionId, forceAdd = false) => {
    setDraft((current) => {
      const next = new Set(current);
      if (forceAdd) next.add(questionId);
      else if (next.has(questionId)) next.delete(questionId);
      else next.add(questionId);
      return next;
    });
    setDirty(true);
  };
  const save = async () => {
    if (!selectedId) return;
    setSaving(true);
    try {
      const questionIds = [...draft];
      await api(`/api/admin/trigger-mapping/${encodeURIComponent(selectedId)}`, { method: "PUT", body: JSON.stringify({ questionIds }) });
      setData((current) => ({ ...current, mappings: { ...current.mappings, [selectedId]: questionIds } }));
      setDirty(false);
      onToast("Trigger mapping saved.");
    } catch (error) { onError(error.message); }
    finally { setSaving(false); }
  };
  const addQuestion = async (event) => {
    event.preventDefault();
    if (!newQuestion.trim()) return;
    try {
      const question = await api("/api/admin/questions", { method: "POST", body: JSON.stringify({ text: newQuestion.trim() }) });
      setData((current) => ({ ...current, questions: current.questions.some((item) => item.id === question.id) ? current.questions : [...current.questions, question] }));
      setNewQuestion("");
      toggle(question.id, true);
      onToast("Question created. Save the mapping to publish the connection.");
    } catch (error) { onError(error.message); }
  };

  const selectedTeam = data.teams.find((team) => team.id === selectedId);
  const teams = data.teams.filter((team) => `${team.name} ${team.id}`.toLowerCase().includes(teamSearch.toLowerCase()));
  const filteredQuestions = useMemo(() => {
    const normalized = search.trim().toLowerCase();
    const matching = normalized ? data.questions.filter((question) => question.text.toLowerCase().includes(normalized)) : data.questions;
    return [...matching].sort((a, b) => Number(draft.has(b.id)) - Number(draft.has(a.id)) || a.text.localeCompare(b.text));
  }, [data.questions, draft, search]);
  const visibleQuestions = filteredQuestions.slice(0, 240);

  if (loading) return <div className="admin-loading"><span /><strong>Importing governed team-question mappings…</strong></div>;
  return <section className="admin-trigger-mapping">
    <header><div><span className="admin-kicker">Primary configuration</span><h2>Trigger Mapping</h2><p>Connect governance teams to the concrete questions that activate their review.</p></div><div><small>{data.source ? `Imported from ${data.source}` : "Live PostgreSQL configuration"}</small><button className="admin-primary-action" type="button" disabled={!dirty || saving} onClick={save}><ShellIcon name="check" />{saving ? "Saving…" : "Save mapping"}</button></div></header>
    <div className="admin-matrix-summary"><span><strong>{data.teams.length}</strong> teams</span><span><strong>{data.questions.length}</strong> concrete questions</span><span><strong>{Object.values(data.mappings).reduce((total, values) => total + values.length, 0)}</strong> saved connections</span><span><strong>{draft.size}</strong> selected for {selectedTeam?.name || "team"}</span></div>
    <div className="admin-mapping-surface" ref={surfaceRef}>
      <MappingLines surfaceRef={surfaceRef} teamRef={selectedTeamRef} questionRefs={questionRefs} mappedIds={draft} refreshKey={`${selectedId}-${search}-${visibleQuestions.length}`} />
      <aside className="admin-matrix-column admin-matrix-teams">
        <header><div><strong>Teams</strong><small>Drag or select a team</small></div><label><ShellIcon name="search" /><input value={teamSearch} onChange={(event) => setTeamSearch(event.target.value)} placeholder="Find team" /></label></header>
        <div className="admin-matrix-scroll" tabIndex="0" role="region" aria-label="Governance teams">{teams.map((team) => <button type="button" draggable key={team.id} ref={team.id === selectedId ? selectedTeamRef : null} className={team.id === selectedId ? "active" : ""} onClick={() => chooseTeam(team.id)} onDragStart={() => chooseTeam(team.id)}>
          <span><ShellIcon name="team" /></span><div><strong>{team.name}</strong><small>{(data.mappings[team.id] || []).length} mapped questions</small></div><b>{team.id === selectedId ? draft.size : (data.mappings[team.id] || []).length}</b>
        </button>)}</div>
      </aside>
      <div className="admin-matrix-gutter"><span>Connections</span></div>
      <article className="admin-matrix-column admin-matrix-questions">
        <header><div><strong>Concrete questions</strong><small>Click a question to draw or remove its connection</small></div><label><ShellIcon name="search" /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search 1,500+ questions" /></label></header>
        <form className="admin-inline-question" onSubmit={addQuestion}><input minLength="3" value={newQuestion} onChange={(event) => setNewQuestion(event.target.value)} placeholder="Add a new concrete question…" /><button disabled={!newQuestion.trim()}><ShellIcon name="plus" />Add</button></form>
        <div className="admin-question-result-count">Showing {visibleQuestions.length} of {filteredQuestions.length}. Search to reach any question.</div>
        <div className="admin-matrix-scroll admin-question-scroll" tabIndex="0" role="region" aria-label="Scrollable question library">{visibleQuestions.map((question) => <button type="button" key={question.id} ref={(node) => { if (node) questionRefs.current.set(question.id, node); else questionRefs.current.delete(question.id); }} className={draft.has(question.id) ? "mapped" : ""} onClick={() => toggle(question.id)} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); toggle(question.id, true); }}>
          <span>{draft.has(question.id) ? <ShellIcon name="check" /> : <i />}</span><div><strong>{question.text}</strong><small>{question.id}</small></div>
        </button>)}</div>
      </article>
    </div>
  </section>;
}
