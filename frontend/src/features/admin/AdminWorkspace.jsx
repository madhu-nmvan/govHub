import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AppShell } from "@/shared/layout/AppShell";
import { RoleIdentity, RoleSidebar } from "@/shared/layout/RoleSidebar";
import { IconChart, IconCrosshair, IconGrid, IconHome, IconUsers } from "@/shared/ui/icons";
import { api } from "@/shared/api/taskAdmin";
import AdminPeople from "@/features/admin/AdminPeople";
import AdminPolicies from "@/features/admin/AdminPolicies";
import AdminTriggerMapping from "@/features/admin/AdminTriggerMapping";
import GovAI from "@/features/assistant/GovAI";
import ShellIcons, { ShellIcon } from "@/shared/ui/ShellIcons";
import "@/features/admin/admin-workspace.css";

function put(path, body) {
  return api(path, { method: "PUT", body: JSON.stringify(body) });
}

function slaUnitLabel(unit, compact = false) {
  if (unit === "CALENDAR_DAYS") return compact ? "Calendar SLA" : "calendar days";
  return compact ? "Business SLA" : "business days";
}

function slaValueLabel(team) {
  return team.defaultSlaDays == null ? "TBD" : `${team.defaultSlaDays} ${slaUnitLabel(team.slaUnit)}`;
}

function TeamCard({ team, onSelect }) {
  return <button className="admin-team-card" type="button" onClick={onSelect}>
    <span className="admin-team-card-icon"><ShellIcon name="team" /></span>
    <span className="admin-team-card-copy"><strong>{team.name}</strong><small>{team.id}</small></span>
    <span className="admin-team-card-stats"><span><b>{team.memberCount}</b><small>People</small></span><span><b>{team.questionCount}</b><small>Questions</small></span><span><b>{team.defaultSlaDays ?? "TBD"}</b><small>{team.defaultSlaDays == null ? "SLA" : slaUnitLabel(team.slaUnit, true)}</small></span></span>
    <ShellIcon name="chevron" className="admin-team-card-arrow" />
  </button>;
}

function TeamMenu({ team, onOpen }) {
  const items = [
    { id: "people", icon: "user", label: "People", value: team.memberCount, detail: team.productManager ? `Product manager: ${team.productManager.name}` : "Assign members and a product manager" },
    { id: "questions", icon: "review", label: "Questionnaire", value: `Version ${team.currentQuestionVersion}`, detail: `${team.questionCount} current questions with history` },
    { id: "sla", icon: "clock", label: "Team SLAs", value: slaValueLabel(team), detail: "Default plus Low, Medium, and High tiers" },
    { id: "policies", icon: "link", label: "Policies", value: team.policyCount, detail: "Linked and embedded team references" },
  ];
  return <div className="admin-team-menu">{items.map((item) => <button type="button" key={item.id} onClick={() => onOpen(item.id)}><span><ShellIcon name={item.icon} /></span><strong>{item.label}</strong><b>{item.value}</b><small>{item.detail}</small><ShellIcon name="chevron" /></button>)}</div>;
}

