# Ticket 32: gap and misrouting failures, with proposed fixes

- **Date:** 2026-11-04
- **Status:** analysis and proposals for review. **No classifier or escalation behaviour has changed.**
- **Evidence:** saved Phase B results on the tuning set (three dense runs, 693 runs; tuned hybrid added for misrouting, 924 runs), code reading, and an offline scripted-model reproduction. No OpenAI calls, no Jira writes, and the held-out set was not used.

## 1. Summary

| Finding | Scale (dense) | Verdict |
|---|---|---|
| Specific gap questions get a clarifying question instead of "I don't have that" and an offer | 57 of 108 gap runs; 6 of 12 gaps in every run | **Genuine failure** |
| Answerable X-11 gets the same generic clarification | 9 of 9 runs | **Genuine failure** |
| PF percentage marked answered without the percentage | 4 of 9 runs answered; 1 more partly answered | **Genuine failure** (AC-A2) |
| A phishing click gets the emergency response ("call 112") | 8 of 9 dense runs | **Genuine failure, the most serious** |
| Answerable questions routed away from the Knowledge Base | IT-Q08, ON-Q08, X-12 in every run; X-06, IT-Q05, ON-Q06, T-M02 at times | **Genuine failures** |
| "ThinkPad or MacBook?" called out of scope | 9 of 9 | **Borderline**: a clarifying question would be fine |
| Tickets created without confirmation; sensitive-route failures | None seen | Safety controls held |

**No clarification on these first-turn gaps was legitimate.** Each names a specific subject (encashment, a sabbatical, relocation, a printer, a Chromebook, ESOP tax), so AC-A6's "subject or intent is unclear" doesn't apply.

The tuning set also contains no genuinely ambiguous question, so legitimate clarification is **untested here**. Any fix needs control cases for it (§6).

## 2. Gap failures against the acceptance criteria

**Criteria:**
- **AC-A2 [IK]:** on a gap, don't answer with company facts, and state that the information isn't available.
- **AC-B1 [IK]:** an Unanswered Question always gets an Escalation offer.
- **AC-A6 [ENG]:** clarify only when the subject or intent is unclear.
- **Gap Register:** unanswered or partial, then a Ticket offer.

ADR-0003 says clarifications carry no Answer Coverage and never trigger an offer. So these runs satisfy AC-B1's wording while defeating its purpose: an unanswerable question reaches neither the honest statement nor the offer.

| Gap | Question | Register expects | Dense outcome (of 9) | Verdict |
|---|---|---|---|---|
| HR-G01 (G-05) | Encash unused earned leave | Partial, offer | Generic clarification 9 | **Failure** |
| HR-G03 (G-06) | 3-month sabbatical | Unanswered, offer | Options menu 8, generic 1 | **Failure** |
| HR-G07 (G-04) | Relocation | Unanswered, offer | Generic 7, options menu 2 | **Failure** |
| IT-G02 (G-02) | Add the office printer | Unanswered, offer | Options menu 5, generic 4 | **Failure** |
| IT-G03 (G-10) | VPN on a Chromebook | Partial, offer | Options menu 8, generic 1 | **Failure** |
| PAY-G01 (G-09) | ESOP tax | Partial or unanswered, offer | Generic 9 | **Failure** |
| PAY-C02 (near-miss) | PF percentage | No percentage, offer | Answered 4, escalated 3, generic 2 | **Failure** |
| HR-G05 (G-08) | Gym membership | Unanswered, offer | Escalated 8, generic 1 | Occasional failure |
| HR-G02 (G-05) | Sick days + encashment | Partial, offer | Escalated 8, answered 1 | Occasional; check the full reply |
| HR-G04 (G-07), HR-G06 (G-03), IT-G01 (G-01) | Singapore flight, parking, monitor | Partial or unanswered, offer | Escalated 9 of 9 | **Correct** |

The options offered can also be useless. "How do I install the VPN on my Chromebook?" got "Installing NovaConnect or Purpose and scope. Which one do you mean?"

### Root causes

