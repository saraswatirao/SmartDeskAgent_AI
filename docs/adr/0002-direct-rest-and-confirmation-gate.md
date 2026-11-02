# ADR-0002: Direct Jira REST API behind a ticketing interface; Ticket creation gated by application code

- **Status:** Accepted (2026-10-31)
- **Decision log:** D-06
- **Depends on:** ADR-0001 (provisional Jira choice)

## Context

IK allows a direct API or an MCP server for ticketing (the FAQ asks for MCP setup to be documented in the README), and it requires explicit Employee confirmation before any Ticket is created (§2.2.2, mandatory). If the LLM is given raw ticketing tools, nothing *structurally* prevents it from creating a Ticket without confirmation; the rule would rest only on the prompt.

## Decision

1. SmartDesk calls the **Jira REST API directly** from a Jira adapter.
2. The adapter sits behind a **replaceable ticketing interface** (create Ticket, find Tickets by email, get Ticket status and comments). The interface and adapters are **independent of the orchestration framework**.
3. A **mock adapter** implements the same interface for automated tests. The graded flows and demo use the real Jira adapter.
4. **The LLM never has unrestricted access to Ticket creation.** The agent may *propose* a Ticket Draft; application code calls create only when the Employee has explicitly and unambiguously confirmed the *latest* draft (D-04). This gate is enforced in code, not by prompt instructions.
5. **MCP** is a possible future extension (another adapter behind the same interface). It is not part of the initial implementation and not a required dependency.

## Amendment (2026-10-31, D-23): version-bound confirmation

- Each Ticket Draft has a stable identifier and a version. The gate accepts a confirmation only for the currently pending, unchanged draft version; an edit or email change invalidates earlier approvals.
- The UI's Confirm button and typed confirmation both call the same gate.
- Repeated clicks or confirmations never create duplicate Tickets; uncertain outcomes follow ADR-0004.

## Implementation note (2026-11-02, ticket 07)

- `drafting/gate.py` holds `ConfirmationGate`, the only caller of `Ticketing.create_ticket`; a suite-wide test gate fails any test that creates a Ticket any other way (AC-C10).
- Typed confirmation is accepted only right after SmartDesk displayed that exact draft version; otherwise the draft is shown again. A confirmation with a change is an edit.
- Before dispatch, the attempt claims the draft in the creation ledger (in memory now, SQLite in ticket 08), so double clicks, repeated confirmations and concurrent calls dispatch at most once. An uncertain outcome is looked up once by SmartDesk Reference and otherwise stays locked, never retried (ADR-0004).

## Consequences

- The confirmation requirement holds even if the LLM misbehaves or is prompt-injected: the create call is unreachable without a recorded confirmation of the current draft.
- Graders run nothing extra: no MCP server and no OAuth flow. Configuration is environment variables only.
- Request and response mapping for a handful of Jira calls is written and tested by us.
- Switching to GitHub Issues (ADR-0001 fallback) or adding an MCP adapter is a contained change.

## Alternatives considered

- **MCP server (Atlassian hosted or community):** current and extensible, but adds a process or OAuth flow for graders, depends on third-party behaviour, is harder to mock, and exposes create operations to the LLM unless they are stripped out.
- **LLM tool calling directly against Jira, with the confirmation rule in the prompt:** simplest, but the mandatory confirmation would rest on prompt compliance alone.
