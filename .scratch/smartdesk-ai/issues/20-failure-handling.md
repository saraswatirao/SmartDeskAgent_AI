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
- [ ] Scripted failure tests through the Application Service, using the mock adapter and fake model with injected failures