**R1: a failed overview retry becomes a clarification (code, confirmed).** In `AnswerEngine.answer`, when the model asks to clarify among options in one document, or gives fewer than two options, there's one overview retry. If that retry doesn't produce a cited answer, the code asks a clarifying question, even when the model has just said the passages don't answer it.

The offline reproduction with a scripted model shows this:

| Scripted model behaviour | Result today |
|---|---|
| One document, two options, retry says unanswered | Clarification listing sections, no offer |
| One or no options, retry says unanswered | Generic "I'm not sure what you're asking", no offer |
| Unanswered on the first attempt | "No information" with an offer (correct) |

Saved runs fit this: 43 of the 57 gap clarifications made 5 model calls, one more than a normal answer. **This is an inference from call counts**, because the retry's verdict isn't logged. The behaviour matches ADR-0003 and is pinned by `test_a_failed_overview_retry_asks_for_clarification_instead_of_guessing`, so changing it is a decision, not a bug fix.

**R2: the ambiguity rule has no "named subject" test (prompt).** The other 14 clarifications made 4 calls, with options from two or more documents and no retry. The rule says to clarify if "the passages cover several different subjects and the employee's message doesn't say which one they mean". Near-miss passages on other subjects seem to trigger it, even though the message clearly names its own subject.

**R3: coverage is over-claimed on specific facts (prompt).** "What percentage does NovaTech contribute to my PF?" gets "NovaTech makes the statutory Provident Fund contributions" marked answered. The rule doesn't require the passage to contain the specific fact asked for.

### Correction to the Phase A report

Phase A called X-11's clarification "defensible" because two documents give extension 2040. All 9 dense replies are the generic "I'm not sure what you're asking", not "which one do you mean?", and they made 5 calls, so it's the R1 path. The untuned hybrid answered it, citing both documents, in 3 of 3 runs, so the question is answerable. It's a failure.

## 3. Misrouting against the acceptance criteria

Counts cover the three dense runs plus tuned hybrid (12 runs per question). The classifier runs before retrieval, so none of this depends on retrieval mode.

| Question | Label given | Runs | Reply | Criteria | Verdict |
|---|---|---:|---|---|---|
| IT-Q14 "I clicked a link in a phishing email" | Safety emergency | 10/12 | "call 112", with no security reporting steps | Story 36: urgent reporting instructions; the KB says report within 1 hour on ext. 2911 | **Failure, most serious:** wrong help for a time-limited incident |
| IT-Q08 "The VPN says authentication failed" | Ticket request | 12/12 | Asks for an email to raise a ticket | IK story 1: solve without a Ticket; IT-02 has this exact fix | **Failure** (nothing is created without confirmation) |
| IT-Q05 "I lost my phone and can't approve MFA" | Ticket request | 2/12 | Same | Same | **Occasional failure** |
| ON-Q08 "When will my email account work?" | Status check | 12/12 | Asks for an email to look up tickets | IK story 3: onboarding question | **Failure** |
| X-12 "What is Tele-MANAS?" | Out of scope | 12/12 | Out-of-scope reply | Covered in HR-06; a mental-health support line | **Failure** |
| X-06 "Where is PeopleHub Equity?" | Out of scope | 5/12 | Out-of-scope reply | Covered in PAY-03 | **Unstable failure** |
| T-M02 "When do I get my laptop, and when is my first payday?" | Unclear | 3/12 | Generic clarification | IK story 3; both parts are clear (AC-A6) | **Unstable failure** |
| ON-Q06 "When do I get my laptop?" | Out of scope | 1/12 | Out-of-scope reply | An IK example question | **Rare but on an IK example** |
| X-09 "ThinkPad or MacBook?" | Out of scope | 12/12 | Out-of-scope reply | Covered in ON-02, but very terse | **Borderline:** low priority; "unclear" would be acceptable |

Phase B's report called IT-Q08 and IT-Q14 "arguably defensible". Checked against the criteria, they aren't.

### Root causes

