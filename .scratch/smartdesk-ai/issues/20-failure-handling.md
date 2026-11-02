# 20: Failure handling

**Priority:** P0 · **Spec:** AC-G1, AC-G2, AC-G8, AC-G10, AC-D7, stories 68–73 · **Decisions:** D-12

**What to build:** When something breaks, the Employee gets an honest, polite explanation and a way forward. Jira unreachable → explanation, a suggestion to try later, and the draft preserved. The model failing after retries and fallback → a clear message with the Session intact. Knowledge Base search unavailable → reported as temporary unavailability, never as "I don't know", with retry or Escalation offered. Status is never invented or stale.

**Blocked by:** 08, 09, 15

**Status:** ready-for-agent

- [ ] Jira unreachable during create, search or details → polite message and a suggestion to retry later; a creation draft is preserved
- [ ] The model failing after bounded retries and the optional fallback → clear message; Session and draft preserved; malformed output is never shown
- [ ] Retrieval infrastructure failure is distinguished from an Unanswered Question, and retry or Escalation is offered
- [ ] Startup fails clearly on missing settings (names only) or a missing or incompatible index
- [ ] Explicit timeouts on every external call are verified by tests
- [ ] Status is never invented, and stale data is never presented as current
- [ ] **UI:** failures are shown as a polite banner with working "Try again" and, where allowed, "Create a ticket" actions; no stack traces or internal details (AC-J4)
- [ ] Scripted failure tests through the Application Service, using the mock adapter and fake model with injected failures
- [ ] A locked index (another process using it) is reported as `IndexUnavailableError` with a clear message _(found in ticket 17)_

## Comments

**2026-11-01, UI design approved by Owner.** The functional UI items above were added from the approved interactive UI design; visual polish is ticket 35.

**2026-11-02, known limitation from ticket 17.** Opening the local Qdrant index while another process (for example a running Streamlit app) holds its lock raises a raw `RuntimeError` instead of `IndexUnavailableError`.
