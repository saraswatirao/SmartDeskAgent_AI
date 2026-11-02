# 08: Creation-Request Ledger reliability

**Priority:** P0 · **Spec:** AC-G3 – AC-G7 · **Decisions:** D-12, D-24, ADR-0004

**What to build:** Every Ticket creation attempt is recorded durably before it is sent, so a timeout or crash can never produce a duplicate or a falsely reported Ticket. An Employee whose creation timed out is told the outcome is unconfirmed and given the SmartDesk Reference. SmartDesk reconciles by reference and never resubmits automatically.

**Blocked by:** 07

**Status:** ready-for-agent

- [ ] The SQLite ledger, in a git-ignored location, stores only the SmartDesk Reference, draft ID and version, content hash, state, Jira key and timestamps (no email, description or conversation)
- [ ] Write ordering: recorded before dispatch → dispatched → created, failed_not_sent, or uncertain
- [ ] Automatic retry only when it is certain the request was not processed
- [ ] A timeout after dispatch becomes uncertain; reconciliation by reference allows for search delay; a negative search keeps it uncertain; the Employee sees the reference
- [ ] At most one non-terminal attempt per draft version, including under concurrent submissions
- [ ] **UI:** an uncertain outcome is shown as a distinct warning card with the SmartDesk Reference and advice not to resubmit; it is never shown as a success
- [ ] On restart, recorded or dispatched attempts become uncertain and are eligible for reconciliation
- [ ] Focused tests: crash after recorded, crash after dispatched, restart recovery, timeout with the reference found immediately, found after a delay, and never found; concurrent submissions

## Comments

**2026-11-01, UI design approved by Owner.** The functional UI items above were added from the approved interactive UI design; visual polish is ticket 35.