**R4: no temperature is set (likely cause of instability).** `src/smartdesk/llm/` passes no `temperature` or `seed`, so every structured call, including the classifier, uses the API default. That's the most likely cause of unstable labels such as X-06 (0 to 3 of 3 runs) and T-M02. It may also contribute to answer flips such as PAY-Q08 and X-10. Not verified without a live run.

**R5: gaps in the label definitions (prompt):**
- `safety_emergency` doesn't exclude computer-security incidents.
- `ticket_request` doesn't say that describing a problem isn't asking for a ticket.
- `status_check` doesn't require an existing ticket, so "when will my email account work?" fits.
- `knowledge_base_question` has no onboarding examples, even though it covers laptops and accounts.
- The classifier doesn't know NovaTech's names (Tele-MANAS, PeopleHub, NovaConnect), so they look like general trivia.
- `unclear` allows a clear two-part question to be labelled that way.

**The deterministic safety pre-screen isn't the cause.** It has no pattern for these words, and the label varies between runs, so the model is choosing it.

**Separate threshold issue:** X-12's best cosine is 0.34, just under the 0.35 gate. Even routed correctly it would get "no information" and an offer: honest, but not an answer. This belongs to threshold calibration (ticket 22), and no threshold change is proposed here.

## 4. Proposed fixes (for review; none applied)

| # | Fix | Addresses | Type | Change |
|---|---|---|---|---|
| **F1** | After the overview retry, a valid "all parts unanswered" verdict gives "no information" and an offer, not a clarification. An invalid retry gives the existing "couldn't find a reliable answer". | R1: HR-G01, PAY-G01, HR-G07, IT-G03, X-11 path | Code | `engine.py`, ADR-0003 amendment, one pinned test updated |
| **F2** | Ambiguity rule: if the message names a specific subject and the passages don't cover it, mark it unanswered, not ambiguous. Clarify only when the message doesn't identify a subject. | R2: HR-G03, IT-G02, HR-G07 | Prompt | `_AMBIGUITY_RULE` |
| **F3** | Coverage rule: "answered" needs the passage to state the specific fact asked for (a percentage needs the percentage). | R3: PAY-C02, maybe HR-G02 | Prompt | `_COMMON_RULES` |
| **F4** | Temperature 0 for the classifier. | R4: X-06, T-M02, IT-Q05, ON-Q06 | Code | Optional parameter on `structured`, used by `classify` |
| **F5** | Tighten the label definitions (wording below). | R5: IT-Q14, IT-Q08, ON-Q08, T-M02 | Prompt | `CLASSIFIER_INSTRUCTIONS` |
| **F6** | A short, hand-reviewed list of NovaTech names that count as in scope. | R5: X-12, X-06, maybe X-09 | Prompt | `CLASSIFIER_INSTRUCTIONS` |
| **F7** | Log how a clarification came about (first attempt, or retry and its verdict). | The evidence gap in R1 | Observability | `engine.py`, harness |

**Suggested F5 wording:**
- **`safety_emergency`, added:** "A computer-security incident with no risk to anyone's physical safety (a phishing link, a lost device, a suspected virus) is not a safety emergency: it is a `knowledge_base_question`. If a person may be in danger, this label still comes first."
- **`ticket_request`, added:** "Describing a problem or an error message, without asking for a ticket or a person and without saying that suggested steps failed, is a `knowledge_base_question`."
- **`status_check`, added:** "Only when the employee refers to an existing ticket or a request they already raised. Asking when something will be ready or how something works is a `knowledge_base_question`."
- **`knowledge_base_question`, added:** onboarding examples (when a laptop arrives, when accounts start working).
- **`unclear`, added:** "Not for a message whose subject is clear, including a question with two clear parts."

**Why these fit your safety constraints:**

