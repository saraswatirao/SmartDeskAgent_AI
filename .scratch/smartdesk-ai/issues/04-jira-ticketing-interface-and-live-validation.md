# 04: Jira ticketing interface and live validation

**Priority:** P0 · **Spec:** AC-C6, AC-D1, AC-D2, AC-D6, AC-G4 (reference field) · **Decisions:** D-05, D-06, D-26, ADR-0001, ADR-0002, VT-01

**What to build:** A replaceable ticketing interface with a real Jira Cloud adapter (direct REST API) and an in-memory mock adapter, both proven by one shared contract test suite. Against the Owner's real Jira Free site, the suite creates a Ticket, finds Tickets by exact email (with pagination), finds a Ticket by SmartDesk Reference, and reads status and Employee-Visible Updates.

**Blocked by:** 01. External prerequisite: the Owner's manual Jira setup is complete (site, project, fields, and an API token stored only in the local environment).

**Status:** ready-for-agent

- [ ] Interface operations: create Ticket, find by exact email (paginated), find by SmartDesk Reference, get details (status, last update, link), get Employee-Visible Updates
- [ ] The mock adapter passes the full contract suite in CI
- [ ] The live contract run (on demand only, never in CI) passes V1–V9 from ADR-0001, and the results are recorded
- [ ] The exact-email mechanism is chosen and recorded (OQ-14): no partial or different-domain matches
- [ ] The comment-visibility mechanism is chosen and recorded (OQ-15): uncertain visibility is hidden
- [ ] A SmartDesk Reference can be stored and searched; the observed search-index delay is recorded
- [ ] ADR-0001 is updated to Accepted, or the GitHub Issues fallback is triggered and recorded
