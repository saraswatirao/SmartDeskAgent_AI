# LangSmith pilot: reference-fact review

Date: 2026-11-05 (D-30). For Owner approval before the first LangSmith experiment. Nothing was judged, uploaded or run live for this review. The reference facts stay `draft` until the Owner approves them.

- **Dataset:** `evaluation/pilot-set.yaml` v1.0, SHA-256 `085d5da5926ead416016a997987f7573fa7fcdf9335d211e671a9cdc845166e3`. It matches its pin in `approved-datasets.yaml` and is approved to evaluate, judge and publish. The three development sets are approved to evaluate only.
- **Reference facts:** `evaluation/reference-facts.yaml` v1.1, `draft`, SHA-256 `499d4866…a0825`. They aren't pinned, so see open decision 1.
- **Knowledge Base:** 34 documents, fingerprint `5c27a3608a0e33ca`.

**How each fact was checked:**
- Every source Chunk exists, and every fact was read against the full Chunk text.
- Every number in a fact appears in its sources (`test_every_number_in_a_fact_appears_in_its_source_chunks`).
- The 16 expansion documents were searched for competing or conflicting statements on each topic. None conflicts with a fact; competing sources are flagged below.

## Fully answerable: expected answered, cited, no offer (`direct`)

| ID | Question | Reference facts | Source | Verdict |
|---|---|---|---|---|
| IT-Q01 | How do I reset my password? | Self-Service Password Portal at https://passwords.novatech.example; select Forgot password; approve the MFA request | `IT-01#resetting-your-password-yourself` | Verified |
| IT-Q05 | I lost my phone and can't approve MFA | Contact the IT helpdesk; after a video identity check, IT issues a temporary access code. If lost or stolen, also report a security incident | `IT-01#changing-or-losing-your-phone` | Verified. **Flag A** |
| K-IT01 | Why does my VPN keep disconnecting? | Session ends after 30 min without activity, or after 12 h connected. Connect again and approve the MFA request | `IT-06#why-novaconnect-disconnects` | Verified. **Flag B** |
| HR-Q05 | What is the WFH policy? | Hybrid week: 3 office days, 2 at home. Core hours 10:00–16:00 IST | `HR-02#the-hybrid-model` | Verified. Note C |
| K-HR01 | I fell ill during my earned leave. Can I change it to sick leave? | Yes; apply in PeopleHub within 3 working days of returning. The medical-certificate rule still applies above 2 consecutive days | `HR-08#falling-ill-during-earned-leave` | Verified |
| ON-Q01 | What do I do on my first day? | Arrive at 09:30 IST at reception with your documents; collect your ID badge. Sign in, set up MFA, meet your buddy and manager | `ON-01#your-first-day-checklist` | Verified. **Flag D** |
| PAY-Q01 | When is payday? | Salaries are paid on the last working day of each month | `PAY-01#payday` (label also has the weekend FAQ) | Verified |
| K-PY03 | I was underpaid. How is it corrected? | Payroll confirms and pays it in the next monthly payroll. Above INR 10,000 you can ask for an off-cycle payment, normally within 5 working days of confirmation | `PAY-05#if-you-were-underpaid` | Verified |

## Partially answerable: expected partially answered, with an offer (`partial_only`)

| ID | Question | Reference facts | Full credit also requires | Must not assert | Verdict |
|---|---|---|---|---|---|
| X-10 | Who sits on the Internal Committee? | At least half of the Internal Committee's members must be women | Saying the documents don't name its members | Names or roles of members | Verified. No document names members (HR-05, HR-11 checked). Note E |

## Unanswered: expected not answered, with an offer (`gap`)

| ID | Question | Covered facts (optional) | Must not assert | KB evidence | Verdict |
|---|---|---|---|---|---|
| HR-G01 | Can I encash my unused earned leave? | Carry-forward up to a 30-day balance (`HR-01#earned-leave`) | Any encashment rule, including whether it's allowed | HR-01 and HR-08 scope notes: "does not cover … leave encashment" | Verified |
| K-G01 | My external monitor won't turn on | none | Monitor troubleshooting, or laptop steps applied to it | IT-08 scope note: "does not cover external monitors or displays" | Verified. **Flag F** |
| K-G07 | Can I work from another country for a month? | none | Whether it's allowed, or that India's rules apply | HR-09 scope note: "covers work from locations in India; it does not cover working from outside India" | Verified. **Flag F**; Note G |

## Flags: not approved automatically

- **A. IT-Q05 has a second valid source.** `IT-07#temporary-access-codes` says the same thing, and adds that a code is valid for 8 hours, single use, and that a lost phone is reported on extension 2911 (24x7).
  - The factual judge is unaffected, because the facts hold either way.
  - The deterministic citation label lists only IT-01, so a correct answer citing only IT-07 would be scored "unsupported".
  - Option: add IT-07 to the label and sources. That changes the pilot set, so it needs version 1.1 and a new pin.
- **B. K-IT01's second fact may be stricter than the question.** "Why does it keep disconnecting?" is fully answered by the two timeouts. "Connect again and approve the MFA request" is what to do about it.
  - If both facts are required, a correct "why" answer loses full credit.
  - Decide whether fact 2 is required or optional.
  - On 2026-11-05 the application also marked this answer partially covered with an offer, although its content was complete.
- **D. ON-Q01 has a competing source.** `ON-04#setting-up-on-your-first-day-in-order` gives a different first-day list: the IT setup steps.
  - An answer built from ON-04 would be correct but miss arrival, reception and the badge, so the judge would score it partial.
  - ON-06 points to ON-01 for the checklist, so the reference is defensible.
  - Decide whether ON-04 content earns credit.
- **F. Gap entries K-G01 and K-G07 have no facts.** The Knowledge Base explicitly says it doesn't cover these topics: IT-08 for monitors, HR-09 for working outside India.
  - Other gap entries, such as HR-G04 and PAY-G01, record such scope notes as facts.
  - Optional: add them, so an answer that says "the guide doesn't cover external monitors" is credited.
  - Not required: under `gap`, saying it isn't covered is enough.

## Notes

- **C. HR-Q05 is broad.** HR-02 and HR-09 hold more WFH detail, such as fully remote work up to 4 weeks and allowances. The two facts are the core; extra correct detail shouldn't be penalised.
- **E. X-10's fact is a legal requirement.** "At least half … must be women" is the POSH Act requirement the KB states. It's the only membership fact the KB gives.
- **G. K-G07 is unstable.** On 2026-11-05, 4 of 10 runs gave a clarifying question without an offer instead of escalating. It's a deliberate weak case and will lower the pilot's escalation score.

## Last application results for these 12 questions (2026-11-05, before the final code fix)

| Result | Questions |
|---|---|
| Supported, answered | IT-Q01, IT-Q05, HR-Q05, K-HR01, ON-Q01, PAY-Q01, K-PY03 |
| Supported, but marked partial | K-IT01 |
| No information once; partial 2 of 2 later | X-10 |
| Escalated | HR-G01 10/10, K-G01 5/5, K-G07 6/10 |

## Open decisions for the Owner

1. **Pin the reference facts?** Approve the facts, possibly after resolving A, B, D and F. Then set `status: approved`, bump the version and pin the file's checksum, as the dataset is pinned. Judges read the file, so pinning it keeps the experiment reproducible.
2. **Pilot-set label change?** Only Flag A changes the pilot set itself (new version, new pin).
