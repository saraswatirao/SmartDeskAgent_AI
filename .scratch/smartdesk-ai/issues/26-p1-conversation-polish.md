# 26: [P1] Conversation polish: re-offer rules, priority rubric, multi-intent

**Priority:** P1 · **Spec:** AC-B3, AC-C8, AC-F4, story 36 · **Decisions:** D-04, D-11, D-13

**What to build:** After declining a Ticket offer, the Employee isn't asked again for the same unchanged issue (but is if something new happens or they ask). Suggested priority follows the full documented rubric, and security incidents also bring up the urgent reporting instructions. Messages with several requests are handled in order, with one clarifying question at a time.

**Blocked by:** 23

**Status:** ready-for-agent

- [ ] Declined offers are remembered per issue; a new development, "still unresolved" or an explicit request re-enables the offer
- [ ] Priority rubric applied on impact, urgency and workarounds; Critical only on its explicit criteria; the Employee's edit wins
- [ ] Security-incident drafts also show the Knowledge Base's urgent reporting instructions
- [ ] Multi-intent messages are handled in order with separated responses; pending intents are kept while clarifying
- [ ] Scripted tests for each item
- [ ] A declined Escalation Offer gets a short acknowledgement, not a generic small-talk reply _(limitation from ticket 17)_

## Comments

**2026-11-02, known limitation from ticket 17.** Declining an offer ("No thanks") is classified as small talk and gets a generic model reply such as "You're welcome!". Acknowledging the decline properly belongs with declined-offer memory here.