function TeamPeople({ team, users, busy, onBack, onSave }) {
  const [editing, setEditing] = useState(false);
  const [members, setMembers] = useState(team.members.map((person) => person.username));
  const [productManager, setProductManager] = useState(team.productManager?.username || "");
  useEffect(() => { setMembers(team.members.map((person) => person.username)); setProductManager(team.productManager?.username || ""); setEditing(false); }, [team.id, team.members, team.productManager]);
  const toggle = (username) => setMembers((current) => current.includes(username) ? current.filter((item) => item !== username) : [...current, username]);
  return <section className="admin-detail-section">
    <header className="admin-subview-header"><button type="button" onClick={onBack} aria-label="Back to team menu"><ShellIcon name="arrow" /></button><div><span>Team configuration</span><h3>People</h3><small className="admin-subtitle">Product manager: {team.productManager?.name || "Not assigned"}</small></div><strong>{team.members.length} {team.members.length === 1 ? "person" : "people"}</strong></header>
    {editing ? <div className="admin-team-member-editor">{users.filter((person) => person.active !== false).map((person) => {
      const selected = members.includes(person.username);
      return <article key={person.username} className={productManager === person.username ? "product-manager" : ""}><label><input type="checkbox" checked={selected} onChange={() => { toggle(person.username); if (selected && productManager === person.username) setProductManager(""); }} /><span className="admin-person"><i>{person.initials}</i><span><strong>{person.name}</strong><small>@{person.username} · {person.roleLabel}</small></span></span></label><label className="admin-pm-radio"><input type="radio" name="product-manager" disabled={!selected} checked={productManager === person.username} onChange={() => setProductManager(person.username)} />Product manager</label></article>;
    })}</div> : team.members.length ? <div className="admin-people-list">{team.members.map((person) => <article className={person.isProductManager ? "product-manager" : ""} key={person.userId}><span>{person.initials}</span><div><strong>{person.name}</strong><small>@{person.username}</small></div><em>{person.isProductManager ? "Product manager" : person.roleLabel}</em></article>)}</div> : <div className="admin-empty-state"><ShellIcon name="user" /><strong>No people assigned</strong><p>Use Manage people to assign members and select a product manager.</p></div>}
    <footer className="admin-form-actions admin-team-people-footer"><span><strong>{team.members.length}</strong> people assigned</span>{editing ? <><button type="button" onClick={() => setEditing(false)}>Cancel</button><button className="primary" type="button" disabled={busy} onClick={async () => { if (await onSave(members, productManager || null)) setEditing(false); }}>{busy ? "Saving…" : "Save people"}</button></> : <button className="primary" type="button" onClick={() => setEditing(true)}><ShellIcon name="settings" />Manage people</button>}</footer>
  </section>;
}

function TeamQuestions({ team, busy, onBack, onSave }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(team.questions);
  const [viewVersion, setViewVersion] = useState("current");
  const [error, setError] = useState("");
  useEffect(() => { setDraft(team.questions); setEditing(false); setViewVersion("current"); setError(""); }, [team.id, team.questions]);
  const selectedVersion = viewVersion === "current" ? null : team.questionVersions.find((item) => String(item.version) === String(viewVersion));
  const shown = selectedVersion?.questions || draft;
  const update = (index, text) => setDraft((current) => current.map((question, questionIndex) => questionIndex === index ? { ...question, text } : question));
  const remove = (index) => setDraft((current) => current.filter((_, questionIndex) => questionIndex !== index));
  const save = async () => {
    if (draft.some((question) => question.text.trim().length < 3)) { setError("Each question needs at least 3 characters."); return; }
    if (await onSave(draft.map((question) => ({ id: question.id || null, text: question.text.trim() })))) setEditing(false);
  };
  return <form className="admin-detail-section admin-question-form" onSubmit={(event) => { event.preventDefault(); save(); }}>
    <header className="admin-subview-header"><button type="button" onClick={onBack} aria-label="Back to team menu"><ShellIcon name="arrow" /></button><div><span>Team questionnaire</span><h3>Questions</h3><small className="admin-subtitle">Every save publishes a new immutable version.</small></div><label className="admin-version-picker"><span>View</span><select value={viewVersion} onChange={(event) => { setViewVersion(event.target.value); setEditing(false); }}><option value="current">Current · v{team.currentQuestionVersion}</option>{team.questionVersions.map((version) => <option value={version.version} key={version.version}>Version {version.version}</option>)}</select></label></header>
    {selectedVersion && <div className="admin-history-banner"><ShellIcon name="audit" /><span><strong>Viewing version {selectedVersion.version}</strong><small>Read-only snapshot · {selectedVersion.createdAt ? new Date(selectedVersion.createdAt).toLocaleString() : "historical baseline"}</small></span><button type="button" onClick={() => setViewVersion("current")}>Return to current</button></div>}
    <div className="admin-question-list">{shown.map((question, index) => <label key={`${question.id || "new"}-${index}`}><span>{String(index + 1).padStart(2, "0")}</span><textarea rows="2" value={question.text} readOnly={!editing || Boolean(selectedVersion)} aria-label={`Question ${index + 1}`} onChange={(event) => update(index, event.target.value)} />{editing && !selectedVersion && <button type="button" onClick={() => remove(index)} aria-label={`Delete question ${index + 1}`}><ShellIcon name="x" /></button>}</label>)}</div>
    {error && <p className="admin-form-error" role="alert">{error}</p>}
    {!selectedVersion && <footer className="admin-form-actions"><button type="button" onClick={() => { setEditing(true); setDraft((current) => [...current, { id: "", text: "" }]); }}><ShellIcon name="plus" />Add question</button>{!editing ? <button className="primary" type="button" onClick={() => setEditing(true)}><ShellIcon name="settings" />Edit current</button> : <><button type="button" onClick={() => { setDraft(team.questions); setEditing(false); }}>Cancel</button><button className="primary" disabled={busy}>{busy ? "Publishing…" : "Publish new version"}</button></>}</footer>}
  </form>;
}

