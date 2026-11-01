# 27: [P1] Idle Session expiry

**Priority:** P1 · **Spec:** AC-F7 · **Decisions:** D-11, D-24

**What to build:** An Employee who walks away has their Session expire after a configurable period of inactivity (default 30 minutes): their email and any draft are cleared, and an expired Session never creates a Ticket.

**Blocked by:** 23

**Status:** ready-for-agent

- [ ] Idle timeout is configurable, default 30 minutes
- [ ] Expiry invalidates the Session and deletes its checkpoints
- [ ] An expired Session never creates a pending Ticket; the Employee is told the conversation restarted
- [ ] Tests with a controllable clock
