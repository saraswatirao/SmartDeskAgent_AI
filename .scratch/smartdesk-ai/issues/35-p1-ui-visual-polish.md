# 35: [P1] UI visual polish

**Priority:** P1 · **Spec:** stories 92–95, AC-J2, AC-J4 · **Decisions:** D-23

**What to build:** The Streamlit UI looks and feels professional: a welcome screen, a sidebar, expandable Citations, honest staged progress and a consistent theme. Functional UI elements (offer buttons, draft and result cards, status cards, failure banners) are built in tickets 06–09 and 20; this ticket is visual polish only.

**Blocked by:** 09 (re-prioritised 2026-11-02 by the Owner: right after tickets 07–09, before the rest of the P0 path; originally after 23)

**Status:** done (Owner approved 2026-11-03)

- [x] Welcome screen for an empty conversation, with starter-question chips that send their text through the Application Service like a typed message
- [x] Sidebar: New Conversation, what SmartDesk can help with (IT, HR, Onboarding, Payroll), a note that SmartDesk can't see personal records or act on company systems, plus the slots for the email (ticket 06) and "Check my tickets" (ticket 09)
- [x] Expandable Citations: a "Sources (n)" expander per answer listing document title, document ID and section
- [x] Staged progress that reflects the operations actually running (for example understanding, searching the Knowledge Base, writing a cited answer), reported by the Application Service through an optional progress callback; with no callback, one honest spinner remains
- [x] Consistent theme via `.streamlit/config.toml`; layout works on a narrow window (narrow-window rules in place and AppTest-covered; a browser re-check at narrow width is deferred, see the review comment)
- [x] No intent labels, coverage, prompts, logs or traces are ever shown (AC-J4)
- [x] Application Service tests for the progress callback; a manual UI review checklist (done as the Owner's screen-by-screen review against `design/`; no separate checklist file)

## Comments

**2026-11-01, created from the approved interactive UI design (Owner).** Visual polish only; reuses the existing Application Service and approved architecture. Not started before ticket 17 and the mandatory workflows are finished.

**2026-11-02, re-prioritised (Owner).** Next priorities are tickets 07–09, followed immediately by this ticket for a substantial, professional, interactive UI improvement.

**2026-11-02, implemented from the approved design canvas (including the Owner's welcome-copy and starter-question edits); awaiting Owner visual review. Not closed.**
- `ui/streamlit_app.py` rewritten as small render functions over the Application Service only: sidebar (brand, New conversation, Chat / My tickets, email, help areas, privacy note), header with the always-visible Live Jira / Mock / not-configured badge, chat column (welcome screen with category cards and starter questions, Employee and SmartDesk messages, "Sources (n)" expander, offer bar), workspace column (draft card with Confirm / Edit / Cancel, result and uncertain cards, ticket list with status labels and "View", details with update timeline, a "Refresh" card instead of a stale list, empty state). Stacks on narrow windows.
- Edit dialog (`st.dialog`) opened from UI state, so it survives reruns and never edits an outdated version.
- Real progress steps: `ApplicationService.reporting_progress` (a context variable, safe across Sessions) and `orchestrator/progress.py`; the graph reports each step as it starts.
- Styling: `.streamlit/config.toml` theme plus `ui/smartdesk.css`, which targets only our `sd-*` classes and keyed containers (`st-key-sd-*`), never internal test IDs; palette in CSS custom properties; AA contrast, 44 px targets, text on every status label. All untrusted text is escaped (`ui/components.py`).
- Backend unchanged apart from the optional progress callback.

**Validation:** 366 tests pass (13 live skipped); Ruff, format and Pyright clean. New: `tests/test_progress.py` (5) and `tests/test_ui.py` (14 AppTest tests: welcome, starter question, decline, draft card, edit dialog, confirm and result card, cancel, certain failure, uncertain card and Check again, unexpected-failure banner, status list and details, sidebar tickets button, no internals shown, hostile ticket text escaped).


**2026-11-02, reworked screen by screen against `design/` (DESIGN.md and the four `*.dc.html` mockups); each screen provisionally approved by the Owner. Not closed.**
- Welcome: one centred column, no workspace; sidebar fixed at 272 px with the help areas; composer styled per the design. Vertical spacing slightly tighter than the mockup (Owner's choice) so the header and ticketing badge stay visible at 1440×900.
- Conversation, Draft and Status: the chat column and a full-height workspace panel scroll on their own under the header; replies that show a draft, a ticket list or ticket details show only their lead plus a pointer to the workspace (earlier ones collapse into "… shown at the time"). Presentation only: backend wording unchanged.
- Progress shows only steps that have started (no predicted steps). Workspace shows loading, empty and "couldn't reach Jira" notices for ticket lookups.
- Accepted differences: Streamlit dialog width and close button, brand offset under Streamlit's sidebar control, backend wording in the chat.

**2026-11-02, SD-9 investigation (Owner asked; SD-9 left unchanged).** SD-9 was created by a Confirm on a version-1 draft at 00:39:31 UTC, a single clean creation in the ledger. The app's event log shows it happened in the same SmartDesk Session the agent had used for the Draft-screen walkthrough, after that walkthrough had cancelled its own draft: two ticket lookups, a new typed ticket request (new draft), an unchanged dialog save, Confirm, then a details lookup. The agent's transcript has no tool calls between 00:35 and 00:43 UTC, so the clicks were made by a person in that browser tab, not by the automation. **Remaining uncertainty:** who made the clicks and what was typed can't be determined; conversation checkpoints are in memory only (D-24) and were discarded at the next server restart, and logs never record content. The Confirm path was re-verified: version-keyed button → `confirm_draft(draft_id, version)` → `check_current` → `ConfirmationGate.confirm` (ledger claim before sending); a new UI test replays a Confirm for an already-confirmed version and gets no second ticket.

**2026-11-02, two-axis review (Standards and Spec); critical fixes only, per the Owner.**
- Fixed (critical against the ticket's rules): progress no longer claims work that didn't run (creating and checking are reported by the confirmation gate as it acts; drafting only when a draft is written; edits say "Updating"; cancel and decline report no step); mock mode no longer mentions Jira in progress, the "Checked … at" stamp or the workspace notices; collapsing the sidebar no longer leaves an empty 272 px strip.
- Deferred (not critical): hex colours outside the custom properties; the CSS header doesn't list every Streamlit-structure selector (each has an inline comment and degrades gracefully); the welcome strip's "Check my tickets" shows when ticketing is off; the workspace's empty and error notices key off the backend's reply wording; a click while an action runs can interrupt that action (no duplicate is possible); workspace narrower than 320 px between about 900 and 1200 px wide; narrow-window layout not re-verified in a browser; `test_ui.py` reads AppTest internals for container keys; the "Chat" nav label versus the glossary's "Session"; no separate manual UI review checklist file (the Owner reviewed each screen).
- Validation: 382 tests pass (13 live skipped); Ruff, format and Pyright clean.

**2026-11-03, closed.** Owner approved the final UI. Secret and privacy scan of the committed files passed (no keys, tokens, real site names or real emails). Committed locally; not pushed.
