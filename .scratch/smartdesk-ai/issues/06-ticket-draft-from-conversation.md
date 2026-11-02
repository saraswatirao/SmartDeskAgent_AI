# 06: Ticket Draft from conversation

**Priority:** P0 · **Spec:** AC-C2, AC-C7, AC-C9 (drafting), AC-F1, stories 22–28 · **Decisions:** D-04, D-13, D-20, ADR-0006

**What to build:** An Employee asks for a Ticket. SmartDesk asks for their email only if the Session doesn't have it, then shows a Ticket Draft card (email, title, a description summarising the conversation, Category, and priority defaulting to Medium). The Employee can edit any field or cancel. Nothing is created yet. This ticket extends the Intent Classifier from ticket 15 with the ticket-related labels and adds draft handling to the graph.

**Blocked by:** 04, 05, 15, 17 (re-ordered 2026-11-01: ticket 15 introduces the Intent Classifier; ticket 17 records Escalation offers)

**Status:** done (2026-11-02, approved by Owner)

- [x] The Intent Classifier (introduced in ticket 15) gains structured labels for: email provided or changed, draft edit, draft cancel (the Ticket request label exists from ticket 17)
- [x] Accepting an Escalation Offer recorded by ticket 17, or making an explicit Ticket request, starts the Ticket Draft, pre-filled from the offer's Unresolved Request: the original request, its unanswered parts and the troubleshooting follow-ups (including after a Partial Answer or failed self-service guidance); plain confirmations such as "yes" never appear in the description _(moved from ticket 17)_
- [x] The description summarises the conversation (D-04), so a follow-up such as "can they be carried forward?" is written out with its subject; the Employee reviews it in the draft _(instructed and reviewed; wording quality measured in ticket 21)_
- [x] Accepting an offer only starts a draft; nothing is created until the Employee confirms the current draft version (ticket 07)
- [x] The email is asked at most once per Session, and its format is validated
- [x] The draft title and description are generated from the conversation; a clarifying question is asked only when important information is missing
- [x] Category follows the D-13 mapping; an ambiguous Category is editable in the draft; priority defaults to Medium _(mapping applied by the draft writer's instructions; accuracy measured in ticket 21)_
- [x] Each draft has a stable draft ID and a version; any edit increments the version
- [x] Cancel discards the draft, and the mock adapter shows that nothing was created
- [x] **UI:** the Application Service returns presentation-ready parts (an Escalation offer and a Ticket Draft card) besides text; the UI only renders them (AC-J2)
- [x] **UI:** quick-reply buttons on the Escalation offer ("Yes, create a ticket" / "No, thanks") call a working Application Service action with the same effect as typing the reply; buttons are shown only on the latest turn and a browser refresh never re-sends them
- [x] **UI:** Ticket Draft card showing email, title, description, Category and priority (default Medium), with Edit opening an inline form and Cancel calling the service's cancel action, both bound to the draft ID and version (AC-J3)
- [x] **UI:** the Session's Employee email is shown in the sidebar once known
- [x] Scripted-conversation tests at the Application Service cover draft creation, edit and cancel
- [x] Accepting an Escalation Offer goes straight to the Ticket Draft, with no second offer _(limitation from ticket 17)_

## Comments

**2026-11-01, UI design approved by Owner.** The functional UI items above were added from the approved interactive UI design; visual polish is ticket 35.

**2026-11-02, known limitation from ticket 17.** Until this ticket lands, saying yes to an Escalation Offer is answered with a second offer (`TICKET_REQUEST_OFFER_TEXT`). This ticket replaces that with the Ticket Draft.

**2026-11-02, implemented, reviewed and critical fixes applied; awaiting Owner review.**
- New `drafting/` package: Draft Manager rules (`models.py`), email rules (`emails.py`), draft writer and typed-edit reader (`generation.py`), and the drafting conversation (`flow.py`). Graph state adds the email, the active draft and a pending Ticket question; the service adds `accept_offer`, `decline_offer`, `edit_draft`, `cancel_draft` and `session_view`; the UI adds offer buttons, a draft card with an edit form (email, title, description, Category, priority) and the email in the sidebar. Confirm is shown disabled until ticket 07.
- Safeguards (Owner): drafts restate only the Employee; code removes other people's emails, sentences restating the Employee's email, filler, and sensitive asides in IT drafts; the model never rewrites a shown draft; every change is a new version and is reported; card edits that are blank, too long or invalid are refused out loud; stale cards are refused.
- Review fixes: the "what should the ticket be about?" reply now goes through the classifier (cancel and unrelated questions work) and lapses after one message; only the direct reply to the email question skips the classifier; "why do you need my email?" keeps the original request; no Escalation Offer while a draft is open; decline checks for an open offer; card text is shown literally (no Markdown injection).
- Deferred: a second request while a draft is open shows the existing draft; the D-11 "finish or replace" choice is ticket 19. Category correctness (D-13) and follow-up wording are prompt-driven and go to the Evaluation Set (ticket 21). Priority stays Medium until the rubric (ticket 26).

**Validation:** 272 tests pass, 13 live tests skipped; Ruff, format and Pyright clean. Real-model scenarios: offer → email → draft; typed and card edits; email change; unrelated question with the draft kept; Partial Answer and failed self-service carried into the draft; sensitive asides removed from an IT draft while an HR draft keeps the medical certificate it needs; bare request → one question → draft; cancel at the question; nothing created in any run.

**2026-11-02, closed (Owner approved).** Limitations stay with their tickets: model-dependent privacy and wording safeguards (21, and Sensitive Disclosures in 18); real creation safety (07); finish-or-replace for a second draft (19); priority rubric (26).
