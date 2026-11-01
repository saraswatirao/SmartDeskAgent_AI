# ADR-0004: No automatic resubmission after an uncertain Ticket creation

- **Status:** Accepted (2026-10-31)
- **Decision log:** D-12
- **Related:** ADR-0001 (Jira), ADR-0002 (confirmation gate), D-04

## Context

A create request to Jira can time out after Jira has already received it. The Ticket may or may not exist. A blind retry risks a duplicate Ticket; doing nothing leaves the Employee unsure. Jira's search may also be eventually consistent, so a search that finds nothing immediately after a create does not prove the Ticket wasn't created. We are not aware of a native Jira request-level idempotency mechanism (to be verified in validation).

## Decision

1. Every creation attempt gets a unique **SmartDesk Reference**, stored on the Jira Ticket and kept for reconciliation.
2. Automatic retry only when it is **certain** the create request was not processed (e.g. the connection was refused before sending).
3. After an ambiguous outcome, SmartDesk **searches for the SmartDesk Reference**:
   - found → report success with the confirmed ticket key and link;
   - not found or search fails → the outcome stays **uncertain**. A negative search result is not treated as proof that no Ticket exists.
4. While the outcome is uncertain, SmartDesk **does not automatically submit another create request**. It keeps the pending state, tells the Employee the outcome is unconfirmed, and gives the SmartDesk Reference for follow-up or investigation.
5. A **persistent creation-request record** is kept if practical, so the same request can't be accidentally resubmitted after a restart. The storage mechanism is an implementation detail.
6. SmartDesk does **not** claim exactly-once creation. The guarantee is: no automatic duplicate submission, plus reconciliation by reference.

## Amendment (2026-10-31, D-24): storage and write ordering

- Creation-request records live in a lightweight SQLite database under git-ignored `var/`, holding only the SmartDesk Reference, draft ID and version, content hash, creation state, Jira ticket key if known, and timestamps. No email, description or conversation content.
- Order: (1) durably record the attempt before dispatch; (2) send with the reference in a searchable Jira field; (3) record the key and result on success; (4) a timeout or crash after dispatch means uncertain; (5) never auto-repeat; reconcile by reference, allowing for search-index delay.
- A content hash is never used as the idempotency key; unique references and persisted states are, with safeguards against concurrent submissions.
- Resolved records are cleaned up after a configurable 30 days; unresolved or uncertain records need reconciliation or explicit administrative closure.

## Consequences

- In rare cases the Employee sees "unconfirmed" even though the Ticket exists; reconciliation by reference resolves it. This is preferred over duplicates or false success.
- Validation (ADR-0001, V9) must confirm that the reference can be stored on and searched in Jira, and observe search delay after creation.
- The persistent record adds a small local store; if not practical in the schedule, the in-session record still prevents resubmission within a Session, and the limitation is documented.

## Alternatives considered

- **Report "unknown" with no reconciliation:** safe but unhelpful.
- **Blind retry:** risks duplicate Tickets.
- **Search, then retry automatically if not found:** unsafe because of eventual consistency.
