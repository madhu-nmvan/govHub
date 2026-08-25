import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { cn } from "@/shared/lib/format";
import { IconBell, IconCheck } from "@/shared/ui/icons";
import { useMarkRead, useNotifications } from "@/features/review/hooks";

/**
 * The bell, shared by both roles.
 *
 * It is the same component for a reviewer and a submitter on purpose: the
 * events are symmetrical — a team is activated, a clarification is raised, an
 * answer comes back, a decision lands — and the whole point of the demo is
 * watching one request bounce between the two. Two bells that looked
 * different would suggest two systems.
 *
 * In the deployed product this is email or Teams through each team's
 * configured routing model. Here it is the same event, delivered where a
 * demo can show it landing.
 */

const KIND_TONE: Record<string, string> = {
  team_activated: "bl",
  clarification_raised: "am",
  clarification_answered: "bl",
  decision_recorded: "gn",
};

export function NotificationBell() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const { data } = useNotifications();
  const markRead = useMarkRead();

  const unread = data?.unread ?? 0;
  const items = data?.items ?? [];

  return (
    <div className="rv-bell-wrap">
      <button
        className={cn("rv-bell", unread > 0 && "has")}
        onClick={() => setOpen((v) => !v)}
        aria-label={`${unread} unread notifications`}
      >
        <IconBell size={14} />
        {unread > 0 && <span className="rv-bell-dot">{unread > 9 ? "9+" : unread}</span>}
      </button>

      {open && (
        <div className="rv-inbox">
          <div className="rv-inbox-head">
            <b>Notifications</b>
            {unread > 0 && (
              <button onClick={() => markRead.mutate(undefined)}>
                <IconCheck size={10} />
                Mark all read
              </button>
            )}
          </div>

          {items.length === 0 ? (
            <p className="rv-inbox-empty">Nothing yet.</p>
          ) : (
            <div className="rv-inbox-list">
              {items.slice(0, 12).map((n) => (
                <button
                  key={n.id}
                  className={cn("rv-note", !n.readAt && "unread")}
                  onClick={() => {
                    markRead.mutate([n.id]);
                    setOpen(false);
                    if (n.link) navigate(n.link);
                  }}
                >
                  <span className={cn("rv-note-tone", KIND_TONE[n.kind] ?? "gy")} />
                  <span className="rv-note-body">
                    <b>{n.title}</b>
                    {n.body && <s>{n.body}</s>}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
