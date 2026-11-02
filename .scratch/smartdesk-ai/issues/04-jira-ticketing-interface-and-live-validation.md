# 04: Jira ticketing interface and live validation

**Priority:** P0 · **Spec:** AC-C6, AC-D1, AC-D2, AC-D6, AC-G4 (reference field) · **Decisions:** D-05, D-06, D-26, ADR-0001, ADR-0002, VT-01

**What to build:** A replaceable ticketing interface with a real Jira Cloud adapter (direct REST API) and an in-memory mock adapter, both proven by one shared contract test suite. Against the Owner's real Jira Free site, the suite creates a Ticket, finds Tickets by exact email (with pagination), finds a Ticket by SmartDesk Reference, and reads status and Employee-Visible Updates.

**Blocked by:** 01. External prerequisite: the Owner's manual Jira setup is complete (site, project, fields, and an API token stored only in the local environment).

**Status:** done (2026-11-02, approved by Owner)

- [x] Interface operations: create Ticket, find by exact email (paginated), find by SmartDesk Reference, get details (status, last update, link), get Employee-Visible Updates
- [x] The mock adapter passes the full contract suite in CI
- [x] The live contract run (on demand only, never in CI) passes V1–V9 from ADR-0001, and the results are recorded
- [x] The exact-email mechanism is chosen and recorded (OQ-14): no partial or different-domain matches
- [x] The comment-visibility mechanism is chosen and recorded (OQ-15): uncertain visibility is hidden
- [x] A SmartDesk Reference can be stored and searched; the observed search-index delay is recorded
- [x] ADR-0001 is updated to Accepted, or the GitHub Issues fallback is triggered and recorded

## Comments

**2026-11-02, implemented and validated; awaiting Owner review.**
- Owner decisions: Q1a email in the Employee Email text field with an exact, case-insensitive filter in the adapter (OQ-14); Q2a `[Employee update]` marker as a demo convention, not a security guarantee (OQ-15); Q3a priority mapping Low/Medium/High → same, Critical → Highest; Q4a about six fictional test Tickets allowed, kept and not deleted.
- Code: `ticketing/models.py` (the `Ticketing` interface, data types, `normalise_email`, marker parsing), `ticketing/mock.py` (in-memory adapter), `ticketing/jira.py` (Jira adapter, fields found by name), `ticketing/jira_client.py` (REST client, no retries, privacy-safe errors), `tools/check_jira.py` (read-only V1–V2), new `SMARTDESK_JIRA_*` settings in `config.py` and `.env.example`.
- Reading a Ticket or its updates needs the owner's email; another Employee's Ticket is reported as not found. The interface has no status-change or comment operations; those exist only in the contract tests' simulated Support Team.
- Tests: `tests/test_ticketing_contract.py` (12 contract checks; mock in CI, live on demand) and `tests/test_jira_adapter.py` (client errors, escaping, ADF, marker, field discovery, settings).

**Validation:** 197 tests pass, 13 live tests skipped by default; Ruff, format and Pyright clean. Live run: V1–V9 all pass (see ADR-0001 results). One finding fixed: a wrong token makes Jira answer project lookups with 404, so the adapter checks the login first. Test Tickets created and kept: SD-1, SD-2, SD-3, SD-4, SD-5 (record in `var/jira-validation/`, git-ignored). Rate limiting was not triggered live (mapped and unit-tested).

**2026-11-02, review fixes 1-8 applied (Owner approved); awaiting Owner approval to close.**
1. A failed login is never "not found": the adapter re-checks the login before reporting not found or no Tickets (404s and empty searches), and when connecting.
2. New interface kind `uncertain` for a create that may have happened (timeout or dropped connection after sending, 5xx, or a reply without a valid key); a failure before sending stays `unavailable`. Creates are never retried. `retry_after` passes Jira's wait time to callers.
3. Every Jira response is read defensively: unexpected shapes become `unavailable` (reads) or `uncertain` (create); comment paging works without totals; timestamps must carry a timezone; search, comment and field paging are bounded.
4. Ticket keys are checked (`SD-<n>` for the configured project) before any URL is built; `connect` checks the project key.
5. Docs and code agree: References compared exactly after trimming; unknown project is `misconfigured`; ADR states author names are deliberately not shown.
6. Emails, the token and Ticket content are left out of printed records (`repr`).
7. Deterministic tests with a simulated Jira: failure before send, timeout after send, malformed create responses, one request per create, multi-page search with look-alikes and token hand-off, bounded search, comment visibility (restricted, unmarked, marker not at the start) across pages with and without totals, login re-checks, malformed keys, hand-made Tickets with odd email formatting.
8. Clean-ups: public `adf` and `jql_phrase`, shared `page_values`, one logging path for every Jira call, live fixture with try/finally and an absolute records path, read-only re-check mode with a desk that refuses writes.

**Validation:** 231 tests pass, 13 live tests skipped by default; Ruff, format and Pyright clean. Read-only live re-check against SD-1 to SD-5 (`SMARTDESK_LIVE_JIRA_REUSE`): 13 of 13 pass, with no Tickets created, moved or commented. `check_jira`: V1 pass, V2 listed.

**2026-11-02, closed (Owner approved).**
