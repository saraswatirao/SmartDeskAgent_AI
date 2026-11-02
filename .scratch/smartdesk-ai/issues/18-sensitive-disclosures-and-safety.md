# 18: Sensitive Disclosures and Safety Emergencies

**Priority:** P0 · **Spec:** AC-E1 – AC-E5, AC-C9, AC-K2 (privacy), stories 50–55 · **Decisions:** D-14, ADR-0005, ADR-0006

**What to build:** A message indicating a Safety Emergency is answered first with the fixed, pre-approved safety response, without depending on retrieval. An Employee making a Sensitive Disclosure is directed to NovaTech's Confidential Reporting Channels with care: no further details are requested, and no Ticket is offered or created. Policy questions about these topics are answered normally with Citations, and routine HR issues follow the normal Ticket workflow.

**Blocked by:** 17, 02

**Status:** ready-for-agent

- [ ] The Intent Classifier adds the Sensitive Disclosure and Safety Emergency labels; routing priority is Safety Emergency → Sensitive Disclosure → pending draft → other intents
- [ ] The Safety Emergency response is the approved fixed text from ticket 02's verified external facts; it is shown even if retrieval or the model fails
- [ ] A Sensitive Disclosure gets Confidential Reporting Channels from approved Knowledge Base content (fixture content until ticket 11 is approved); no Ticket offer and no Ticket
- [ ] Uncertain classification with a reasonable possibility of a Sensitive Disclosure takes the confidential route
- [ ] Sensitive content never appears in Ticket Drafts, logs or summaries, including details mentioned in passing in an ordinary IT issue
- [ ] No promise of anonymity or confidentiality beyond the documented channel
- [ ] Scripted tests: policy question vs disclosure near-pair; routine payroll issue → normal flow; Safety Emergency with retrieval failing; a disclosure during a pending draft

## Comments

**2026-11-02, from ticket 06.** Ticket Drafts keep sensitive asides out mainly through the draft writer's instructions; code removes them only from IT drafts. HR drafts rely on the instructions, so Sensitive Disclosure detection here must stop sensitive HR matters from reaching a draft at all.
