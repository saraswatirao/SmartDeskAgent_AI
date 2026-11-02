# 35: [P1] UI visual polish

**Priority:** P1 · **Spec:** stories 92–95, AC-J2, AC-J4 · **Decisions:** D-23

**What to build:** The Streamlit UI looks and feels professional: a welcome screen, a sidebar, expandable Citations, honest staged progress and a consistent theme. Functional UI elements (offer buttons, draft and result cards, status cards, failure banners) are built in tickets 06–09 and 20; this ticket is visual polish only.

**Blocked by:** 09 (re-prioritised 2026-11-02 by the Owner: right after tickets 07–09, before the rest of the P0 path; originally after 23)

**Status:** ready-for-agent

- [ ] Welcome screen for an empty conversation, with starter-question chips that send their text through the Application Service like a typed message
- [ ] Sidebar: New Conversation, what SmartDesk can help with (IT, HR, Onboarding, Payroll), a note that SmartDesk can't see personal records or act on company systems, plus the slots for the email (ticket 06) and "Check my tickets" (ticket 09)
- [ ] Expandable Citations: a "Sources (n)" expander per answer listing document title, document ID and section
- [ ] Staged progress that reflects the operations actually running (for example understanding, searching the Knowledge Base, writing a cited answer), reported by the Application Service through an optional progress callback; with no callback, one honest spinner remains
- [ ] Consistent theme via `.streamlit/config.toml`; layout works on a narrow window
- [ ] No intent labels, coverage, prompts, logs or traces are ever shown (AC-J4)
- [ ] Application Service tests for the progress callback; a manual UI review checklist

## Comments

**2026-11-01, created from the approved interactive UI design (Owner).** Visual polish only; reuses the existing Application Service and approved architecture. Not started before ticket 17 and the mandatory workflows are finished.

**2026-11-02, re-prioritised (Owner).** Next priorities are tickets 07–09, followed immediately by this ticket for a substantial, professional, interactive UI improvement.