function TeamSla({ team, busy, onBack, onSave }) {
  const valuesFrom = (value) => ({ defaultDays: value.defaultSlaDays ?? "", low: value.tieredSlaDays.LOW ?? "", medium: value.tieredSlaDays.MEDIUM ?? "", high: value.tieredSlaDays.HIGH ?? "", slaUnit: value.slaUnit || "BUSINESS_DAYS" });
  const [draft, setDraft] = useState(valuesFrom(team));
  const [error, setError] = useState("");
  useEffect(() => { setDraft(valuesFrom(team)); setError(""); }, [team]);
  const set = (key, value) => setDraft((current) => ({ ...current, [key]: value }));
  const setTier = (key, rawValue) => {
    if (rawValue === "") { set(key, rawValue); return; }
    const value = Number(rawValue);
    setDraft((current) => {
      const next = { ...current, [key]: rawValue };
      if (key === "low") {
        next.medium = String(Math.max(value, Number(current.medium) || value));
        next.high = String(Math.max(Number(next.medium), Number(current.high) || value));
      } else if (key === "medium") {
        next.low = String(Math.min(Number(current.low) || value, value));
        next.high = String(Math.max(value, Number(current.high) || value));
      } else if (key === "high") {
        next.medium = String(Math.min(Number(current.medium) || value, value));
        next.low = String(Math.min(Number(current.low) || value, Number(next.medium)));
      }
      return next;
    });
    setError("");
  };
  const submit = async (event) => {
    event.preventDefault();
    const values = { defaultDays: Number(draft.defaultDays), low: Number(draft.low), medium: Number(draft.medium), high: Number(draft.high), slaUnit: draft.slaUnit };
    if (![values.defaultDays, values.low, values.medium, values.high].every((value) => Number.isInteger(value) && value >= 1 && value <= 365)) {
      setError("Enter a value from 1 to 365 for the default and every complexity tier.");
      return;
    }
    if (!(values.low <= values.medium && values.medium <= values.high)) {
      setError("Low must be less than or equal to Medium, and Medium must be less than or equal to High.");
      return;
    }
    const result = await onSave(values);
    if (!result.ok) setError(result.error || "The SLA configuration could not be saved.");
  };
  return <form className="admin-detail-section admin-tiered-sla" onSubmit={submit}>
    <header className="admin-subview-header"><button type="button" onClick={onBack} aria-label="Back to team menu"><ShellIcon name="arrow" /></button><div><span>Team configuration</span><h3>Service-level agreements</h3><small className="admin-subtitle">{team.slaStatus === "TBD" ? "Workbook SLA is TBD; set the working default and complexity clocks here." : `${slaUnitLabel(team.slaUnit)} · default plus complexity clocks.`}</small></div><label className="admin-sla-unit-picker"><span>Measured in</span><select value={draft.slaUnit} onChange={(event) => set("slaUnit", event.target.value)}><option value="BUSINESS_DAYS">Business days</option><option value="CALENDAR_DAYS">Calendar days</option></select></label></header>
    <div className="admin-sla-grid"><label className="default"><span><ShellIcon name="clock" /></span><small>Default team SLA</small><input type="number" min="1" max="365" required value={draft.defaultDays} onChange={(event) => { set("defaultDays", event.target.value); setError(""); }} /><em>{slaUnitLabel(draft.slaUnit)}</em></label>{[["low", "Low complexity"], ["medium", "Medium complexity"], ["high", "High complexity"]].map(([key, label]) => <label key={key}><span className={`admin-tier-dot ${key}`} /><small>{label}</small><input type="number" min="1" max="365" required value={draft[key]} onChange={(event) => setTier(key, event.target.value)} /><em>{slaUnitLabel(draft.slaUnit)}</em></label>)}</div>
    {error && <p className="admin-form-error admin-sla-error" role="alert">{error}</p>}
    <footer className="admin-form-actions"><span className="admin-sla-rule">Low ≤ Medium ≤ High · linked automatically</span><button className="primary" disabled={busy}>{busy ? "Saving…" : "Save SLA configuration"}</button></footer>
  </form>;
}

