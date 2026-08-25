import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const bootstrap = readFileSync(new URL("../index.html", import.meta.url), "utf8");
const main = readFileSync(new URL("../src/app/main.tsx", import.meta.url), "utf8");
const paletteCss = readFileSync(new URL("../src/styles/treatment-palettes.css", import.meta.url), "utf8");
const elevanceCss = readFileSync(new URL("../src/styles/elevance-app.css", import.meta.url), "utf8");
const app = readFileSync(new URL("../src/app/App.tsx", import.meta.url), "utf8");
const submitterApi = readFileSync(new URL("../src/shared/api/client.ts", import.meta.url), "utf8");
const reviewerApi = readFileSync(new URL("../src/features/review/api.ts", import.meta.url), "utf8");
const unifiedSession = readFileSync(new URL("../src/shared/api/session.ts", import.meta.url), "utf8");
const taskAdminApi = readFileSync(new URL("../src/shared/api/taskAdmin.js", import.meta.url), "utf8");
const taskAdminStyles = readFileSync(new URL("../src/shared/theme/referenceStyles.js", import.meta.url), "utf8");
const commandCenter = readFileSync(new URL("../src/features/home/CommandCenter.tsx", import.meta.url), "utf8");
const commandCenterHero = readFileSync(new URL("../src/shared/layout/CommandCenterHero.tsx", import.meta.url), "utf8");
const roleSidebar = readFileSync(new URL("../src/shared/layout/RoleSidebar.tsx", import.meta.url), "utf8");
const taskAdminCommandCenter = readFileSync(new URL("../src/features/home/RestoredCommandCenter.jsx", import.meta.url), "utf8");
const taskForceWorkspace = readFileSync(new URL("../src/features/taskforce/TaskForceWorkspace.jsx", import.meta.url), "utf8");
const adminWorkspace = readFileSync(new URL("../src/features/admin/AdminWorkspace.jsx", import.meta.url), "utf8");
const dashboard = readFileSync(new URL("../src/features/home/Dashboard.tsx", import.meta.url), "utf8");
const login = readFileSync(new URL("../src/features/home/Login.tsx", import.meta.url), "utf8");
const referenceStyles = readFileSync(new URL("../src/shared/theme/ReferenceStyles.tsx", import.meta.url), "utf8");
const appShell = readFileSync(new URL("../src/shared/layout/AppShell.tsx", import.meta.url), "utf8");
const sidebar = readFileSync(new URL("../src/shared/layout/Sidebar.tsx", import.meta.url), "utf8");
const reviewerQueue = readFileSync(new URL("../src/features/review/ReviewerQueue.tsx", import.meta.url), "utf8");
const reviewerRoute = readFileSync(new URL("../src/features/review/ReviewerRoute.tsx", import.meta.url), "utf8");
const reviewerWorkspace = readFileSync(new URL("../src/features/review/workspace/ReviewerWorkspace.tsx", import.meta.url), "utf8");
const reviewerDashboard = readFileSync(new URL("../src/features/review/workspace/ReviewerDashboard.tsx", import.meta.url), "utf8");
const reviewerRequestList = readFileSync(new URL("../src/features/review/workspace/ReviewerRequestList.tsx", import.meta.url), "utf8");
const reviewerDetail = readFileSync(new URL("../src/features/review/workspace/ReviewerDetail.tsx", import.meta.url), "utf8");
const reviewerReasons = readFileSync(new URL("../src/features/review/reasonOptions.ts", import.meta.url), "utf8");
const reviewerWorkspaceCss = readFileSync(new URL("../src/features/review/workspace/reviewer-workspace.css", import.meta.url), "utf8");
const reviewerCss = readFileSync(new URL("../src/features/review/reviewer.css", import.meta.url), "utf8");
const reviewerHooks = readFileSync(new URL("../src/features/review/hooks.ts", import.meta.url), "utf8");
const clarificationInbox = readFileSync(new URL("../src/features/review/ClarificationInbox.tsx", import.meta.url), "utf8");
const intakePanel = readFileSync(new URL("../src/features/intake/workspace/IntakePanel.tsx", import.meta.url), "utf8");
const intakeForm = readFileSync(new URL("../src/features/intake/interview/IntakeFormView.tsx", import.meta.url), "utf8");
const intakeChat = readFileSync(new URL("../src/features/intake/interview/IntakeChat.tsx", import.meta.url), "utf8");
const teamChat = readFileSync(new URL("../src/features/intake/interview/TeamChat.tsx", import.meta.url), "utf8");
const teamForm = readFileSync(new URL("../src/features/intake/interview/TeamFormView.tsx", import.meta.url), "utf8");
const outstanding = readFileSync(new URL("../src/features/intake/interview/OutstandingQuestions.tsx", import.meta.url), "utf8");
const teamPanel = readFileSync(new URL("../src/features/intake/workspace/TeamQuestionsPanel.tsx", import.meta.url), "utf8");
const confirmIntake = readFileSync(new URL("../src/features/intake/workspace/ConfirmIntakePanel.tsx", import.meta.url), "utf8");
const conversational = readFileSync(new URL("../src/shared/lib/conversational.ts", import.meta.url), "utf8");
const questionCluster = readFileSync(new URL("../src/features/intake/interview/QuestionCluster.tsx", import.meta.url), "utf8");
const fieldBlock = readFileSync(new URL("../src/features/intake/interview/FieldBlock.tsx", import.meta.url), "utf8");
const workspace = readFileSync(new URL("../src/features/intake/workspace/Workspace.tsx", import.meta.url), "utf8");
const demoFill = readFileSync(new URL("../src/dev/DemoFill.tsx", import.meta.url), "utf8");
const intakeCss = readFileSync(new URL("../src/styles/intake-form-view.css", import.meta.url), "utf8");
const complianceCss = readFileSync(new URL("../src/styles/compliance-ui.css", import.meta.url), "utf8");
const uxifiedCss = readFileSync(new URL("../src/styles/uxified.css", import.meta.url), "utf8");
const newSubmission = readFileSync(new URL("../src/features/intake/NewSubmission.tsx", import.meta.url), "utf8");
const ingestProgress = readFileSync(new URL("../src/features/intake/documents/IngestProgress.tsx", import.meta.url), "utf8");
const inlineChoices = readFileSync(new URL("../src/features/intake/interview/InlineChoices.tsx", import.meta.url), "utf8");
const documentPanel = readFileSync(new URL("../src/features/intake/documents/DocumentPanel.tsx", import.meta.url), "utf8");
const finalReview = readFileSync(new URL("../src/features/intake/workspace/FinalReviewPanel.tsx", import.meta.url), "utf8");
const scoreDials = readFileSync(new URL("../src/features/intake/interview/ScoreDials.tsx", import.meta.url), "utf8");
const tooltip = readFileSync(new URL("../src/shared/ui/Tooltip.tsx", import.meta.url), "utf8");
const themeCss = readFileSync(new URL("../src/styles/theme.css", import.meta.url), "utf8");
const compactRequests = readFileSync(new URL("../src/features/home/CompactRequestSections.tsx", import.meta.url), "utf8");
const compactRequestsCss = readFileSync(new URL("../src/styles/compact-dashboard-list.css", import.meta.url), "utf8");
const uiLanguage = readFileSync(new URL("../src/shared/lib/uiLanguage.ts", import.meta.url), "utf8");
const registry = readFileSync(new URL("../src/shared/lib/registry.ts", import.meta.url), "utf8");
const answerFormat = readFileSync(new URL("../src/shared/lib/format.ts", import.meta.url), "utf8");
const answerCitation = readFileSync(new URL("../src/features/intake/interview/AnswerCitation.tsx", import.meta.url), "utf8");
const autofillDetails = readFileSync(new URL("../src/features/intake/interview/AutofillDetails.tsx", import.meta.url), "utf8");

