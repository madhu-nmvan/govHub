import { useEffect, useState, useSyncExternalStore } from "react";
import type { ReactElement } from "react";
import { Navigate, Route, Routes, useNavigate, useParams } from "react-router-dom";
import { ReviewerRoute } from "@/features/review/ReviewerRoute";
import { isSignedIn, signOut, subscribeSession } from "@/features/review/api";
import { Login } from "@/features/home/Login";
import { CommandCenter } from "@/features/home/CommandCenter";
import { NewSubmission } from "@/features/intake/NewSubmission";
import { Workspace } from "@/features/intake/workspace/Workspace";
import { RequestStatusScreen } from "@/features/intake/RequestStatusScreen";
import { getRegistryEntry } from "@/shared/lib/registry";
import RestoredCommandCenter from "@/features/home/RestoredCommandCenter";
import TaskForceWorkspace from "@/features/taskforce/TaskForceWorkspace";
import AdminWorkspace from "@/features/admin/AdminWorkspace";
import {
  authUser,
  clearUnifiedSession,
  signOutUnified,
  taskAdminUser,
} from "@/shared/api/session";
import type { WorkspaceId } from "@/shared/api/session";

/**
 * Sign-in state, subscribed rather than read.
 *
 * Every consumer below re-renders on the same tick when it changes. Reading
 * `isSignedIn()` directly is what produced a blank screen on sign out — see
 * the note on `subscribeSession` in reviewer/api.ts for the redirect loop it
 * caused.
 */
function useSignedIn(): boolean {
  return useSyncExternalStore(subscribeSession, isSignedIn, () => false);
}

function PrivateRole({ roles, children }: { roles: WorkspaceId[]; children: ReactElement }) {
  const signedIn = useSignedIn();
  const user = authUser();
  if (!signedIn || !user) return <Navigate to="/" replace />;
  return roles.includes(user.workspaceId) ? children : <Navigate to="/home" replace />;
}

function InvalidTaskAdminSession() {
  useEffect(() => {
    clearUnifiedSession();
    signOut();
  }, []);
  return <Navigate to="/" replace />;
}

function TaskAdminScreen({ screen }: { screen: "home" | "taskforce" | "admin" }) {
  const navigate = useNavigate();
  const user = taskAdminUser();
  const [toast, setToast] = useState("");

  useEffect(() => {
    if (!toast) return undefined;
    const timer = window.setTimeout(() => setToast(""), 3200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  if (!user) return <InvalidTaskAdminSession />;
  if (screen === "taskforce" && user.workspaceId !== "taskforce") return <Navigate to="/home" replace />;
  if (screen === "admin" && user.workspaceId !== "admin") return <Navigate to="/home" replace />;

  const logout = async () => {
    await signOutUnified();
    signOut();
    navigate("/", { replace: true });
  };
  const props = { user, navigate, onLogout: logout, showToast: setToast, toast };

  if (screen === "taskforce") {
    return <><TaskForceWorkspace {...props} />{toast && <div className="dashboard-toast" role="status">{toast}</div>}</>;
  }
  if (screen === "admin") return <AdminWorkspace {...props} />;
  return <RestoredCommandCenter {...props} />;
}

function UnifiedHome() {
  const user = authUser();
  if (!user) return <Navigate to="/" replace />;
  return user.workspaceId === "taskforce" || user.workspaceId === "admin"
    ? <TaskAdminScreen screen="home" />
    : <CommandCenter />;
}

/** Legacy status URLs now return to the request's live workspace. Status is
 * rendered in that workspace; there is no separate submitter status screen. */
function SubmissionRedirect() {
  const { submissionId = "" } = useParams();
  const entry = getRegistryEntry(submissionId);
  return <Navigate to={entry ? `/sessions/${entry.sessionId}` : "/home"} replace />;
}

export default function App() {
  const signedIn = useSignedIn() && Boolean(authUser());

  return (
    <Routes>
      {/* The front door is a sign-in. Role is chosen once, here, and the app
          has no way across afterwards — see components/layout/Sidebar.tsx for
          what replaced the in-app Submitter/Reviewer switch. */}
      <Route path="/" element={signedIn ? <Navigate to="/home" replace /> : <Login />} />
      <Route path="/login" element={<Login />} />
      <Route path="/home" element={<PrivateRole roles={["submitter", "reviewer", "taskforce", "admin"]}><UnifiedHome /></PrivateRole>} />

      {/* Request indexes live on the command center. Keep these redirects so
          old bookmarks land on the single dashboard list instead of a second
          version of the same screen. */}
      <Route path="/requests" element={<PrivateRole roles={["submitter"]}><Navigate to="/home" replace /></PrivateRole>} />
      <Route path="/submissions/new" element={<PrivateRole roles={["submitter"]}><NewSubmission /></PrivateRole>} />
      <Route path="/sessions/:sessionId" element={<PrivateRole roles={["submitter"]}><Workspace /></PrivateRole>} />
      {/* "Where is my request?" — the status page, additive to the workspace
          above rather than a replacement for it. The workspace is where the
          questions are answered; this is where a submitter finds out that
          there are questions, and who is holding the request. */}
      <Route path="/requests/:submissionId" element={<PrivateRole roles={["submitter"]}><RequestStatusScreen /></PrivateRole>} />
      <Route path="/submissions/:submissionId" element={<PrivateRole roles={["submitter"]}><SubmissionRedirect /></PrivateRole>} />

      {/* Reviewer flow. Separate top-level paths rather than nested
          under the submitter's, because they are two products sharing
          one shell — see src/reviewer/.

          There is deliberately no /switch route. It rendered an in-app
          account switcher that could put a reviewer into the submitter's
          app in one click — the same role hop the rail's Submitter/Reviewer
          toggle was removed for, still reachable by typing the URL. Changing
          who you are means going back through the door. */}
      {/* /review is the team board; the queue hangs off it. `queue` is a
          static segment so react-router ranks it above :submissionId — the
          two cannot collide. */}
      <Route path="/review" element={<PrivateRole roles={["reviewer"]}><Navigate to="/home" replace /></PrivateRole>} />
      <Route path="/review/queue" element={<PrivateRole roles={["reviewer"]}><Navigate to="/home" replace /></PrivateRole>} />
      <Route path="/review/:submissionId" element={<PrivateRole roles={["reviewer"]}><ReviewerRoute /></PrivateRole>} />

      <Route path="/taskforce/*" element={<PrivateRole roles={["taskforce"]}><TaskAdminScreen screen="taskforce" /></PrivateRole>} />
      <Route path="/admin/*" element={<PrivateRole roles={["admin"]}><TaskAdminScreen screen="admin" /></PrivateRole>} />

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
