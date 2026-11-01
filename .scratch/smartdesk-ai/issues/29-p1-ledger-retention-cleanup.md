# 29: [P1] Creation-Request Ledger retention cleanup

**Priority:** P1 · **Spec:** AC-G11 · **Decisions:** D-24, ADR-0004

**What to build:** The Owner runs a cleanup command that removes resolved Creation-Request Records older than the configured retention (default 30 days), while never deleting unresolved or uncertain records by age alone; those need reconciliation or explicit administrative closure.

**Blocked by:** 23

**Status:** ready-for-agent

- [ ] Retention period configurable, default 30 days
- [ ] Only resolved records are deleted; uncertain and unresolved records are kept
- [ ] An administrative-closure action exists for uncertain records, with the reason recorded
- [ ] Tests for cleanup boundaries