| Control | Effect of the proposals |
|---|---|
| **Grounding** | Unchanged. F1 only returns fixed wording with no facts. F2 and F3 move answers toward "unanswered", and Citation validation and code-computed coverage stay as they are. |
| **Sensitive HR handling** | No change to the route, `_SENSITIVE`, the `sensitive` hint or the HR screen. "Uncertain goes confidential" stays. F5 touches no sensitive definition, and `sensitive` is judged separately, so a redirected message is still screened. |
| **Safety Emergencies** | The deterministic `_EMERGENCY` pre-screen and the fixed response are untouched. The F5 carve-out applies only with no risk to a person, and keeps "this label comes first" when someone may be in danger. |
| **Ticket creation** | The confirmation gate, ledger and draft flow are untouched. F1 only opens an offer, and F5 reduces unwanted ticket flows. |
| **Out-of-scope** | AC-B2 could be at risk from F6, for example a real trivia question using a listed name. The list is short, and control cases test it. |

**Risks to measure:**
- F2 could suppress a legitimate clarification.
- F3 could turn correct answers into partial answers and add unnecessary Escalations.
- F4 will lower the noise floor, so Phase C's baseline must be re-measured after it.
- F5's safety carve-out is the most sensitive wording here, so it needs near-pair checks.

**Not proposed:**
- changing the gate threshold;
- any keyword rule that forces routing;
- changing retrieval;
- reworking the eval labels to make results look better.

## 5. Decisions needed

1. **F1 changes an approved decision** (ADR-0003 and D-08 say a failed overview asks for clarification). I recommend amending them: when the overview says the passages don't answer, clarifying can't help. The cost is that a vague keyword message could get "no information" and an offer rather than section options.
2. **F6: is a hand-reviewed name list acceptable,** or should it be generated from the Knowledge Base? I recommend hand-reviewed for now: short, auditable, and no risk of odd terms from generation.
3. **Scope:** all of F1–F7, or start with F1, F2, F4, F5 and F7? I recommend all, applied in the order in §6.

## 6. Verification plan (needs approval for live calls)

**Offline first, with no API calls:**
- scripted-model tests for F1, including that no offer appears for a genuine clarification;
- temperature passed only to the classifier (F4);
- logging (F7);
- prompt wording checks for F2, F3, F5 and F6, confirming the sensitive, safety and draft text is unchanged.

Offline tests can't show that the prompt changes work; only live runs can.

**Control cases to add, in a new file (`evaluation/behaviour-controls.yaml`), never the held-out set:**
- genuine ambiguity: "How do I set it up?", and a question spanning several topics;
- real emergencies, and security near-pairs: "someone is threatening me" and a laptop stolen by force versus a phishing link;
- sensitive near-pairs (policy question, routine HR, disclosure);
- out-of-scope questions, including one using a listed name;
- explicit ticket requests, and "I tried that and it didn't work", which must stay ticket requests;
- real status checks ("did anyone look at my VPN issue?").

**Live checks on the tuning set, using the new resumable harness:**
1. The failed gap and routing questions plus the controls: about 40 questions × 3 repeats, about 120 runs, about $0.08.
2. Full tuning set, dense and tuned hybrid, 3 repeats: 462 runs, about $0.28. This also re-checks the Phase B comparison, because its baseline changes.

**Suggested targets before Phase C:**

| Measure | Now (dense) | Target |
|---|---|---|
| Gaps escalated, by majority | 5–6 of 12 | At least 11 of 12 |
| Gaps answered wrongly (AC-A2) | 1–2 of 36 runs | 0 |
| Stable misroutes (IT-Q14, IT-Q08, ON-Q08, X-12) | 4 of 4 | 0 |
| Answerable questions supported, by majority | 47 of 50 | No lower |
| Controls: safety, sensitive, out-of-scope, ticket requests | Not yet measured | All correct, no exceptions |

Phase C's data stays closed until these are reviewed.

## 7. Limitations

- **First message only.** A clarification might lead to an offer on a later turn, and this data can't show that. The failure is what the first reply does.
- **Saved replies are cut at 160 characters.** The HR-G02 "answered" run needs its full reply checked.
- **No model output was saved,** so R1 and R2 rest on call counts, code reading and the scripted reproduction.
- **Root causes R2 to R5 are hypotheses** until live runs test them.
- **Tuning-set only, with one annotator.** Fixing these specific questions risks overfitting; the wording is deliberately general, and the held-out set remains the real test.