// The live product treatment is "adnan-2", set by main.tsx before React
// mounts and matching what index.html ships, so there is no swap on boot.
//
// The Elevance design system, ported from main. One deterministic system:
// index.html and main.tsx carry the same marker so first paint and the
// hydrated app agree, and the older treatment switch is gone entirely —
// elevance-app.css is the final layer in the cascade and owns the palette.
assert.match(bootstrap, /data-design-system="elevance"/);
assert.doesNotMatch(bootstrap, /data-design-variant|data-design-treatment|govhub\.ui-treatment/);
assert.doesNotMatch(main, /UiTreatmentSwitcher|govhub\.ui-treatment/);
assert.match(main, /designSystem = "elevance"/);
assert.match(main, /import "@\/styles\/elevance-app\.css";/);
assert.doesNotMatch(main, /treatment-palettes|adnan2-task-admin/);
assert.match(elevanceCss, /--eh-navy:\s*#1a3673/);
assert.match(elevanceCss, /--eh-blue:\s*#1e58aa/);
assert.match(elevanceCss, /--eh-cyan:\s*#44b8f3/);
assert.match(elevanceCss, /--font-ui:\s*"Lato"/);
assert.match(elevanceCss, /--eh-radius:\s*8px/);
assert.match(elevanceCss, /--eh-pill:\s*999px/);
assert.match(elevanceCss, /\.ux-mobile-nav-trigger/);
assert.match(commandCenterHero, /elevance-homepage-masthead\.png/);
// Self-hosted only: no CDN or public-site dependency may creep into the tokens.
assert.doesNotMatch(elevanceCss, /https?:\/\//);
assert.doesNotMatch(app, /TeamPicker|Reviewer Admin/);
assert.doesNotMatch(main, /import "@\/styles\/square-ui\.css";/);
assert.match(main, /import "@\/styles\/compliance-ui\.css";/);
assert.match(main, /import "@\/styles\/compact-dashboard-list\.css";/);
assert.match(app, /signedIn \? <Navigate to=(?:\{`\/home\$\{search\}`\}|"\/home") replace/);
assert.match(app, /path="\/requests"[^\n]*<Navigate to="\/home" replace/);
assert.match(app, /path="\/review\/queue"[^\n]*<Navigate to="\/home" replace/);
assert.doesNotMatch(app, /import \{ Dashboard \}/);
assert.match(app, /<ReviewerRoute \/>/);
assert.match(app, /path="\/home"/);
assert.doesNotMatch(app, /import \{ SubmissionStatus \}/);
assert.match(app, /SubmissionRedirect/);
assert.match(commandCenter, /<SubmitterCompactRequestList/);
assert.match(commandCenter, /<ReviewerCompactRequestList/);
assert.match(commandCenter, /<ReviewerDashboard/);
assert.match(commandCenterHero, /Good morning, \{name\}/);
assert.match(commandCenter, /<CommandCenterHero/);
assert.match(commandCenter, /Review priority work from your live team queue/);
assert.match(commandCenter, /showGreeting=\{false\}/);
assert.doesNotMatch(commandCenter, /Open all requests|IconGrid/);
assert.doesNotMatch(commandCenter, /<Dashboard|<ReviewerWorkspace/);
assert.doesNotMatch(commandCenter, /command-workspace-link|View all|\/review\/queue|\/requests/);
assert.match(commandCenter, /<AppShell/);
assert.doesNotMatch(commandCenter, /metric-grid|ux-command-metric|submitterMetricCards/);
assert.match(commandCenter, /command-center-sidebar-content/);
assert.doesNotMatch(commandCenter, /ReferenceStyles|dashboard-shell|dashboard-sidebar-open-surface/);
assert.match(commandCenter, /The local GovHub service is reconnecting/);
assert.match(commandCenter, /void refetch\(\)/);
assert.match(reviewerHooks, /refetchInterval/);
assert.match(login, /signInUnified/);
assert.doesNotMatch(login, /DEMO_ACCOUNTS|demosub|demorev|demotfl|demoadmin|password:\s*"/);
assert.doesNotMatch(login, /actorId|submitter:demo|reviewer:catalyst/);
assert.match(unifiedSession, /HttpOnly session/);
assert.match(unifiedSession, /workspaceId/);
assert.match(unifiedSession, /signInUnified/);
assert.doesNotMatch(unifiedSession, /actorId|submitter:demo|reviewer:catalyst/);
assert.match(taskAdminApi, /task-admin-api/);
assert.match(submitterApi, /\/task-admin-api\/ux/);
assert.doesNotMatch(submitterApi, /dev-local-token|VITE_DEV_BEARER_TOKEN|Authorization/);
assert.match(reviewerApi, /currentWorkspaceId/);
assert.doesNotMatch(reviewerApi, /X-GovHub-Actor|dev-local-token|submitter:demo|reviewer:catalyst/);
assert.match(app, /PrivateRole/);
assert.match(app, /roles=\{\["submitter"\]\}/);
assert.match(app, /roles=\{\["reviewer"\]\}/);
assert.match(app, /roles=\{\["taskforce"\]\}/);
assert.match(app, /roles=\{\["admin"\]\}/);
assert.match(app, /<TaskForceWorkspace/);
assert.match(app, /<AdminWorkspace/);
assert.doesNotMatch(login, /useAccounts/);
assert.match(login, /className="auth-shell"/);
assert.match(login, /className="auth-card"/);
// The shell still loads the original stylesheet; it now ships inside the
// app (shared/theme/vendor) instead of being reached for in prototype/.
assert.match(referenceStyles, /shared\/theme\/vendor\/dashboard\.css\?url/);
assert.match(referenceStyles, /@\/shared\/theme\/styles\/auth\.css\?url/);
assert.match(taskAdminStyles, /shared\/theme\/styles\/adnan-theme\.css\?url/);
assert.match(taskAdminStyles, /shared\/theme\/styles\/modern-treatments\.css\?url/);
assert.doesNotMatch(appShell, /ShellAvatar|ux-home-action/);
// Main's responsive shell: an off-canvas drawer under 768px with a real focus
// trap, and one railgrip that flips label/direction instead of two controls.
assert.match(appShell, /data-mobile-nav-open/);
assert.match(appShell, /aria-controls="govhub-role-navigation"/);
assert.match(appShell, /handleDrawerKeyboard/);
assert.match(appShell, /focusableSelector/);
assert.match(appShell, /mobileRailRef/);
assert.match(appShell, /inert: ""/);
assert.match(appShell, /event\.key !== "Tab"/);
assert.match(appShell, /mobileTriggerRef\.current\?\.focus/);
assert.match(appShell, /showHeader && <header className="top">/);
assert.match(appShell, /identity \?\? <Identity \/>/);
assert.doesNotMatch(appShell, /className="ux-sidebar-open-surface"/);
assert.match(appShell, /rail\.collapsed \? "railgrip-open" : "railgrip-close"/);
assert.match(appShell, /rail\.collapsed \? "Expand navigation" : "Collapse navigation"/);
assert.match(appShell, /function toggleFromSidebarSurface/);
assert.match(appShell, /data-sidebar-toggle-surface/);
assert.match(appShell, /\[role='link'\], \.nv/);
assert.match(roleSidebar, /const className = cn\("nv"/);
assert.match(roleSidebar, /className="idme"/);
assert.match(roleSidebar, /placement="right"/);
assert.match(roleSidebar, /ux-nav-supergraphic/);
for (const roleSurface of [taskAdminCommandCenter, taskForceWorkspace, adminWorkspace]) {
  assert.match(roleSurface, /<AppShell/);
  assert.match(roleSurface, /<RoleSidebar/);
  assert.match(roleSurface, /<RoleIdentity/);
  assert.doesNotMatch(roleSurface, /CommandCenterSidebar|TaskForceSidebar|AdminSidebar/);
}
assert.match(taskAdminCommandCenter, /<CommandCenterHero/);
assert.match(uxifiedCss, /\.uxified-app \.ux-sidebar-open-surface/);
assert.match(uxifiedCss, /\.ux-sidebar\[data-sidebar-toggle-surface\]/);
assert.match(uxifiedCss, /\.uxified-app \.ux-command-hero/);
assert.doesNotMatch(uxifiedCss, /\.uxified-app \.metric-grid/);
assert.match(uxifiedCss, /\.rv-btn\.green/);
// Primary actions are a FLAT brand navy, not the old navy→blue→cyan ramp.
// Flattening them is the point of the Elevance design-standards pass on
// origin/dev (ae77418); asserting the gradient is absent is what stops it
// being "helpfully" restored again.
assert.match(uxifiedCss, /background: #263f78;/);
assert.doesNotMatch(uxifiedCss, /linear-gradient\(135deg, #263f78, #347fbf 58%, #49b5e7\)/);
assert.doesNotMatch(sidebar, /function WorkspaceRequestSidebar/);
assert.match(sidebar, /FILTERS\.map/);
assert.match(sidebar, /My requests/);
assert.match(sidebar, /All requests/);
assert.match(sidebar, /CLOSED_REQUESTS_LABEL/);
assert.doesNotMatch(sidebar, /label: "Approved"|label: "Rejected"|label: "Archived"/);
assert.doesNotMatch(reviewerQueue, /Sign in as someone else|ActorChip/);
assert.match(reviewerQueue, /showHeader=\{false\}/);
assert.match(reviewerQueue, /<NotificationBell/);
assert.match(reviewerRoute, /VITE_REVIEWER_UI/);
assert.doesNotMatch(reviewerRoute, /ReviewerQueue|page:/);
assert.match(reviewerRoute, /<ReviewRequest \/>/);
assert.match(reviewerRoute, /<ReviewerWorkspace \/>/);
assert.match(reviewerWorkspace, /useQueue\(\)/);
assert.match(reviewerWorkspace, /<ReviewerRequestList/);
assert.match(reviewerWorkspace, /<ReviewerDetail/);
assert.doesNotMatch(reviewerWorkspace, /<ReviewerQueuePane|<ReviewerDashboard|rw-topbar/);
assert.match(reviewerRequestList, /REVIEWER_QUEUE_LABEL/);
assert.match(reviewerRequestList, /Filter requests/);
assert.match(reviewerRequestList, /IconFilter/);
assert.match(reviewerRequestList, /<legend>Priority<\/legend>/);
assert.match(reviewerRequestList, /Request type/);
assert.match(reviewerRequestList, /Due date/);
assert.match(reviewerRequestList, /due this week/);
assert.match(reviewerRequestList, /SLA days used/);
assert.match(reviewerRequestList, /Team A–Z/);
assert.match(reviewerRequestList, /<NotificationBell/);
assert.doesNotMatch(reviewerRequestList, /Portfolio totals and workflow intelligence/);
assert.doesNotMatch(reviewerRequestList, /<select/);
assert.match(compactRequests, /IconFilter/);
assert.match(compactRequests, /Filter requests/);
assert.match(compactRequests, /All request types/);
assert.match(compactRequests, /Overdue/);
assert.match(compactRequests, /0–7 days remaining/);
assert.match(compactRequests, /8–30 days remaining/);
assert.match(compactRequests, /More than 30 days/);
assert.match(compactRequests, /matchesDueFilter/);
assert.match(compactRequestsCss, /\.compact-table-filter-menu/);
assert.match(answerCitation, /Source document/);
assert.match(answerCitation, /Evidence used for this answer/);
assert.match(answerCitation, /parseDocumentCitation/);
assert.match(intakeForm, /<AutofillDetails answer=\{answer\}/);
assert.match(teamForm, /<AutofillDetails answer=\{answer\}/);
// Evidence is collapsed behind the relevance score, which is the control
// that opens it; the citation renders from the narrowed `evidence` value.
assert.match(autofillDetails, /<AnswerCitation provenance=\{evidence\} showSource=\{false\} \/>/);
assert.match(autofillDetails, /autofill-score-toggle/);
assert.match(autofillDetails, /aria-expanded=\{open\}/);
assert.match(autofillDetails, /Why this answer/);
assert.match(themeCss, /\.answer-citation-source/);
assert.match(answerFormat, /typed: \{ className: "d-say", label: "Typed" \}/);
assert.match(answerFormat, /confirmed: \{ className: "d-ok", label: "Autofilled" \}/);
assert.doesNotMatch(answerFormat, /label: "you confirmed"|label: "AI-inferred"|label: "from your document"/);
assert.doesNotMatch(intakeForm, /Filled for you/);
assert.doesNotMatch(teamForm, /Filled for you/);
assert.doesNotMatch(intakeForm, /accept at|RELEVANCE_ACCEPT_THRESHOLD/);
assert.doesNotMatch(teamForm, /accept at|RELEVANCE_ACCEPT_THRESHOLD/);
assert.match(reviewerDashboard, /Good morning, \{reviewerName\}/);
// The "Catch overdue" priority card was removed: it restated the Overdue
// ticker sitting directly above it. The ticker is now the only overdue
// surface on this screen, so assert the duplicate stays gone.
assert.doesNotMatch(reviewerDashboard, /Catch overdue|rw-priority-card/);
assert.match(reviewerDashboard, /rw-dashboard-ticker overdue/);
assert.match(reviewerDashboard, /Portfolio SLA summary/);
assert.match(reviewerDashboard, />Open</);
assert.match(reviewerDashboard, /Due this week/);
assert.match(reviewerDashboard, />Overdue</);
assert.match(reviewerDashboard, /requestSla\?\.remainingDays/);
assert.match(reviewerDashboard, /dueThisWeek\.length/);
assert.match(reviewerDashboard, /overdue\.length/);
assert.doesNotMatch(reviewerDashboard, /live reviewer brief|Decision readiness|Team flow|Recent team activity/);
assert.doesNotMatch(reviewerDashboard, /rw-kpis|dashboard-kpi|Active reviews|Needs you to review/);
assert.match(reviewerWorkspaceCss, /\.rw-dashboard-tickers/);
assert.match(reviewerDetail, /useReviewPackage\(submissionId\)/);
assert.match(reviewerDetail, /pkg\?\.sessionId \?\? localSessionId/);
assert.match(reviewerDetail, /useSubmissionScores\(scoreSessionId, Boolean\(scoreSessionId\)\)/);
assert.doesNotMatch(reviewerDetail, /does not include a session reference/);
assert.match(reviewerDetail, /useStartReview\(submissionId\)/);
assert.match(reviewerDetail, /useClarify\(submissionId\)/);
assert.match(reviewerDetail, /useDecide\(submissionId\)/);
assert.match(reviewerDetail, /useSubmissionScores/);
assert.match(reviewerDetail, /<ScoreDials/);
assert.match(reviewerDetail, /CombinedSlaPill/);
assert.match(reviewerDetail, /REQUEST_SLA_DAYS_BY_COMPLEXITY/);
assert.match(reviewerDetail, /LOW:\s*30[\s\S]*MEDIUM:\s*60[\s\S]*HIGH:\s*90/);
assert.doesNotMatch(reviewerDetail, /longest live decision-team SLA/);
// Team questionnaire answers now carry their citation, same as intake ones.
// A relevance score with the evidence stripped out asks the reviewer to trust
// a number they have no way to check.
assert.doesNotMatch(reviewerDetail, /showProvenance/);
assert.match(reviewerDetail, /OtherTeamsList/);
// A reviewer must always have a way to ask the submitter a question. The
// Clarifications tab used to carry its own "Start a clarification" button;
// 108e3da removed that one, leaving the single control in the decision action
// bar. Asserting the HANDLER is wired to a button — rather than one label in
// one tab — is what actually guards the capability against the next tidy-up.
assert.match(reviewerDetail, /const openClarification = \(\) => \{/);
assert.match(reviewerDetail, /onClick=\{openClarification\}/);
assert.doesNotMatch(reviewerDetail, /setDialog\("hold"\)/);
assert.match(reviewerDetail, /target: "tfl"/);
assert.match(reviewerDetail, /dialog === "hold" \? HOLD_REASONS/);
assert.match(reviewerReasons, /Funding not approved/);
assert.match(reviewerReasons, /Scope not locked down/);
assert.match(reviewerReasons, /Significant scope change/);
assert.match(reviewerReasons, /Project descoped/);
assert.doesNotMatch(reviewerDetail, /selectedTeamId|rw-team-picker/);
assert.match(reviewerDetail, /Quality of Submission score/);
assert.match(reviewerDetail, /Request risk score/);
assert.doesNotMatch(reviewerDetail, /scores\?\.summary/);
assert.match(reviewerDetail, /className="rw-section-title">Submitted intake/);
assert.match(reviewerDetail, /label: "Team questionnaires"/);
assert.match(reviewerDetail, /className="rw-section-title">Team questionnaires/);
assert.doesNotMatch(reviewerDetail, /label: "Team review"/);
assert.match(reviewerDetail, /answerSourceLabel/);
assert.doesNotMatch(reviewerDetail, /accept at|RELEVANCE_ACCEPT_THRESHOLD/);
assert.match(reviewerDetail, /className="rw-section-title">Supporting evidence/);
assert.match(reviewerDetail, /className="rw-section-title">Clarifications/);
assert.match(reviewerDetail, /className="rw-section-title">Recent activity/);
assert.match(reviewerDetail, /Teams activated/);
assert.match(reviewerDetail, /Supporting evidence/);
assert.match(reviewerDetail, /className="rw-request-strip"/);
assert.doesNotMatch(reviewerDetail, /rw-request-header|Review workbench|Reviewer command center/);
assert.doesNotMatch(reviewerDetail, /localStorage|Core\.save|Record submitter response/);
assert.match(reviewerWorkspaceCss, /^\.reviewer-v2/m);
// Reviewer primary actions follow the same flattening as the submitter side:
// solid --ux-navy-800, not the navy→blue→cyan ramp. Same reasoning as the
// .rv-btn assertions above — the absence is the thing worth guarding.
assert.match(reviewerWorkspaceCss, /background: var\(--ux-navy-800\)/);
assert.doesNotMatch(reviewerWorkspaceCss, /linear-gradient\(135deg, var\(--ux-navy-800\), var\(--ux-blue\), var\(--ux-cyan\)\)/);
assert.doesNotMatch(reviewerWorkspaceCss, /purple/i);
assert.match(reviewerCss, /\.rv-inbox[\s\S]*right:\s*0;[\s\S]*left:\s*auto;/);
assert.match(reviewerCss, /width:\s*min\(320px, calc\(100vw - 24px\)\)/);
assert.match(reviewerCss, /max-height:\s*min\(380px, calc\(100dvh - 164px\)\)/);
assert.match(intakePanel, /IntakeFormView/);
assert.match(intakeForm, /Form view/);
assert.match(intakeForm, /Request details/);
assert.match(intakeForm, /visibleQuestions\.map/);
assert.match(intakeForm, /availableForms\.map/);
assert.match(intakeForm, /aria-controls="intake-form-select-menu"/);
assert.match(intakeForm, /Synced with this conversation/);
assert.match(intakePanel, /formOpen/);
assert.match(intakePanel, /aria-controls="form-drawer"/);
assert.match(intakePanel, /className="guided-conversation"/);
assert.match(intakePanel, /className="composer"/);
assert.match(intakePanel, /NEW_REQUEST_LABEL/);
assert.match(teamPanel, /const pageTitle/);
assert.match(workspace, /<DemoFill/);
assert.match(workspace, /useSubmitAnswers\(sessionId\)/);
assert.match(demoFill, /import\.meta\.env\.DEV/);
assert.doesNotMatch(reviewerCss, /\.dvf\s*\{[\s\S]*?display:\s*none\s*!important/);
assert.match(workspace, /renderFinalize=\{renderFinalize\}/);
assert.match(workspace, /submittedContent=\{submittedContent\}/);
// Auto-confirm is gated on the relevance threshold: a prefill the judge
// scored below the bar stays unconfirmed for the submitter to accept,
// edit or reject.
assert.match(workspace, /\.filter\(isPrefill\)/);
assert.match(workspace, /RELEVANCE_ACCEPT_THRESHOLD/);
assert.match(workspace, /confirmM\.mutate\(ids\)/);
assert.doesNotMatch(workspace, /<ConfirmIntakePanel/);
assert.match(workspace, /const center = \([\s\S]*<TeamQuestionsPanel/);
assert.doesNotMatch(workspace, /<IntakePanel/);
assert.match(teamPanel, /intakeMode/);
assert.match(teamPanel, /<IntakeChat/);
assert.match(teamPanel, /<TeamChat/);
assert.match(teamPanel, /<IntakeFormView/);
assert.match(teamPanel, /<TeamFormView/);
assert.match(teamPanel, /SUBMITTER_CLARIFICATION_SLA_DAYS/);
assert.match(teamPanel, /Waiting on you/);
assert.match(teamPanel, /You have \{SUBMITTER_CLARIFICATION_SLA_DAYS\} days to respond/);
assert.match(finalReview, /review-team-table-head/);
assert.match(finalReview, /<span>Status<\/span><span>SLA<\/span>/);
assert.match(finalReview, /<ScoreDials[^>]*compact/);
assert.match(teamPanel, /className="request-status-modal finalize"/);
assert.match(complianceCss, /\.status-live-team-head/);
assert.doesNotMatch(intakePanel, /governance-permission|AI Prior Authorization Assistant|Governance guide/);
assert.doesNotMatch(teamPanel, /governance-permission|AI Prior Authorization Assistant/);
assert.doesNotMatch(intakeChat, /Governance guide/);
assert.match(workspace, /showHeader=\{false\}/);
assert.match(intakePanel, /documentRequired/);
assert.match(intakePanel, /mandatory-document-upload/);
assert.match(intakePanel, /!documentRequired && !uploading/);
// Approved copy: the greeting is one line, and the first ask names
// documents rather than one PowerPoint (any mix of DOCX/PPTX/PDF, several
// at once).
assert.match(intakeChat, /Hi — I’ll help you submit a request\.[\s\S]*Start by uploading the documents that describe your request below/);
assert.doesNotMatch(intakeChat, /Add the required Solution Overview deck to begin this request|Upload the PowerPoint deck below/);
assert.match(intakeChat, /Extracting information…/);
assert.match(ingestProgress, /Extracting information…/);
assert.doesNotMatch(ingestProgress, /characters|pass \$|Pulling answers|Anything found|filename/);
assert.match(inlineChoices, /question\.type === "multiselect"/);
assert.match(inlineChoices, /onAnswer\(question\.questionId/);
assert.match(intakeChat, /<InlineChoices/);
assert.match(teamChat, /<InlineChoices/);
assert.doesNotMatch(intakePanel, /className="suggestions"/);
assert.match(intakeCss, /\.mandatory-document-upload/);
assert.match(newSubmission, /navigate\(`\/sessions\/\$\{startSession\.data\.sessionId\}`/);
assert.doesNotMatch(newSubmission, /Start from scratch|Start with what you already have/);
assert.match(intakePanel, /lastQuestion=\{lastTurn\?\.question/);
// These two asserted the send-time numbering snapshot, which is exactly what
// made the transcript read "· 11" then "· 10" for a LATER question. The
// ordinal is now derived at render time from the full turns list; the guard
// for that lives with the other transcript checks below.
assert.doesNotMatch(intakePanel, /lastQuestionNumber=/,
  "the send-time numbering snapshot must not be reintroduced");
assert.match(workspace, /questionNumber: turnQuestionNumber/);
assert.match(intakePanel, /aria-controls="intake-status-panel"/);
assert.match(intakePanel, /statusStages\.map/);
assert.match(intakePanel, /className="approval-rail"/);
assert.match(intakePanel, /className="approval-stage-panels"/);
assert.match(intakePanel, /status-fact-grid/);
for (const phase of ["INTAKE", "TEAM_QUESTIONS", "SEAL", "DISPATCHED"]) {
  assert.match(intakePanel, new RegExp(`PHASE_LANGUAGE\\.${phase}\\.label`));
}
assert.doesNotMatch(intakePanel, /label: "Request summary"|label: "Team review"|label: "Approval"/);
assert.match(intakePanel, /CONFIRM_INTAKE: 0/);
assert.match(intakePanel, /Request progress/);
assert.match(intakePanel, /Estimated time/);
assert.match(intakePanel, /Done for you/);
assert.match(intakePanel, /Longest review/);
assert.match(intakePanel, /routingSummary/);
assert.match(intakePanel, /contributionFor/);
assert.match(intakePanel, /submissionLabel/);
assert.doesNotMatch(intakePanel, /Review packages/);
// The assistant turn still carries its two base classes. Now built rather
// than literal, because the LIVE turn takes an extra arrival-animation class
// that history must not get — a replayed animation on every past bubble is
// the thing that would make the transcript flicker on each new question.
assert.match(intakeChat, /"message assistant \$\{className\}"|"message assistant"/);
assert.match(intakeChat, /className="ichat-arrive"/);
assert.match(intakeChat, /className="assistant-bubble"/);
assert.match(intakeChat, /className="demo-chat-turn pending-turn"/);
assert.doesNotMatch(intakeChat, /question\.helpText/);
assert.doesNotMatch(teamChat, /className="q-help"|className="q-hints"/);
assert.doesNotMatch(questionCluster, /qcluster-help/);
assert.doesNotMatch(fieldBlock, /className="fld-h"/);
assert.match(teamForm, /Choose team/);
assert.match(teamForm, /state\.routing\.triggered/);
assert.match(teamForm, /team\.teamName/);
assert.match(autofillDetails, /formatRelevancePct/);
assert.match(autofillDetails, /answer\.provenance/);
assert.doesNotMatch(teamForm, />Accept<|>Reject</);
assert.match(autofillDetails, /relevanceExplain/);
assert.doesNotMatch(teamForm, /Continue in chat to unlock/);
assert.match(teamPanel, /<TeamFormView/);
assert.match(teamPanel, /className="guided-conversation team-guided-conversation"/);
assert.doesNotMatch(teamPanel, /<TeamQuestionMap|<ConfirmAbove/);
assert.doesNotMatch(confirmIntake, /<ConfirmAbove/);
assert.match(teamChat, /Thinking…/);
assert.match(teamChat, /finalize-score-turn/);
assert.match(teamChat, /Reviewing Teams/);
assert.match(teamChat, /state\.teamQuestions\.flatMap/);
// The submitter header exposes the four-stage journey and the current action;
// the old answered-question meter (status-live-control) made the workflow read
// like a long form and was replaced wholesale by main's journey panel.
assert.match(teamPanel, /className=\{`journey-card/);
for (const stage of ["Intake", "Team questions", "Review & submit", "Team review"]) {
  assert.ok(teamPanel.includes(stage), `missing request journey stage: ${stage}`);
}
for (const action of ["Upload documents", "Continue intake", "Review answers", "Continue questions", "View review status", "Answer now"]) {
  assert.ok(teamPanel.includes(action), `missing request journey action: ${action}`);
}
assert.match(teamPanel, /What happens here/);
assert.match(teamPanel, /What happens next/);
assert.match(teamPanel, /aria-current=\{active \? "step"/);
assert.match(teamPanel, /handleStatusStageKeyDown/);
assert.match(teamPanel, /statusDetailsRef\.current\?\.focus/);
assert.doesNotMatch(teamPanel, /status-live-control|status-live-meter|statusControlDetail/);
assert.match(intakeCss, /\.journey-card/);
assert.match(intakeCss, /\.journey-track/);
assert.match(teamPanel, /request-status-modal/);
// Main replaced the gated "available" control with the journey panel's own
// actions, so its absence is the invariant now.
assert.doesNotMatch(teamPanel, /disabled=\{!available\}/);
assert.match(finalReview, /<ScoreDials[\s\S]*tooltipPlacement="bottom-end"/);
assert.match(finalReview, /<ScoreDials[\s\S]{0,180}\bcompact\b/);
assert.match(finalReview, /submitted \? "In progress" : "Ready to submit"/);
assert.match(finalReview, /submitted \? \(/);
assert.match(finalReview, /Withdraw request/);
assert.match(finalReview, /Confirm withdrawal/);
assert.match(workspace, /useDiscardSubmission/);
assert.match(teamPanel, /useState\(state\.phase === "DISPATCHED"\)/);
assert.match(teamPanel, /setStatusOpen\(phaseIndex === 3\)/);
// Main renamed this toggle: the panel it opens is the journey detail, and
// "View status" now belongs to the journey action list instead.
assert.match(teamPanel, /statusOpen \? "Hide details" : "Details"/);

// A draft row is the only category with TWO actions, and the grid declares
// exactly seven columns. As bare siblings they made an eighth child, so Delete
// wrapped to a second grid line and every draft rendered ~96px tall instead of
// 25px. They must stay inside one wrapper.
{
  const rows = readFileSync(new URL("../src/features/home/CompactRequestSections.tsx", import.meta.url), "utf8");
  assert.match(rows, /<span className="compact-request-actions">/,
    "draft actions must share one grid child or the row wraps to a second line");

  // The transcript numbered turns two different ways: `index + 1` over
  // historicalTurns (which EXCLUDES whatever the last turn captured, so every
  // later turn renumbered) and a `questionNumber` snapshotted from
  // state.answers when the message was sent. Different denominators, so the
  // transcript could read "· 11" then "· 10" for a LATER question.
  const chat = readFileSync(new URL("../src/features/intake/interview/IntakeChat.tsx", import.meta.url), "utf8");
  assert.match(chat, /const ordinalOf = new Map\(/,
    "turn numbering must derive from the full turns list, not a filtered one");
  assert.ok(!/questionNumber \? ` · \$\{/.test(chat),
    "no send-time numbering snapshot may render — it drifts from the rendered order");
  assert.match(chat, /const carriedIntoLive/,
    "a stranded archived reply must be adopted by the next assistant bubble");

  // THE DROP. `historicalTurns` used to filter out every answer in
  // `lastCaptured`, on the assumption the pending block would redraw them.
  // The pending block draws ONE exchange, so a message answering three
  // questions lost two of them outright — verified live: 10 answers of
  // record produced 8 bubbles. Every answer must be a turn.
  assert.match(chat, /const historicalTurns = turns;/,
    "no answer of record may be filtered out of the transcript");
  assert.ok(!/lastCapturedIds/.test(chat),
    "the lastCaptured filter dropped turns and must not return");
  // Exactly one rule decides who draws the last exchange.
  assert.match(chat, /const capturedSomething = \(lastCaptured\?\.length \?\? 0\) > 0;/,
    "captured -> the answers draw it; uncaptured -> the pending block draws it");

  // Delete was opacity:0 until row hover, which read as the action having been
  // removed and put it out of reach entirely on touch.
  const themeCss = readFileSync(new URL("../src/styles/theme.css", import.meta.url), "utf8");
  const restingRule = themeCss.slice(themeCss.indexOf(".compact-request-delete {"));
  assert.ok(!/^[^}]*opacity: 0;/.test(restingRule),
    "delete-draft must keep a visible resting state, not opacity:0");
  assert.match(themeCss, /@media \(hover: none\) \{\s*\.compact-request-delete/,
    "delete-draft needs a resting state for pointers that cannot hover");
  assert.match(themeCss, /min-width: 72px;\s*\n\s*min-height: 25px;/,
    "delete-draft box must be pinned so arming it cannot resize the control");
}
assert.match(teamPanel, /state\.phase === "DISPATCHED" && submittedContent/);
assert.doesNotMatch(teamPanel, /state\.phase === "DISPATCHED" \? submittedContent/);
// Review-and-submit is its own surface now: the composer hides for the
// review modal, and "View status" only ever shows progress.
assert.match(teamPanel, /!reviewOpen && <footer/);
assert.match(teamPanel, /REVIEW_SUBMIT_LABEL/);
assert.match(teamChat, /replyToShow/);
assert.doesNotMatch(teamChat, /View complete routing result/);
assert.match(teamChat, /answers were.*filled and saved automatically/);
assert.match(teamChat, /intakeTurns\.map/);
assert.match(teamPanel, /<h1>\{pageTitle\}<\/h1>/);
assert.match(teamPanel, /useSubmissionStatus\(state\.phase === "DISPATCHED" \? submissionId : undefined/);
assert.match(teamPanel, /team\.status === "clarification_requested"/);
assert.match(teamPanel, /status-clarification-alert/);
assert.match(finalReview, /review-team-table/);
assert.match(finalReview, /submitterTeamStateLabel\(liveTeam\.status\)/);
// Engagement is passed so an informed team never advertises a clock it does
// not hold — before submission there is no live row to read `applies` from.
assert.match(finalReview, /teamSla\(liveTeam, team\.slaHours, team\.engagement\)/);
assert.match(finalReview, /engagement === "informed"\) return "No decision SLA"/);
assert.match(teamPanel, /goToClarification/);
assert.match(complianceCss, /\.status-snapshot\.needs-input/);
assert.match(complianceCss, /\.approval-rail-step\.needs-input/);
assert.doesNotMatch(workspace, /className="chead"/);
assert.match(conversational, /QUESTION_CODE/);
assert.match(conversational, /function naturalize/);
assert.match(workspace, /const turnQuestion = state\?\.currentQuestion/);
assert.doesNotMatch(workspace, /WorkspaceRequestSidebar|\/requests/);
assert.doesNotMatch(workspace, /StartFromPrevious|Raised something like this before/);
assert.doesNotMatch(workspace, /<WorkspaceRail/);
assert.match(workspace, /collapsibleRail/);
assert.doesNotMatch(intakeChat, /Decides .*team|Routing is settled/);
assert.doesNotMatch(workspace, /RoutingBoard|RoutingReveal|showRoutingBoard|routing complete/i);
assert.match(intakeCss, /--adnan-navy:\s*#0d244e/);
assert.match(intakeCss, /--adnan-blue:\s*#286ce2/);
// Submitter chat/CTA surfaces are flat --adnan-blue, matching the flattening
// applied to every other primary action by the design-standards pass.
assert.match(intakeCss, /background: #286ce2;/);
assert.doesNotMatch(intakeCss, /linear-gradient\(135deg, #286ce2, #1a5bc7\)/);
assert.doesNotMatch(intakeCss, /purple/i);

assert.match(dashboard, /className="command-status-tabs"/);
assert.match(dashboard, /Copy to a new request/);
assert.match(dashboard, /Closed complete/);
assert.match(dashboard, /Closed incomplete/);
// The required first upload accepts any mix of DOCX/PPTX/PDF, several at
// once — the backend has always read all three and taken a list.
assert.match(documentPanel, /one or more documents/);
assert.match(documentPanel, /SOLUTION_OVERVIEW_EXTENSIONS = ACCEPTED_EXTENSIONS/);
assert.match(documentPanel, /multiple$/m);
assert.match(documentPanel, /MAX_UPLOAD_BYTES = 10 \* 1024 \* 1024/);
assert.match(documentPanel, /disabled=\{blocked\}/);
assert.match(documentPanel, /e\.key === "Enter" \|\| e\.key === " "/);
assert.match(documentPanel, /if \(!blocked && e\.dataTransfer\.files\.length\)/);
assert.match(documentPanel, /document-upload-error/);
assert.match(finalReview, /qualityBlocked/);
assert.match(finalReview, /What you are submitting/);
assert.match(finalReview, /Task Force Lead/);
assert.match(finalReview, /Teams activated/);
assert.match(finalReview, /Nothing is submitted yet/);
assert.match(finalReview, /<ScoreDials/);
// The headline sentence is the model-written summary when the scores have
// landed; the generic sentence is now only the fallback.
assert.match(finalReview, /scores\.data\?\.summary\?\.trim\(\) \|\|/);
assert.match(scoreDials, /Quality of Submission/);
assert.match(scoreDials, /Request risk score/);
assert.match(scoreDials, /quality-score-card/);
assert.match(scoreDials, /risk-score-card/);
assert.match(scoreDials, /compact \? 76 : 108/);
// "N rubric items" described our config file, not the submitter's request,
// and hover was the only way to the explanation. The card now states the why
// in a line and opens the breakdown from a real control; the sentences
// themselves are exercised in verify-score-narrative.mjs.
// Matched in its RENDERED form (`{...} rubric items`) rather than as bare
// prose, so the comment explaining why it went cannot trip the guard.
assert.doesNotMatch(scoreDials, /\} rubric items|Hover to show breakdown|dial-rubric-count|dial-hint/);
assert.match(scoreDials, /qualityWhy, riskWhy/);
assert.match(scoreDials, /className="dial-why"/);
assert.match(scoreDials, /dial-breakdown-toggle/);
assert.match(scoreDials, /aria-expanded=\{open\}/);
// Both scores render through one card, so they cannot drift apart again.
assert.match(scoreDials, /function DialCard\(/);
assert.match(scoreDials, /maxHeight=\{360\}/);
assert.doesNotMatch(scoreDials, /dial-caption|No high-weight trigger fired|Forced High —/);
assert.match(tooltip, /Math\.min\(spaceBelow, maxHeight \?\? spaceBelow\)/);
assert.match(tooltip, /Math\.min\(spaceAbove, maxHeight \?\? spaceAbove\)/);
assert.match(tooltip, /onMouseEnter=\{keepOpen\}/);
assert.match(themeCss, /\.tooltip-pop\s*\{[\s\S]*?pointer-events:\s*auto/);
assert.match(themeCss, /overflow-y:\s*auto/);
assert.match(clarificationInbox, /className="tchat clarification-chat"/);
assert.match(clarificationInbox, /ordered\.find\(\(clarification\) => clarification\.status === "requested"\)/);
assert.match(clarificationInbox, /className="m me clarification-answer"/);
// The inbox no longer carries its own composer (108e3da): a submitter
// answering a reviewer's question types in the SAME box they used for the
// whole interview, rather than a second one that appears only for
// clarifications. So the inbox renders turns only …
assert.doesNotMatch(clarificationInbox, /className="dock free compact-chat-dock"/);
assert.doesNotMatch(clarificationInbox, /useAnswerClarification/);
assert.doesNotMatch(clarificationInbox, /clarification-reply-composer|asked a question|initialsOf/);
// … and the page composer is what actually records the answer. Without this
// pair, deleting the composer from the inbox would leave a submitter with a
// reviewer question on screen and no way at all to reply to it.
assert.match(teamPanel, /useAnswerClarification/);
assert.match(teamPanel, /clarificationAnswer\.mutate\(\{ clarificationId: activeClarification\.clarificationId/);
assert.match(teamPanel, /onSend=\{handleConversationSend\}/);
assert.match(reviewerHooks, /setQueryData<Clarification\[\]>/);
assert.match(compactRequests, /useState<SubmitterListFilter>\("all"\)/);
assert.match(compactRequests, /useState<ReviewerListFilter>\("all"\)/);
assert.match(compactRequests, /onClick=\{\(\) => onFilter\(filter\.key\)\}/);
assert.match(compactRequests, /In progress/);
assert.match(compactRequests, /<span>Type<\/span><span>Submitted<\/span><span>Status<\/span><span>Waiting on<\/span><span>Due<\/span>/);
assert.match(compactRequests, /<span>Request<\/span><span>Request type<\/span><span>Days used \/ total SLA<\/span><span>Request due<\/span><span>Picked up by<\/span><span>Status<\/span>/);
assert.match(compactRequests, /sla\.elapsedDays/);
assert.match(compactRequests, /sla\.totalDays/);
assert.match(compactRequests, /item\.claimedByName/);
assert.match(compactRequests, /formatDate\(item\.requestSla\.dueAt\)/);
assert.match(compactRequests, /Copy to a new request/);
assert.doesNotMatch(compactRequests, /View all|onViewAll|navigate\("\/requests"\)|navigate\("\/review\/queue"\)/);
assert.doesNotMatch(compactRequests, /slice\(0, 5\)/);
assert.match(compactRequestsCss, /\.compact-request-section/);
assert.match(compactRequestsCss, /max-height:\s*320px/);

assert.match(uiLanguage, /START_REQUEST_LABEL = "Start a new request"/);
assert.match(uiLanguage, /NEW_REQUEST_LABEL = "New request"/);
assert.match(uiLanguage, /REVIEW_CONFIRM_LABEL = "Review and confirm"/);
assert.match(uiLanguage, /REVIEWER_QUEUE_LABEL = "My portfolio"/);
assert.match(uiLanguage, /GOVERNANCE_ASSISTANT_LABEL = "Governance assistant"/);
assert.match(uiLanguage, /CLOSED_REQUESTS_LABEL = "Closed complete \/ Closed incomplete \/ Withdrawn"/);
assert.match(uiLanguage, /not_started: "Not started"[\s\S]*in_progress: "In progress"[\s\S]*waiting_on_submitter: "Waiting on the submitter"[\s\S]*on_hold_tfl: "On hold with the Task Force Lead"[\s\S]*decided: "Decided"/);
assert.match(registry, /Draft request, started|draftRequestTitle\(now\)/);
assert.match(answerFormat, /High relevance:[\s\S]*Medium relevance:[\s\S]*Low relevance:/);
assert.doesNotMatch(answerFormat, /High confidence:|Medium confidence:|Low confidence:/);
assert.doesNotMatch(teamPanel, /identity\.assistantName|identity\.assistantDescription|identity\.channels/);
assert.doesNotMatch(intakePanel, /identity\.assistantName|identity\.assistantDescription|identity\.channels/);

console.log("Verified fixed UXFile Advanced styling, backend-authenticated role routing, current submitter/reviewer behavior, and isolated task-force/admin workspaces.");

// --- "2 questions left" names the questions --------------------------------
// The list and the headline count MUST derive from the same expression. Two
// independent derivations of "what is outstanding" is how "0 questions left"
// came to sit next to two empty fields.
assert.match(outstanding, /state\.teamQuestions\.filter\(isOutstanding\)/);
assert.match(uiLanguage, /state\.teamQuestions\.filter\(isOutstanding\)/);
// Capped, or a chat message becomes the form again.
assert.match(outstanding, /const SHOWN = 3;/);
assert.match(outstanding, /and \{rest\} more in Form view/);
// The GOV Number's suggested value shows here, where it is actually asked.
assert.match(outstanding, /suggested: \$\{question\.defaultValue\}/);
// Both chats show it; only the team chat can navigate, because at
// CONFIRM_INTAKE the team form does not exist yet.
assert.match(teamChat, /<OutstandingQuestions/);
assert.match(teamChat, /onPick=\{onPickQuestion\}/);
assert.match(intakeChat, /<OutstandingQuestions/);
assert.doesNotMatch(intakeChat, /onPick=/);
// Selecting the owning team and scrolling to the field cannot share a frame —
// the field does not exist until the render after the team changes.
assert.match(teamForm, /focusQuestionId/);
assert.match(teamForm, /if \(owner && owner !== selectedTeamId\)/);
assert.match(teamForm, /if \(!field\) return;/);

// --- an expired session is not a service outage ---------------------------
// A 401 means the server has dropped this session. Retrying cannot fix it, so
// the client signs itself out and the route guard drops to login. Reporting
// it as "reconnecting" sent people to read logs about a healthy process, and
// the only button on screen re-issued the same doomed request forever.
assert.match(reviewerApi, /if \(res\.status === 401\) expireLocalSession\(\);/);
assert.match(reviewerApi, /export function expireLocalSession/);
// Both markers go, or the guard keeps admitting a browser the server rejects.
assert.match(reviewerApi, /clearUnifiedSession\(\);/);
assert.match(reviewerApi, /signOut\(\);/);
// 403 must NOT sign anyone out: that is a live session lacking permission for
// one thing, and logging them out over it would be a worse bug than this fix.
assert.doesNotMatch(reviewerApi, /403.{0,60}expireLocalSession/s);
// The command center distinguishes the two failures, and offers the action
// that actually resolves each.
assert.match(commandCenter, /const expired = .{0,60}status === 401/);
assert.match(commandCenter, /Your session expired\./);
assert.match(commandCenter, /The local GovHub service is reconnecting\./);
// Login says why it was reached, consumed once so it does not haunt later
// visits to a clean sign-in screen.
assert.match(login, /takeSessionNotice/);
assert.match(reviewerApi, /sessionStorage\.removeItem\(EXPIRY_NOTICE_KEY\)/);
// Polling a dead session every three seconds only delays the redirect.
assert.match(reviewerHooks, /status === 401 \? false : 3_000/);
