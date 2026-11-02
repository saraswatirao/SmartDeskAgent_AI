# 08: Creation-Request Ledger reliability

**Priority:** P0 · **Spec:** AC-G3 – AC-G7 · **Decisions:** D-12, D-24, ADR-0004

**What to build:** Every Ticket creation attempt is recorded durably before it is sent, so a timeout or crash can never produce a duplicate or a falsely reported Ticket. An Employee whose creation timed out is told the outcome is unconfirmed and given the SmartDesk Reference. SmartDesk reconciles by reference and never resubmits automatically.

**Blocked by:** 07

**Status:** done (2026-11-02, approved by Owner)

- [x] The SQLite ledger, in a git-ignored location, stores only the SmartDesk Reference, draft ID and version, content hash, state, Jira key and timestamps (no email, description or conversation)
- [x] Write ordering: recorded before dispatch → dispatched → created, failed_not_sent, or uncertain
- [x] Automatic retry only when it is certain the request was not processed
- [x] A timeout after dispatch becomes uncertain; reconciliation by reference allows for search delay; a negative search keeps it uncertain; the Employee sees the reference
- [x] At most one non-terminal attempt per draft version, including under concurrent submissions
- [x] **UI:** an uncertain outcome is shown as a distinct warning card with the SmartDesk Reference and advice not to resubmit; it is never shown as a success
- [x] On restart, recorded or dispatched attempts become uncertain and are eligible for reconciliation
- [x] Focused tests: crash after recorded, crash after dispatched, restart recovery, timeout with the reference found immediately, found after a delay, and never found; concurrent submissions

## Comments

**2026-11-01, UI design approved by Owner.** The functional UI items above were added from the approved interactive UI design; visual polish is ticket 35.

**2026-11-02, from ticket 07.** Ticket 07 built the confirmation gate against a `CreationLedger` interface with an in-memory ledger (`drafting/gate.py`): an atomic claim per draft before dispatch, states recorded → dispatched → created / failed / uncertain, one immediate lookup by SmartDesk Reference after an unknown outcome, and uncertain attempts locked (the draft leaves editing; no automatic retry). This ticket adds the persistent SQLite ledger with the same interface, restart recovery (recorded or dispatched → uncertain), the later delay-tolerant reconciliation of uncertain attempts (with a way for the Employee to ask SmartDesk to check again), and guarding a brand-new draft for the same request while an attempt is uncertain if practical.

**2026-11-02, implemented; awaiting the combined review with ticket 09 and Owner close.**
- `drafting/ledger.py`: `SqliteLedger` at `SMARTDESK_LEDGER_PATH` (default `var/ledger/creation-requests.sqlite3`, git-ignored). Columns: reference, draft ID, version, content hash, state, key, link, error kind, timestamps; no email, description or conversation. A unique partial index allows one live attempt per draft, so even two processes can't dispatch twice; claims use `BEGIN IMMEDIATE`.
- Restart: the factory marks attempts left recorded or dispatched as uncertain (AC-G7) and gives each uncertain attempt one lookup at startup.
- Reconciliation: the uncertain card's "Check again" (`ApplicationService.check_ticket`) looks up the SmartDesk Reference up to 3 times with a pause, allowing for search delay; not finding it keeps the attempt uncertain and locked. Nothing is ever resubmitted automatically.
- "Automatic retry only when it is certain the request was not processed": SmartDesk never retries automatically; after a certain failure the Employee may confirm again.
- Not done here: retention cleanup of old records (P1, ticket 29); blocking a brand-new draft for the same request while an attempt is uncertain (the Employee is told not to resubmit).

**Validation:** 319 tests pass (13 live skipped); Ruff, format and Pyright clean. Focused tests: crash after recorded, crash after dispatched, restart recovery and startup reconciliation, found immediately, found after a delay, never found, failed lookups, concurrent submissions in one process and across two ledgers, the database refusing a second live attempt, write ordering. Live startup with the real settings creates the ledger in `var/`.

**2026-11-02, review fixes (with ticket 09).** Writes after dispatch are retried and never hide an outcome (a created Ticket is reported even if its ledger write fails; the row then becomes uncertain at restart and is reconciled); startup reconciliation is capped and stops at the first lookup failure; typed "check again" works like the button; `uncertain()` filters in SQL; a reference collision raises instead of being reported as in progress. Deviation recorded: the ledger also keeps the Ticket link and the error kind (neither is personal data; the link is rebuilt from the key anyway).

**2026-11-02, closed (Owner approved after an end-to-end UI run: Ticket created through the UI and verified in Jira).**
