# 07: Confirmation gate and Ticket creation

**Priority:** P0 · **Spec:** AC-C1, AC-C3, AC-C4, AC-C5, AC-C6, AC-C10, AC-J3, AC-B1 (no silent creation) · **Decisions:** D-04, D-06, D-23, ADR-0002

**What to build:** The Employee confirms the current Ticket Draft with the Confirm button or by typing a clear confirmation. The application-controlled confirmation gate creates the Ticket through the ticketing interface, and SmartDesk shows the ticket key and link. Stale or ambiguous confirmations never create anything.

**Blocked by:** 06

**Status:** ready-for-agent

- [ ] The confirmation gate is the only code path that can call ticket creation; the model has no creation capability
- [ ] Button and typed confirmation both call the same gate, bound to draft ID and version
- [ ] Confirmation of a stale version is rejected, and the current draft is shown again
- [ ] "Yes, but make it urgent" updates the draft, shows it again and requires a new confirmation
- [ ] Double-clicks and repeated confirmations of the same version produce at most one Ticket
- [ ] On success the key and link are shown; success is never reported without a confirmed key
- [ ] **UI:** the draft card's Confirm button calls the versioned confirmation gate with the draft ID and version, the same gate as typed confirmation; a stale version or repeated click never creates a second Ticket
- [ ] **UI:** a ticket result card shows the key, a link to Jira and the SmartDesk Reference
- [ ] Live manual check: one Ticket is created on the real Jira site through the UI
- [ ] Automated tests assert zero unauthorised Ticket creations across the suite (a mandatory CI gate)

## Comments

**2026-11-01, UI design approved by Owner.** The functional UI items above were added from the approved interactive UI design; visual polish is ticket 35.

**2026-11-02, carried from ticket 06 (Owner).** Ticket 06's "nothing was created" tests pass trivially, because the service never calls the ticketing adapter yet. This ticket must make creation safety real and test it:
- no Ticket can be created without an explicit confirmation of the current draft ID and version (button or typed, one gate);
- duplicate submissions (double clicks, repeated "yes", refresh) never create a second Ticket;
- stale confirmations (an older version, a cancelled or replaced draft, an email change) are refused;
- unclear creation outcomes use the adapter's `uncertain` kind and are never reported as success or retried automatically (with ticket 08's ledger);
- the zero-unauthorised-creations test gate (AC-C10) counts real adapter calls.
