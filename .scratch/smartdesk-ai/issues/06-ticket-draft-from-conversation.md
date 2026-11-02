# 06: Ticket Draft from conversation

**Priority:** P0 · **Spec:** AC-C2, AC-C7, AC-C9 (drafting), AC-F1, stories 22–28 · **Decisions:** D-04, D-13, D-20, ADR-0006

**What to build:** An Employee asks for a Ticket. SmartDesk asks for their email only if the Session doesn't have it, then shows a Ticket Draft card (email, title, a description summarising the conversation, Category, and priority defaulting to Medium). The Employee can edit any field or cancel. Nothing is created yet. This ticket extends the Intent Classifier from ticket 15 with the ticket-related labels and adds draft handling to the graph.

**Blocked by:** 04, 05, 15, 17 (re-ordered 2026-11-01: ticket 15 introduces the Intent Classifier; ticket 17 records Escalation offers)

**Status:** ready-for-agent

- [ ] The Intent Classifier (introduced in ticket 15) gains structured labels for: email provided or changed, draft edit, draft cancel (the Ticket request label exists from ticket 17)
- [ ] Accepting an Escalation Offer recorded by ticket 17, or making an explicit Ticket request, starts the Ticket Draft, pre-filled from the offer's Unresolved Request: the original request, its unanswered parts and the troubleshooting follow-ups (including after a Partial Answer or failed self-service guidance); plain confirmations such as "yes" never appear in the description _(moved from ticket 17)_
- [ ] The description summarises the conversation (D-04), so a follow-up such as "can they be carried forward?" is written out with its subject; the Employee reviews it in the draft
- [ ] Accepting an offer only starts a draft; nothing is created until the Employee confirms the current draft version (ticket 07)
- [ ] The email is asked at most once per Session, and its format is validated
- [ ] The draft title and description are generated from the conversation; a clarifying question is asked only when important information is missing
- [ ] Category follows the D-13 mapping; an ambiguous Category is editable in the draft; priority defaults to Medium
- [ ] Each draft has a stable draft ID and a version; any edit increments the version
- [ ] Cancel discards the draft, and the mock adapter shows that nothing was created
- [ ] **UI:** the Application Service returns presentation-ready parts (an Escalation offer and a Ticket Draft card) besides text; the UI only renders them (AC-J2)
- [ ] **UI:** quick-reply buttons on the Escalation offer ("Yes, create a ticket" / "No, thanks") call a working Application Service action with the same effect as typing the reply; buttons are shown only on the latest turn and a browser refresh never re-sends them
- [ ] **UI:** Ticket Draft card showing email, title, description, Category and priority (default Medium), with Edit opening an inline form and Cancel calling the service's cancel action, both bound to the draft ID and version (AC-J3)
- [ ] **UI:** the Session's Employee email is shown in the sidebar once known
- [ ] Scripted-conversation tests at the Application Service cover draft creation, edit and cancel
- [ ] Accepting an Escalation Offer goes straight to the Ticket Draft, with no second offer _(limitation from ticket 17)_

## Comments

**2026-11-01, UI design approved by Owner.** The functional UI items above were added from the approved interactive UI design; visual polish is ticket 35.

**2026-11-02, known limitation from ticket 17.** Until this ticket lands, saying yes to an Escalation Offer is answered with a second offer (`TICKET_REQUEST_OFFER_TEXT`). This ticket replaces that with the Ticket Draft.
