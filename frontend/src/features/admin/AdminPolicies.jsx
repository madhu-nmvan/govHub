import React, { useEffect, useState } from "react";
import { api } from "@/shared/api/taskAdmin";
import { ShellIcon } from "@/shared/ui/ShellIcons";

export default function AdminPolicies({ team, onBack, onToast, onError }) {
  const [policies, setPolicies] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [draft, setDraft] = useState({ title: "", url: "" });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api(`/api/admin/teams/${encodeURIComponent(team.id)}/policies`).then((result) => {
      if (cancelled) return;
      setPolicies(result.items);
      if (result.items.length) setSelectedId(result.items[0].id);
    }).catch((error) => onError(error.message)).finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [onError, team.id]);

  const selected = policies.find((item) => item.id === selectedId);
  const save = async (event) => {
    event.preventDefault();
    setSaving(true);
    try {
      const saved = await api(`/api/admin/teams/${encodeURIComponent(team.id)}/policies`, { method: "POST", body: JSON.stringify(draft) });
      setPolicies((current) => [...current, saved]);
      setSelectedId(saved.id);
      setDraft({ title: "", url: "" });
      onToast("Policy link added.");
    } catch (error) { onError(error.message); }
    finally { setSaving(false); }
  };
  const remove = async (policy) => {
    try {
      await api(`/api/admin/teams/${encodeURIComponent(team.id)}/policies/${encodeURIComponent(policy.id)}`, { method: "DELETE" });
      setPolicies((current) => current.filter((item) => item.id !== policy.id));
      setSelectedId((current) => current === policy.id ? null : current);
      onToast("Policy removed.");
    } catch (error) { onError(error.message); }
  };

  return <section className="admin-detail-section admin-policies admin-team-policies">
    <header className="admin-subview-header"><button type="button" onClick={onBack} aria-label="Back to team menu"><ShellIcon name="arrow" /></button><div><span>Team configuration</span><h3>Policies</h3><small className="admin-subtitle">Links and embedded references for {team.name}.</small></div><strong>{policies.length} {policies.length === 1 ? "policy" : "policies"}</strong></header>
    <form className="admin-policy-add" onSubmit={save}>
      <label><span>Policy name</span><input required minLength="2" value={draft.title} onChange={(event) => setDraft((current) => ({ ...current, title: event.target.value }))} placeholder="Enterprise AI policy" /></label>
      <label><span>Secure link</span><input required type="url" value={draft.url} onChange={(event) => setDraft((current) => ({ ...current, url: event.target.value }))} placeholder="https://…" /></label>
      <button className="admin-primary-action" disabled={saving}><ShellIcon name="link" />{saving ? "Adding…" : "Attach link"}</button>
    </form>
    <div className="admin-policy-workbench">
      <aside><header><strong>Policy links</strong><b>{policies.length}</b></header>{loading ? <div className="admin-mini-loading">Loading…</div> : policies.length ? <div>{policies.map((policy) => <article className={policy.id === selectedId ? "active" : ""} key={policy.id}>
        <button type="button" onClick={() => setSelectedId(policy.id)}><ShellIcon name="link" /><span><strong>{policy.title}</strong><small>{policy.url}</small></span></button>
        <button type="button" onClick={() => remove(policy)} aria-label={`Remove ${policy.title}`}><ShellIcon name="x" /></button>
      </article>)}</div> : <div className="admin-compact-empty"><ShellIcon name="link" /><span>No policy links attached yet.</span></div>}</aside>
      <article className="admin-policy-preview">{selected ? <><header><div><strong>{selected.title}</strong><small>{selected.url}</small></div><a href={selected.url} target="_blank" rel="noreferrer">Open externally <ShellIcon name="arrow" /></a></header><iframe title={selected.title} src={selected.url} sandbox="allow-forms allow-scripts allow-popups" referrerPolicy="no-referrer" /></> : <div className="admin-empty-state"><ShellIcon name="link" /><strong>Select a policy</strong><p>The selected link will render here when its source allows embedding.</p></div>}</article>
    </div>
  </section>;
}
