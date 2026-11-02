# ADR-0001: Jira Software Cloud (Free) as the ticketing platform, GitHub Issues as fallback

- **Status:** **Accepted** (2026-11-02): V1–V9 passed against a real Jira Software Free site ([results](#validation-results-2026-11-02)); pending Owner review of ticket 04. Was Provisional (2026-10-31).
- **Decision log:** D-05

## Context

SmartDesk must create Tickets and report their status on an external platform (IK brief §2.2, §2.3). Ticket creation (20 marks) and the Ticket Status Check (15 marks) both depend on it, and the instructor notes identify ticketing authentication as the main delivery risk. The schedule is short (D-03), and the project is also a portfolio piece.

The platform must:
- create a Ticket with the required fields and return an ID and a link;
- find an Employee's Tickets by exact email;
- return status and Support Team comments;
- offer API access on a free tier.

Employees are not platform users (IK: no authentication; identified by email in conversation).

## Decision

1. Use **Jira Software Cloud (Free plan)** as the primary ticketing platform.
2. Use **GitHub Issues** (private repository) as the fallback if Jira fails validation.
3. SmartDesk talks to a **replaceable ticketing interface** with two adapters:
   - a **real Jira adapter**;
   - a **mock adapter** for automated tests. The mock must **not** stand in for the real integration in the final graded demonstration.
4. Ticket creation is only ever reachable through the explicit Employee-confirmation step (D-04).
5. All employee data in the KB, test data and demo is **fictional**.

## Update (2026-10-31, D-26): project layout and validation timing

- **One Jira project** (e.g. `SMARTDESK`) with an explicit IT/HR Category field. Two projects were evaluated and rejected: on the Free plan, project permissions, roles and issue-level security are not configurable, so separate projects would not separate IT and HR access ([Atlassian: Free plan permissions](https://confluence.atlassian.com/servicedeskcloud/project-permissions-roles-and-issue-level-security-in-free-plans-1097175961.html)). Migration path: paid plan or Jira Service Management with per-project permissions, then split projects behind the same ticketing interface.
- Default Jira workflow statuses.
- Manual setup happens before implementation; V1–V9 validation is the first implementation task. V5 must also cover **pagination** of search results.

## Validation checklist

Minimal checks against a real free Jira Software site. Run during the implementation phase unless an earlier feasibility test is explicitly approved.

| # | Check | Pass criteria |
|---|---|---|
| V1 | Authentication | Account email + API token from environment variables; an authenticated "current user" call succeeds; a bad token fails with a clear auth error. |
| V2 | Project setup | A project exists with the fields SmartDesk needs: summary, description, priority, a category (IT/HR), and an Employee-email field. Record which mechanism holds email and category (custom field, label or component). |
| V3 | Create | Creating an issue with all D-04 fields returns an issue key (e.g. `IT-12`); a browse link can be built from it and opens the issue. |
| V4 | Exact email match | Searching for `jane.doe@…` returns only Jane's Tickets: not `ajane.doe@…`, not `jane.doe@other…`. Case handling is defined and tested. |
| V5 | Multiple Tickets | Three Tickets for one email are all returned with key, title, status and last-updated time, and none belonging to other emails. |
| V6 | No Tickets | An email with no Tickets returns an empty result, not an error. |
| V7 | Status | After moving a Ticket to another workflow status in Jira, the API returns the new status name. |
| V8 | Support Team comments | A comment added in Jira is returned by the API with author and timestamp. The chosen visibility mechanism (D-07, OQ-15) reliably separates Employee-Visible Updates from other comments, and a comment with uncertain visibility is not shown. |
| V9 | Failure signals and reconciliation | Record what the API returns for an auth failure, an unknown project and a rate limit (D-12). Confirm a SmartDesk Reference can be stored on a Ticket and found by search, and observe how long search takes to reflect a newly created Ticket (ADR-0004). Check whether Jira offers any request-level idempotency. |

**Outcome rules:**
- All of V1–V8 pass → mark this ADR **Accepted**.
- V4 or V5 fails with the chosen email mechanism → try the alternative mechanism (custom field vs label), or filter results for an exact match inside the Jira adapter. If that still fails → switch to the GitHub Issues fallback.
- V1 or V3 fails and can't be fixed quickly → switch to the GitHub Issues fallback.

**Known risk for V4:** Jira's search on free-text fields is word-based "contains" matching, not exact matching, so exact email matching may need a label-based field or an exact-match filter in the adapter. To be confirmed in the spike. The current search endpoint must also be checked against Atlassian's documentation, since older search endpoints have been deprecated.

## Validation results (2026-11-02)

Run on the Owner's Jira Software Free site, project `SD` (team-managed, work type **Task**), with `uv run python -m smartdesk.tools.check_jira` (V1–V2, read-only) and the shared contract suite `SMARTDESK_LIVE_JIRA=1 uv run pytest tests/test_ticketing_contract.py` (V3–V9). The same suite runs against the in-memory mock in CI.

| # | Result | Evidence |
|---|---|---|
| V1 | **Pass** | Current-user call succeeds with email + API token from the environment; a wrong token is rejected as an authentication error. Finding: with a wrong token, project lookups return HTTP 404 rather than 401, so the adapter checks the login first when connecting. |
| V2 | **Pass** | Task form has the custom fields **Employee Email** (single-line text), **Support Category** (dropdown: IT, HR) and **SmartDesk Reference** (single-line text), plus Priority (Highest, High, Medium, Low, Lowest). The adapter finds the fields by name, so other sites work whatever their field IDs. |
| V3 | **Pass** | Creating a Task with all D-04 fields returns a key (`SD-n`) and a `/browse/SD-n` link; summary, Category and Priority read back correctly (D-13 Critical stored as Jira "Highest"). |
| V4 | **Pass** | Exact email match, ignoring case and surrounding spaces: look-alike addresses (`ajane.doe…@novatech.example`, `jane.doe…@other.example`) and the bare local part never match. Mechanism below (OQ-14). |
| V5 | **Pass** | Three Tickets for one email are all returned with key, title, status and last update, most recent first; paging one Ticket at a time returns each exactly once. |
| V6 | **Pass** | An email with no Tickets returns an empty result, not an error. |
| V7 | **Pass** | After moving a Ticket to In Progress, the API returns "In Progress" (status category `indeterminate`). |
| V8 | **Pass** | Of three comments, only the one starting with `[Employee update]` is returned, without the marker and with a timestamp; the internal note and an unbracketed "employee update" are hidden. Jira returns each comment's author, but SmartDesk deliberately doesn't pass it on: updates are shown as coming from the Support Team, so agents' names aren't exposed. Restricted comments (Jira `visibility` set) are hidden even with the marker; this is proven by offline tests, because the Free plan can't create restricted comments. Mechanism below (OQ-15). |
| V9 | **Pass** | SmartDesk Reference stored and found by exact match (trimmed, case-sensitive); observed search delay after creation about 0.5 s (one run, 5 Tickets; not a guarantee). Auth failure → `authentication`; unknown project → `misconfigured` (both live); HTTP 429 → `rate_limited` with the `Retry-After` seconds passed to the caller (offline tests, not triggered live). No request-level idempotency key was found for issue creation, so duplicates are prevented by ADR-0004's ledger and reconciliation by SmartDesk Reference, never by automatic resubmission. |

**Decisions recorded by this validation:**
- **OQ-14, email mechanism:** the Employee Email text field, stored lower-case. Jira's text search (a quoted-phrase `~` match on the field) only narrows the candidates; the adapter keeps a Ticket only if its stored email equals the requested one after trimming and lower-casing, so Tickets typed in by hand with odd capitals or spaces are still found. The SmartDesk Reference is compared exactly after trimming (SmartDesk generates it, so case matters).
- **OQ-15, comment visibility:** a comment is an Employee-Visible Update only if its text starts with `[Employee update]` (case-insensitive, after leading spaces); everything else, and any comment with a Jira visibility restriction, is hidden. **This is a demo convention, not a security control:** anyone who can comment in Jira can use the marker.
- **Search API:** `POST /rest/api/3/search/jql` with `nextPageToken` pagination (the older search endpoints are deprecated).
- **Reading needs the owner's email:** a Ticket that isn't the given Employee's, or a malformed key, is reported as not found; a malformed key never reaches a Jira URL.
- **A failed login is never "not found":** with a wrong or revoked token, Jira answers lookups with 404 and searches can come back empty. The adapter checks the login when it connects, and again before reporting "not found" or "no Tickets", so such failures surface as `authentication`.
- **Uncertain creates (ADR-0004):** a create is sent once and never retried. A failure before the request left (connection refused, DNS failure, connect timeout) is `unavailable`: certainly not created. A timeout or dropped connection after sending, a Jira server error, or a reply without a valid key is `uncertain`: the caller reconciles by SmartDesk Reference and never resubmits automatically. Reads failing the same way are `unavailable` and safe to retry.
- **Re-checking without new Tickets:** `SMARTDESK_LIVE_JIRA_REUSE=<run ID>` re-runs the live suite read-only against an earlier run's Tickets. On 2026-11-02 this re-check passed against SD-1 to SD-5 after the review fixes, creating, moving and commenting on nothing.

**Test Tickets created (fictional, kept, not deleted automatically):** `SD-1`, `SD-2`, `SD-3` (one fictional Employee), `SD-4`, `SD-5` (look-alike decoy addresses). All have titles starting "[SmartDesk validation]" and `@novatech.example` / `@other.example` emails; no sensitive HR content.

## Consequences

- Because the Employee is not a Jira user, every Ticket created through the API shows the API-token owner as reporter. The Employee is identified by the stored email field. This is documented.
- **Privacy limitation:** the Employee's email is unverified (IK requires no authentication). Anyone who types an email address can see that address's Tickets and their Support Team comments. This is an accepted, documented limitation of the capstone scope, mitigated by using fictional data only. A production system would need verified identity (e.g. SSO or a one-time code) before showing Ticket details.
- The GitHub Issues fallback only has open/closed natively (richer statuses need labels), and its repository must be private so Employee emails aren't exposed.
- Free-plan limits and API behaviour change; they are checked against current Atlassian documentation during validation.

## Alternatives considered

- **Jira Service Management (JSM):** a strong domain fit (customers, raise-on-behalf-of, public vs internal comments), but customer, request-type and portal setup is too risky for the schedule. Documented as an *alternative* worth evaluating, not an assumed production upgrade path.
- **GitHub Issues as primary:** lowest setup risk, but weak help-desk realism, weak email search and minimal statuses. Kept as fallback.
- **Notion:** clean email filtering, but weaker help-desk realism, page-URL-only identifiers and awkward comments.
- **Linear, Asana, Trello:** no advantage over Jira for this use case.
