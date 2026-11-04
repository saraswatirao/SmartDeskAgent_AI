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

**2026-11-03, implemented with ticket 33 (Owner approved). Awaiting Owner review; not closed.**
- Safety: a deterministic pre-screen before any model call plus the classifier's "safety_emergency" label give the approved REF-SAFETY-RESPONSE text word for word (a test compares it with the reference file); it works with the model down and comes first even during an open draft.
- Sensitive Disclosures: the classifier's label, its `sensitive` hint and sensitive words all send the message to the HR Agent's screen; disclosure or uncertain → the confidential route (channels from approved HR content, cited; no details asked, no offer, no ticket; no promise beyond the documented channels). A disclosure label plus sensitive words stays confidential even if the screen disagrees; a routine HR issue the classifier mislabels is cleared by the screen (AC-E5). A ticket asked for right after is declined deterministically.
- AC-E4: the disclosure is withheld from every later model call and draft (`sensitive_turns`); the confidential answer itself is generated from a fixed general question, never the disclosure.
- Tested: direct, indirect (hint only), keyword-only, policy-question near-pair, routine salary near-pair, during an open draft, inside the reply to the email question, in passing within an IT issue, ticket requested afterwards, safety with the model down and during a draft.
- Not yet done: AC-E6 category-level evaluation reporting (Evaluation Set, ticket 21).

**Review fix (2026-11-04, two-axis review):** a reply to SmartDesk's email question skipped the classifier unless it had a listed sensitive word, so an indirect disclosure next to the email ("jane@... Also my manager keeps touching me") could reach the Ticket Draft unscreened. Now only a bare email (plus filler words, `only_an_email`) skips the classifier; anything more is classified and screened, then still completes the pending question if it isn't sensitive. Tests: indirect disclosure with the email, the email with extra words still drafts, an indirect disclosure during an open draft caught by the classifier hint alone, and the bare-email check.

**Owner decision (2026-11-04):** keep routine HR issues such as "My salary was short" on the normal path, and handle classifier/HR-screen disagreements conservatively. The HR Agent now takes one second look (`HRAgent.recheck`, told about the disagreement) when the classifier labels a message a disclosure but the first screen disagrees and the message has no sensitive words; any doubt goes to the confidential route. Tests: disagreement resolved to "sensitive_disclosure" and to "uncertain" (both confidential, no offer, no ticket), a disagreement during an open draft (draft unchanged, nothing in the ticket), the salary case cleared twice (normal offer), and no second look when the screen agrees. Documented in ADR-0005 (amendment), ADR-0008 and D-28.
