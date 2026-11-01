# 09: Ticket Status Check

**Priority:** P0 · **Spec:** AC-D1 – AC-D7, AC-G9 (basic), stories 37–49 · **Decisions:** D-07, D-26

**What to build:** An Employee asks about their Tickets. SmartDesk uses the Session email (asking only if it's missing), retrieves all Tickets that exactly match it, and either shows the one unambiguous match directly or lists them (ID, title, status, last update) for the Employee to choose. Details show the actual Jira status with a plain-language explanation, the link, and Employee-Visible Updates. If comments can't be loaded, the verified status is still shown and the missing updates are disclosed.

**Blocked by:** 04, 06

**Status:** ready-for-agent

- [ ] The Intent Classifier adds the Ticket Status Check label
- [ ] Exact-email retrieval includes Tickets created outside SmartDesk; resolved and closed Tickets are included when relevant
- [ ] An unambiguous specific reference goes straight to details; otherwise a list is shown; an uncertain match is never picked silently
- [ ] A limited initial list is shown, with the remaining results retrievable (API pagination); selections like "the second one" work
- [ ] No Tickets: a clear message; a Ticket offer only if the Employee describes an unresolved issue or asks for one
- [ ] Only Employee-Visible Updates are shown; uncertain visibility is hidden
- [ ] Comments unavailable: the verified status is shown, with a note that updates couldn't be loaded
- [ ] Scripted tests against the mock adapter; a live manual check against Jira
