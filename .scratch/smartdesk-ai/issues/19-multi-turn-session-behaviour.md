# 19: Multi-turn Session behaviour

**Priority:** P0 · **Spec:** AC-F1, AC-F2, AC-F3, AC-F5, AC-F6, AC-F8, AC-F7 (refresh part) · **Decisions:** D-11, D-23, D-24

**What to build:** Conversations hold together across turns. An Employee can ask an unrelated question while a Ticket Draft is pending and come back to it, and a vague "yes" afterwards only re-shows the latest draft. There is one active draft at a time. Changing email updates the draft (which then needs fresh confirmation) and clears Ticket results from the old email. New Conversation wipes the Session completely, and a browser refresh never resubmits anything.

**Blocked by:** 07, 09, 17

**Status:** ready-for-agent

- [ ] An unrelated question during a pending draft is answered and the draft preserved; SmartDesk offers to return to the draft
- [ ] An ambiguous confirmation after an interruption re-displays the latest draft and never creates a Ticket
- [ ] A second Escalation while a draft is pending asks whether to finish or replace the first; there is never more than one active draft
- [ ] An email change updates the pending draft (new version, fresh confirmation needed) and clears Ticket lists and selections from the old email
- [ ] New Conversation invalidates the Session and deletes its checkpoints, not just the UI view
- [ ] A browser refresh never resubmits a pending action
- [ ] Session memory holds only email, pending draft, Ticket results and selections, declined offers and conversation context
- [ ] Scripted tests for each item above

## Comments

**2026-11-02, from ticket 06.** A second ticket request while a draft is open currently re-shows the existing draft. D-11 asks SmartDesk to offer to finish or replace the first draft; that choice belongs here.
