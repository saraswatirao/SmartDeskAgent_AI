# 06: Ticket Draft from conversation

**Priority:** P0 · **Spec:** AC-C2, AC-C7, AC-C9 (drafting), AC-F1, stories 22–28 · **Decisions:** D-04, D-13, D-20, ADR-0006

**What to build:** An Employee asks for a Ticket. SmartDesk asks for their email only if the Session doesn't have it, then shows a Ticket Draft card (email, title, a description summarising the conversation, Category, and priority defaulting to Medium). The Employee can edit any field or cancel. Nothing is created yet. This ticket extends the Intent Classifier from ticket 15 with the ticket-related labels and adds draft handling to the graph.

**Blocked by:** 04, 05, 15 (re-ordered 2026-11-01: ticket 15 introduces the Intent Classifier)

**Status:** ready-for-agent

- [ ] The Intent Classifier (introduced in ticket 15) gains structured labels for: Ticket request, email provided or changed, draft edit, draft cancel
- [ ] The email is asked at most once per Session, and its format is validated
- [ ] The draft title and description are generated from the conversation; a clarifying question is asked only when important information is missing
- [ ] Category follows the D-13 mapping; an ambiguous Category is editable in the draft; priority defaults to Medium
- [ ] Each draft has a stable draft ID and a version; any edit increments the version
- [ ] Cancel discards the draft, and the mock adapter shows that nothing was created
- [ ] Scripted-conversation tests at the Application Service cover draft creation, edit and cancel
