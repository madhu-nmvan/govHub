import React, { useEffect, useMemo, useState } from "react";
import { api } from "@/shared/api/taskAdmin";
import { ShellIcon } from "@/shared/ui/ShellIcons";

const ROLE_OPTIONS = [
  ["request-owner", "Request owner"],
  ["expert-reviewer", "Expert reviewer"],
  ["decision-owner", "Decision owner"],
  ["taskforce-lead", "Task Force Lead"],
  ["administrator", "Administrator"],
];

function blankPerson() {
  return { name: "", username: "", password: "", role: "expert-reviewer", active: true, teamIds: [], productManagerTeamIds: [] };
}

function PersonEditor({ person, teams, currentUsername, onClose, onSaved, onError }) {
  const creating = !person;
  const [draft, setDraft] = useState(person ? { ...person, password: "" } : blankPerson());
  const [saving, setSaving] = useState(false);
  const set = (key, value) => setDraft((current) => ({ ...current, [key]: value }));
  const toggleTeam = (teamId) => setDraft((current) => {
    const selected = current.teamIds.includes(teamId);
    return {
      ...current,
      teamIds: selected ? current.teamIds.filter((id) => id !== teamId) : [...current.teamIds, teamId],
      productManagerTeamIds: selected ? current.productManagerTeamIds.filter((id) => id !== teamId) : current.productManagerTeamIds,
    };
  });
  const toggleProductManager = (teamId) => setDraft((current) => ({
    ...current,
    productManagerTeamIds: current.productManagerTeamIds.includes(teamId)
      ? current.productManagerTeamIds.filter((id) => id !== teamId)
      : [...current.productManagerTeamIds, teamId],
  }));
  const submit = async (event) => {
    event.preventDefault();
    setSaving(true);
    try {
      const body = {
        name: draft.name.trim(), username: draft.username.trim(), role: draft.role,
        teamIds: draft.teamIds, productManagerTeamIds: draft.productManagerTeamIds,
        ...(creating ? { password: draft.password } : { password: draft.password || null, active: draft.active }),
      };
      const saved = await api(creating ? "/api/admin/users" : `/api/admin/users/${encodeURIComponent(person.username)}`, {
        method: creating ? "POST" : "PUT", body: JSON.stringify(body),
      });
      onSaved(saved, creating);
    } catch (error) {
      onError(error.message);
    } finally {
      setSaving(false);
    }
  };

  return <div className="admin-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <form className="admin-modal admin-person-editor" onSubmit={submit}>
      <header><div><span className="admin-kicker">People directory</span><h3>{creating ? "Add person" : `Edit ${person.name}`}</h3></div><button type="button" onClick={onClose} aria-label="Close"><ShellIcon name="x" /></button></header>
      <div className="admin-form-grid">
        <label><span>Name</span><input required minLength="2" value={draft.name} onChange={(event) => set("name", event.target.value)} /></label>
        <label><span>Username</span><input required minLength="3" disabled={!creating} value={draft.username} onChange={(event) => set("username", event.target.value)} /></label>
        <label><span>{creating ? "Password" : "New password (optional)"}</span><input required={creating} minLength="3" type="password" value={draft.password} onChange={(event) => set("password", event.target.value)} /></label>
        <label><span>GovHub role</span><select value={draft.role} onChange={(event) => set("role", event.target.value)}>{ROLE_OPTIONS.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
      </div>
      <section className="admin-team-assignment-editor">
        <header><div><strong>Team assignments</strong><small>Select membership, then mark product-manager ownership where applicable.</small></div><b>{draft.teamIds.length} selected</b></header>
        <div>{teams.map((team) => {
          const assigned = draft.teamIds.includes(team.id);
          const productManager = draft.productManagerTeamIds.includes(team.id);
          return <article key={team.id} className={productManager ? "product-manager" : ""}>
            <label><input type="checkbox" checked={assigned} onChange={() => toggleTeam(team.id)} /><span><strong>{team.name}</strong><small>{team.id}</small></span></label>
            <label className="admin-pm-toggle"><input type="checkbox" disabled={!assigned} checked={productManager} onChange={() => toggleProductManager(team.id)} /><span>Product manager</span></label>
          </article>;
        })}</div>
      </section>
      {!creating && <label className="admin-active-toggle"><input type="checkbox" checked={draft.active} disabled={person.username === currentUsername} onChange={(event) => set("active", event.target.checked)} /><span><strong>Active account</strong><small>{person.username === currentUsername ? "Your signed-in account cannot be deactivated." : "Turn off to move this person into Deactivated."}</small></span></label>}
      <footer><button type="button" onClick={onClose}>Cancel</button><button className="primary" disabled={saving}>{saving ? "Saving…" : creating ? "Add person" : "Save person"}</button></footer>
    </form>
  </div>;
}

const PEOPLE_PER_PAGE = 32;

function PersonGrid({ people, teamNames, onEdit, empty }) {
  if (!people.length) return <div className="admin-compact-empty"><ShellIcon name="user" /><span>{empty}</span></div>;
  return <div className="admin-person-grid">{people.map((person) => {
    const assignedTeams = person.teamIds.map((id) => teamNames[id] || id);
    const shownTeams = assignedTeams.slice(0, 2);
    return <button className="admin-person-card" type="button" key={person.userId} onClick={() => onEdit(person)}>
      <span className="admin-person-card-top">
        <i>{person.initials}</i>
        <span><strong>{person.name}</strong><small>@{person.username}</small></span>
        <ShellIcon name="chevron" />
      </span>
      <span className="admin-person-card-meta">
        <em className="admin-role-pill">{person.roleLabel}</em>
        <small>{assignedTeams.length} {assignedTeams.length === 1 ? "team" : "teams"}</small>
        {person.productManagerTeamIds.length ? <b>PM · {person.productManagerTeamIds.length}</b> : null}
      </span>
      <span className="admin-person-team-chips">
        {shownTeams.length ? shownTeams.map((name) => <small key={name}>{name}</small>) : <small className="unassigned">Unassigned</small>}
        {assignedTeams.length > shownTeams.length ? <small className="more">+{assignedTeams.length - shownTeams.length}</small> : null}
      </span>
    </button>;
  })}</div>;
}

export default function AdminPeople({ users, teams, currentUsername, onUsersChange, onToast, onError }) {
  const [editing, setEditing] = useState(undefined);
  const [query, setQuery] = useState("");
  const [teamFilter, setTeamFilter] = useState("all");
  const [roleFilter, setRoleFilter] = useState("all");
  const [page, setPage] = useState(1);
  const teamNames = useMemo(() => Object.fromEntries(teams.map((team) => [team.id, team.name])), [teams]);
  const active = useMemo(() => users.filter((person) => person.active !== false).sort((left, right) => left.name.localeCompare(right.name)), [users]);
  const deactivated = useMemo(() => users.filter((person) => person.active === false).sort((left, right) => left.name.localeCompare(right.name)), [users]);
  const filtered = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    return active.filter((person) => {
      const matchesTeam = teamFilter === "all" || person.teamIds.includes(teamFilter);
      const matchesRole = roleFilter === "all" || person.role === roleFilter;
      const searchable = [person.name, person.username, person.roleLabel, ...person.teamIds.map((id) => teamNames[id] || id)].join(" ").toLowerCase();
      return matchesTeam && matchesRole && (!normalized || searchable.includes(normalized));
    });
  }, [active, query, roleFilter, teamFilter, teamNames]);
  const pageCount = Math.max(1, Math.ceil(filtered.length / PEOPLE_PER_PAGE));
  const visible = filtered.slice((page - 1) * PEOPLE_PER_PAGE, page * PEOPLE_PER_PAGE);
  const assignedCount = active.filter((person) => person.teamIds.length).length;
  const productManagerCount = active.filter((person) => person.productManagerTeamIds.length).length;
  useEffect(() => setPage(1), [query, roleFilter, teamFilter]);
  useEffect(() => setPage((current) => Math.min(current, pageCount)), [pageCount]);
  const saved = (person, creating) => {
    onUsersChange((current) => creating ? [...current, person] : current.map((item) => item.username === person.username ? person : item));
    onToast(creating ? "Person added and assignments saved." : "Person and assignments updated.");
    setEditing(undefined);
  };
  const clearFilters = () => { setQuery(""); setTeamFilter("all"); setRoleFilter("all"); };
  return <section className="admin-directory admin-people-directory">
    <header><div><span className="admin-kicker">Database user directory</span><h2>People &amp; Roles</h2><p>Add people, edit their role, assign teams, and manage product-manager ownership.</p></div><button className="admin-primary-action" type="button" onClick={() => setEditing(null)}><ShellIcon name="plus" />Add person</button></header>
    <div className="admin-people-stats"><span><strong>{active.length}</strong><small>Active people</small></span><span><strong>{assignedCount}</strong><small>Assigned to teams</small></span><span><strong>{productManagerCount}</strong><small>Product managers</small></span></div>
    <div className="admin-people-toolbar">
      <label className="admin-people-search"><ShellIcon name="search" /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search people, usernames, or teams" /></label>
      <label><span>Team</span><select value={teamFilter} onChange={(event) => setTeamFilter(event.target.value)}><option value="all">All teams</option>{teams.map((team) => <option value={team.id} key={team.id}>{team.name}</option>)}</select></label>
      <label><span>Role</span><select value={roleFilter} onChange={(event) => setRoleFilter(event.target.value)}><option value="all">All roles</option>{ROLE_OPTIONS.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
      {(query || teamFilter !== "all" || roleFilter !== "all") && <button type="button" onClick={clearFilters}>Clear</button>}
    </div>
    <div className="admin-directory-section-heading"><div><strong>{filtered.length} {filtered.length === 1 ? "person" : "people"}</strong><small>Card view · select a person to edit assignments.</small></div><b>{page}/{pageCount}</b></div>
    <PersonGrid people={visible} teamNames={teamNames} onEdit={setEditing} empty="No people match these filters" />
    {pageCount > 1 && <nav className="admin-people-pagination" aria-label="People directory pages"><button type="button" disabled={page === 1} onClick={() => setPage((current) => current - 1)}><ShellIcon name="arrow" />Previous</button><span>Page <strong>{page}</strong> of {pageCount}</span><button type="button" disabled={page === pageCount} onClick={() => setPage((current) => current + 1)}>Next<ShellIcon name="arrow" /></button></nav>}
    <details className="admin-deactivated-section">
      <summary><span><ShellIcon name="pause" /><strong>Deactivated</strong><small>Accounts that can no longer sign in</small></span><b>{deactivated.length}</b><ShellIcon name="chevron" /></summary>
      <PersonGrid people={deactivated} teamNames={teamNames} onEdit={setEditing} empty="No deactivated people" />
    </details>
    {editing !== undefined && <PersonEditor person={editing} teams={teams} currentUsername={currentUsername} onClose={() => setEditing(undefined)} onSaved={saved} onError={onError} />}
  </section>;
}