function TeamDetail({ team, users, subview, busy, onSubview, onSaveQuestions, onSaveSla, onSaveMembers, onToast, onError }) {
  if (!team) return <div className="admin-detail-loading"><span /><strong>Loading team configuration…</strong></div>;
  if (subview === "people") return <TeamPeople team={team} users={users} busy={busy} onBack={() => onSubview("menu")} onSave={onSaveMembers} />;
  if (subview === "questions") return <TeamQuestions team={team} busy={busy} onBack={() => onSubview("menu")} onSave={onSaveQuestions} />;
  if (subview === "sla") return <TeamSla team={team} busy={busy} onBack={() => onSubview("menu")} onSave={onSaveSla} />;
  if (subview === "policies") return <AdminPolicies team={team} onBack={() => onSubview("menu")} onToast={onToast} onError={onError} />;
  return <section className="admin-detail-section"><header className="admin-team-detail-heading"><span>Governance team</span><h2>{team.name}</h2><p>Manage membership, questionnaire versions, and SLA clocks.</p></header><TeamMenu team={team} onOpen={onSubview} /></section>;
}


function AddTeamDialog({ busy, error, onClose, onSubmit }) {
  const [name, setName] = useState("");
  const [defaultDays, setDefaultDays] = useState("");
  const [slaUnit, setSlaUnit] = useState("BUSINESS_DAYS");
  return <div className="admin-modal-backdrop" role="presentation">
    <form className="admin-modal admin-team-create" role="dialog" aria-modal="true" aria-labelledby="add-team-title" onSubmit={(event) => { event.preventDefault(); onSubmit({ name, defaultDays: Number(defaultDays), slaUnit }); }}>
      <header><div><span className="admin-kicker">Team configuration</span><h3 id="add-team-title">Add governance team</h3><p>The team ID is generated automatically from the name.</p></div><button type="button" onClick={onClose} aria-label="Close"><ShellIcon name="x" /></button></header>
      <div className="admin-team-create-fields">
        <label className="wide"><span>Team name</span><input autoFocus required minLength="2" maxLength="160" value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. Clinical Data Governance" /></label>
        <label><span>Default SLA</span><input required type="number" min="1" max="365" value={defaultDays} onChange={(event) => setDefaultDays(event.target.value)} placeholder="30" /></label>
        <label><span>Measured in</span><select value={slaUnit} onChange={(event) => setSlaUnit(event.target.value)}><option value="BUSINESS_DAYS">Business days</option><option value="CALENDAR_DAYS">Calendar days</option></select></label>
        <p className="wide">Low, Medium, and High complexity clocks start at the default value and can be adjusted from the new team’s SLA page.</p>
        {error && <div className="admin-form-error wide" role="alert">{error}</div>}
      </div>
      <footer><button type="button" onClick={onClose}>Cancel</button><button className="primary" disabled={busy}>{busy ? "Adding…" : "Add team"}</button></footer>
    </form>
  </div>;
}

