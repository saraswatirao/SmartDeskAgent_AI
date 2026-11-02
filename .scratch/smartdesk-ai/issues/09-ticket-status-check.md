# 09: Ticket Status Check

**Priority:** P0 · **Spec:** AC-D1 – AC-D7, AC-G9 (basic), stories 37–49 · **Decisions:** D-07, D-26

**What to build:** An Employee asks about their Tickets. SmartDesk uses the Session email (asking only if it's missing), retrieves all Tickets that exactly match it, and either shows the one unambiguous match directly or lists them (ID, title, status, last update) for the Employee to choose. Details show the actual Jira status with a plain-language explanation, the link, and Employee-Visible Updates. If comments can't be loaded, the verified status is still shown and the missing updates are disclosed.

**Blocked by:** 04, 06

**Status:** done (2026-11-02, approved by Owner)

- [x] The Intent Classifier adds the Ticket Status Check label
- [x] Exact-email retrieval includes Tickets created outside SmartDesk; resolved and closed Tickets are included when relevant
- [x] An unambiguous specific reference goes straight to details; otherwise a list is shown; an uncertain match is never picked silently
- [x] A limited initial list is shown, with the remaining results retrievable (API pagination); selections like "the second one" work
- [x] No Tickets: a clear message; a Ticket offer only if the Employee describes an unresolved issue or asks for one
- [x] Only Employee-Visible Updates are shown; uncertain visibility is hidden
- [x] Comments unavailable: the verified status is shown, with a note that updates couldn't be loaded
- [x] **UI:** a sidebar "Check my tickets" button calls a working Application Service action (the same as asking in chat)
- [x] **UI:** ticket status cards (key, title, actual Jira status, last update) with a "View details" action; details show the status, its plain-language explanation, the link and Employee-Visible Updates
- [x] Scripted tests against the mock adapter; a live manual check against Jira _(read-only through the service, then the Owner's end-to-end UI run on 2026-11-02)_

## Comments

**2026-11-01, UI design approved by Owner.** The functional UI items above were added from the approved interactive UI design; visual polish is ticket 35.

**2026-11-02, implemented, reviewed (with ticket 08) and review fixes applied; awaiting Owner close.**
- `status/flow.py`: a new `status_check` intent; the Session email is reused or asked once (only the direct reply skips the classifier); Tickets are read live by exact email (Tickets made by hand in Jira included, resolved ones not excluded).
- Choosing: one Ticket, a key in the configured project, or a topic matching exactly one title across all pages goes to details; otherwise a numbered list of 5 with "show more". Only clear choices pick from the list ("2", "number 3", "the second one", "the last one"); numbers in ordinary sentences don't. The list is kept while viewing a Ticket.
- Details: Jira's actual status with a plain-language explanation, link, Employee-Visible Updates; updates that fail to load are disclosed (AC-G9). Failures are never shown as "no Tickets". No Tickets plus a described problem gets an Escalation Offer (AC-D4). Ticket text is escaped in replies. Status cards show when they were read and only on the turn that read them (AC-D7); an email change clears the old list (D-11).
- UI: "Check my tickets" in the sidebar, status cards with "View details", "Show more", a details card.

**Validation:** 347 tests pass (13 live skipped); Ruff, format and Pyright clean. Read-only live check against Jira: SD-1..SD-3 listed newest first with real statuses; "the second one" opened SD-1 (In Progress, with explanation); another email's SD-6 was not found.

**2026-11-02, closed (Owner approved after an end-to-end UI run: Ticket created through the UI and verified in Jira).**