export default function AdminWorkspace({ user, onLogout, showToast, toast = "" }) {
  const [searchParams] = useSearchParams();
  const requestedSection = searchParams.get("section");
  const section = ["teams", "people", "trigger-mapping"].includes(requestedSection) ? requestedSection : "teams";
  const view = section === "trigger-mapping" ? "matrix" : section === "people" ? "people" : "overview";
  const [teams, setTeams] = useState([]);
  const [users, setUsers] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [team, setTeam] = useState(null);
  const [subview, setSubview] = useState("menu");
  const [loading, setLoading] = useState(true);
  const [teamLoading, setTeamLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [addingTeam, setAddingTeam] = useState(false);
  const [creatingTeam, setCreatingTeam] = useState(false);
  const [createTeamError, setCreateTeamError] = useState("");
  const [error, setError] = useState("");
  const [loadVersion, setLoadVersion] = useState(0);
  const reportError = useCallback((message) => setError(message), []);
  const reportToast = useCallback((message) => showToast?.(message), [showToast]);

  useEffect(() => { document.title = "GovHub Administration"; document.documentElement.dataset.govhubWorkspace = "admin"; return () => { delete document.documentElement.dataset.govhubWorkspace; }; }, []);
  useEffect(() => {
    let cancelled = false; setLoading(true); setError("");
    Promise.allSettled([api("/api/admin/teams"), api("/api/admin/users")]).then(([teamResult, userResult]) => {
      if (cancelled) return;
      const failures = [];
      if (teamResult.status === "fulfilled") setTeams(teamResult.value.items); else failures.push(teamResult.reason?.message || "teams failed");
      if (userResult.status === "fulfilled") setUsers(userResult.value.items); else failures.push(userResult.reason?.message || "people failed");
      if (failures.length) setError(`Some administration data could not be loaded (${failures.join("; ")}).`);
    }).finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [loadVersion]);
  useEffect(() => {
    if (!selectedId) { setTeam(null); return undefined; }
    let cancelled = false; setTeamLoading(true); setTeam(null); setError("");
    api(`/api/admin/teams/${encodeURIComponent(selectedId)}`).then((result) => { if (!cancelled) setTeam(result); }).catch((value) => { if (!cancelled) setError(value.message); }).finally(() => { if (!cancelled) setTeamLoading(false); });
    return () => { cancelled = true; };
  }, [selectedId, loadVersion]);

  useEffect(() => {
    setSelectedId(null);
    setSubview("menu");
  }, [section]);

  const selectTeam = (id) => { setSelectedId(id); setSubview("menu"); };
  const updateTeam = useCallback((updated) => { setTeam(updated); setTeams((current) => current.map((item) => item.id === updated.id ? { ...item, ...updated, members: undefined, questions: undefined, questionVersions: undefined } : item)); }, []);
  // The governance team is notified server-to-server, from inside
  // update_admin_team_questions (task_admin_backend/service.py) via
  // governance_team_notify.py — not from here. A prior version fetched
  // straight from the browser and never once worked: the relay blocks
  // /admin/* from this passthrough by design, and the id scheme did not
  // match the engine's either. Both are fixed by making the call
  // server-to-server, where the id can be translated first.
  const saveQuestions = async (questions) => { setSaving(true); setError(""); try { const updated = await put(`/api/admin/teams/${encodeURIComponent(team.id)}/questions`, { questions }); updateTeam(updated);
      reportToast(`Questionnaire version ${updated.currentQuestionVersion} published.`); return true; } catch (value) { setError(value.message); return false; } finally { setSaving(false); } };
  const saveSla = async (values) => { setSaving(true); try { const updated = await put(`/api/admin/teams/${encodeURIComponent(team.id)}/tiered-sla`, values); updateTeam(updated); reportToast("Default and tiered SLAs saved."); return { ok: true }; } catch (value) { return { ok: false, error: value.message }; } finally { setSaving(false); } };
  const saveMembers = async (usernames, productManagerUsername) => { setSaving(true); setError(""); try { const updated = await put(`/api/admin/teams/${encodeURIComponent(team.id)}/members`, { usernames, productManagerUsername }); updateTeam(updated); setUsers((current) => current.map((person) => ({ ...person, teamIds: usernames.includes(person.username) ? [...new Set([...person.teamIds, team.id])] : person.teamIds.filter((id) => id !== team.id), productManagerTeamIds: person.username === productManagerUsername ? [...new Set([...person.productManagerTeamIds, team.id])] : person.productManagerTeamIds.filter((id) => id !== team.id) }))); reportToast("Team people and product manager saved."); return true; } catch (value) { setError(value.message); return false; } finally { setSaving(false); } };
  const createTeam = async (values) => { setCreatingTeam(true); setCreateTeamError(""); try { const created = await api("/api/admin/teams", { method: "POST", body: JSON.stringify(values) }); setTeams((current) => [...current, created].sort((left, right) => left.name.localeCompare(right.name))); setAddingTeam(false); selectTeam(created.id); reportToast(`${created.name} added.`); } catch (value) { setCreateTeamError(value.message); } finally { setCreatingTeam(false); } };
  const selectedSummary = useMemo(() => teams.find((item) => item.id === selectedId), [selectedId, teams]);

  const content = () => {
    if (loading) return <div className="admin-loading"><span /><strong>Loading administration data from PostgreSQL…</strong></div>;
    if (view === "people") return <AdminPeople users={users} teams={teams} currentUsername={user.username} onUsersChange={setUsers} onToast={reportToast} onError={reportError} />;
    if (view === "matrix") return <AdminTriggerMapping onToast={reportToast} onError={reportError} />;
    if (!selectedId) return <section className="admin-team-overview"><header><span className="admin-kicker">Team configuration</span><h2>Governance teams</h2><p>Select a team to manage people, questionnaire versions, and tiered SLAs.</p></header><div className="admin-team-grid"><button className="admin-add-team-card" type="button" onClick={() => { setCreateTeamError(""); setAddingTeam(true); }}><span><ShellIcon name="plus" /></span><strong>Add team</strong><small>Create a governance team and configure its people, questions, and SLA.</small></button>{teams.map((item) => <TeamCard key={item.id} team={item} onSelect={() => selectTeam(item.id)} />)}</div></section>;
    return <section className="admin-team-workbench"><aside className="admin-team-list-pane"><header><button type="button" onClick={() => setSelectedId(null)}><ShellIcon name="arrow" />All teams</button><strong>Governance teams</strong><small>{teams.length} configured</small></header><div>{teams.map((item) => <button type="button" key={item.id} className={item.id === selectedId ? "active" : ""} onClick={() => selectTeam(item.id)}><span><strong>{item.name}</strong><small>{item.questionCount} questions · {slaValueLabel(item)}</small></span><ShellIcon name="chevron" /></button>)}</div></aside><article className="admin-team-detail-pane" aria-busy={teamLoading}>{teamLoading || !team || team.id !== selectedSummary?.id ? <div className="admin-detail-loading"><span /><strong>Loading {selectedSummary?.name || "team"}…</strong></div> : <TeamDetail team={team} users={users} subview={subview} busy={saving} onSubview={setSubview} onSaveQuestions={saveQuestions} onSaveSla={saveSla} onSaveMembers={saveMembers} onToast={reportToast} onError={reportError} />}</article></section>;
  };

  return <>
    <AppShell
      showHeader={false}
      crumb="Administration"
      homePath="/home"
      sidebar={<RoleSidebar
        ariaLabel="Administrator navigation"
        active={section}
        sections={[
          { key: "overview", title: "Overview", items: [
            { key: "home", label: "Command center", icon: <IconHome />, href: "/home" },
          ] },
          { key: "administration", title: "Administration", items: [
            { key: "teams", label: "Teams", icon: <IconGrid />, href: "/admin/?section=teams", count: teams.length },
            { key: "people", label: "People", icon: <IconUsers />, href: "/admin/?section=people", count: users.length },
            { key: "trigger-mapping", label: "Trigger mapping", icon: <IconCrosshair />, href: "/admin/?section=trigger-mapping" },
          ] },
          { key: "insights", title: "Insights", items: [
            { key: "reporting", label: "Reporting", icon: <IconChart />, href: "/home#reporting" },
          ] },
        ]}
      />}
      identity={<RoleIdentity name={user.name} initials={user.initials} roleLabel={user.roleLabel} onLogout={onLogout} />}
    >
      <div className="admin-app admin-app-embedded">
        <ShellIcons />
        <main className="admin-workspace">
          <header className="admin-topbar"><div><span>GovHub</span><h1>Administration</h1></div></header>
          <div className="admin-scroll">{error && <div className="admin-error" role="alert"><ShellIcon name="alert" /><span>{error}</span><div className="admin-error-actions"><button className="admin-error-retry" type="button" onClick={() => setLoadVersion((current) => current + 1)}>Retry</button><button className="admin-error-dismiss" type="button" onClick={() => setError("")} aria-label="Dismiss">×</button></div></div>}{content()}</div>
        </main>
        {toast && <div className="admin-toast" role="status"><ShellIcon name="check" />{toast}</div>}
      </div>
    </AppShell>
    {addingTeam && <AddTeamDialog busy={creatingTeam} error={createTeamError} onClose={() => { if (!creatingTeam) setAddingTeam(false); }} onSubmit={createTeam} />}
    <GovAI user={user} location="administration workspace" />
  </>;
}
