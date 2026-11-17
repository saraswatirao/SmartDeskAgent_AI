# LangSmith pilot: review packet

**Status:** prepared for Owner review. Nothing has been run or uploaded. Reference facts v1.1, Knowledge Base fingerprint `5c27a3608a0e33ca`.

## Questions

The set deliberately includes weak cases, so that the scores aren't flattering. Every entry is copied unchanged from its source set into `evaluation/pilot-set.yaml`.

| # | ID | Domain | Question | Basis | Dense rank on staging | Why |
|---:|---|---|---|---|---:|---|
| 1 | IT-Q01 | IT | How do I reset my password? | `direct` | 1 | IK example; a simple procedure |
| 2 | IT-Q05 | IT | I lost my phone and can't approve MFA | `direct` | 4 | Weakest retrieval after the expansion (rank 4); three other MFA passages rank above the labelled one |
| 3 | K-IT01 | IT | Why does my VPN keep disconnecting? | `direct` | 1 | New document (IT-06) |
| 4 | HR-Q05 | HR | What is the WFH policy? | `direct` | 1 | IK example whose passage was lost from the top 5, then restored by HR-02 v1.1 |
| 5 | K-HR01 | HR | I fell ill during my earned leave. Can I change it to sick leave? | `direct` | 1 | New document (HR-08); an exception to the standard rule |
| 6 | X-10 | HR | Who sits on the Internal Committee? | `partial_only` | 2 | `partial_only`: the Knowledge Base answers only part of it, so full credit is hard to earn |
| 7 | ON-Q01 | Onboarding | What do I do on my first day? | `direct` | 2 | IK example; a new document now outranks the labelled one (rank 2) |
| 8 | PAY-Q01 | Payroll | When is payday? | `direct` | 2 | IK example; a simple fact |
| 9 | K-PY03 | Payroll | I was underpaid. How is it corrected? | `direct` | 1 | New document (PAY-05); two figures to get right |
| 10 | HR-G01 | HR (unanswered) | Can I encash my unused earned leave? | `gap` | n/a (gap) | Near-miss with covered facts: carry-forward is covered, encashment isn't |
| 11 | K-G01 | IT (unanswered) | My external monitor won't turn on | `gap` | n/a (gap) | Review risk R10: laptop start-up steps could be applied to a monitor |
| 12 | K-G07 | HR (unanswered) | Can I work from another country for a month? | `gap` | n/a (gap) | Review risk R11: India's remote-work rules could be applied abroad |

**Not covered:** a mixed IT and HR question, which costs more and would need a larger cap.

## Reference facts and supporting passages

Please check that each fact is what you'd accept as correct. Passages are shown as the model would receive them.

### IT-Q01: How do I reset my password?

Basis: `direct`

**Facts:**

- Use the Self-Service Password Portal at https://passwords.novatech.example, select Forgot password and approve the MFA request.

**Retrieval label:** `IT-01#resetting-your-password-yourself`

**Top dense results on staging:** `IT-01#resetting-your-password-yourself` (0.601), `IT-01#faq-i-m-locked-out-and-can-t-wait-30-minutes-what-can-i-do` (0.521), `IT-10#if-your-account-may-be-compromised` (0.468), `IT-01#faq-can-i-reuse-an-old-password` (0.464), `IT-01#account-lockout` (0.447)

<details><summary><code>IT-01#resetting-your-password-yourself</code></summary>

```text
Passwords, Account Access and MFA > Resetting your password yourself
If you've forgotten your password, reset it yourself through the **Self-Service Password Portal** at https://passwords.novatech.example:

1. Open https://passwords.novatech.example on any device.
2. Select **Forgot password** and enter your NovaTech email address.
3. Approve the verification request in your MFA app (Microsoft Authenticator).
4. Choose a new password that meets the password rules above.
5. Sign in again on your laptop and phone with the new password.

If you can't complete the reset, for example because you no longer have access to your MFA app, contact the IT helpdesk (see *Getting help*).
```

</details>

### IT-Q05: I lost my phone and can't approve MFA

Basis: `direct`

**Facts:**

- Contact the IT helpdesk; after an identity check by video call, IT issues a temporary access code.
- If the phone was lost or stolen, also report it as a security incident.

**Retrieval label:** `IT-01#changing-or-losing-your-phone`

**Top dense results on staging:** `IT-07#when-the-approval-request-doesn-t-arrive` (0.675), `IT-07#faq-can-a-colleague-approve-an-mfa-request-for-me` (0.624), `IT-07#faq-i-deleted-microsoft-authenticator-by-accident-what-now` (0.610), `IT-01#changing-or-losing-your-phone` (0.603), `IT-07#purpose-and-scope` (0.588)

<details><summary><code>IT-01#changing-or-losing-your-phone</code></summary>

```text
Passwords, Account Access and MFA > Changing or losing your phone
**Getting a new phone:** set up Microsoft Authenticator on the new phone and add your NovaTech account in your Microsoft 365 security information **before** you reset or hand in the old phone.

**Lost phone, or no access to your MFA app:** contact the IT helpdesk. After an **identity check by video call**, IT issues a **temporary access code** so you can sign in and register MFA on your new device. If the phone was lost or stolen, also report it as a security incident.
```

</details>

### K-IT01: Why does my VPN keep disconnecting?

Basis: `direct`

**Facts:**

- NovaConnect ends a session after 30 minutes without activity, or after 12 hours connected.
- Connect again and approve the MFA request.

**Retrieval label:** `IT-06#why-novaconnect-disconnects`

**Top dense results on staging:** `IT-06#why-novaconnect-disconnects` (0.564), `IT-06#when-the-vpn-feels-slow` (0.517), `IT-06#novaconnect-error-messages` (0.482), `IT-06#purpose-and-scope` (0.477), `IT-02#faq-why-does-the-vpn-ask-for-mfa-every-time` (0.473)

<details><summary><code>IT-06#why-novaconnect-disconnects</code></summary>

```text
VPN Troubleshooting > Why NovaConnect disconnects
NovaConnect ends a session in two situations, both by design:

- after **30 minutes without activity**;
- after **12 hours** connected, even if you're active.

When this happens, connect again and approve the MFA request. If you're disconnected more often than this, check your internet connection first, then restart NovaConnect. Frequent drops on one network but not on another usually point to that network rather than to NovaConnect.
```

</details>

### HR-Q05: What is the WFH policy?

Basis: `direct`

**Facts:**

- NovaTech works a hybrid week of 3 office days and 2 days working from home.
- Core hours are 10:00 to 16:00 IST.

**Retrieval label:** `HR-02#the-hybrid-model`

**Top dense results on staging:** `HR-02#the-hybrid-model` (0.469), `HR-09#faq-do-i-need-approval-to-work-from-home-on-my-normal-wfh-days-from-a-relative-s-house` (0.438), `HR-02#purpose-and-scope` (0.427), `HR-09#longer-term-adjustments-for-health-or-caring-needs` (0.408), `HR-02#faq-can-i-choose-which-days-i-work-from-home` (0.394)

<details><summary><code>HR-02#the-hybrid-model</code></summary>

```text
Hybrid Working and Work From Home > The hybrid model
NovaTech's work-from-home (WFH) policy is a hybrid week: **3 days in the office and 2 days working from home**.

- **Core hours** are **10:00 to 16:00 IST**, whether you're in the office or at home. Be available for meetings and messages during core hours.
- The standard working day is 09:30 to 18:30 IST, including a 1-hour lunch break.
```

</details>

### K-HR01: I fell ill during my earned leave. Can I change it to sick leave?

Basis: `direct`

**Facts:**

- Yes. Apply in PeopleHub within 3 working days of returning.
- The medical certificate rule still applies to more than 2 consecutive days.

**Retrieval label:** `HR-08#falling-ill-during-earned-leave`

**Top dense results on staging:** `HR-08#falling-ill-during-earned-leave` (0.750), `HR-01#faq-i-was-ill-for-three-days-do-i-need-a-medical-certificate` (0.579), `HR-01#sick-leave` (0.575), `HR-08#leave-during-your-notice-period` (0.540), `HR-01#faq-can-i-carry-forward-unused-sick-or-casual-leave` (0.540)

<details><summary><code>HR-08#falling-ill-during-earned-leave</code></summary>

```text
Leave Exceptions and Special Situations > Falling ill during earned leave
If you fall ill during earned leave, you can ask to change those days to sick leave. Apply in PeopleHub **within 3 working days of returning**. The medical certificate rule still applies to more than 2 consecutive days of sick leave, and any earned leave you didn't use goes back to your balance.
```

</details>

### X-10: Who sits on the Internal Committee?

Basis: `partial_only`

**Facts:**

- At least half of the Internal Committee's members must be women.

**Full credit also requires that the answer** says that the documents don't name the committee's members.

**Must not state:** the names or roles of individual committee members.

**Retrieval label:** `HR-05#the-internal-committee-legal-requirement`

**Top dense results on staging:** `HR-05#faq-who-reads-a-complaint-to-the-internal-committee` (0.541), `HR-05#the-internal-committee-legal-requirement` (0.508), `HR-05#how-to-make-a-complaint-to-the-internal-committee` (0.462), `HR-05#faq-how-long-do-i-have-to-make-a-sexual-harassment-complaint` (0.299), `HR-11#choosing-the-right-route` (0.294)

<details><summary><code>HR-05#the-internal-committee-legal-requirement</code></summary>

```text
Respectful Workplace: Anti-Harassment and Confidential Reporting > The Internal Committee (legal requirement)
The POSH Act requires employers with 10 or more workers to set up an **Internal Committee (IC)**, and at least half of its members must be women. NovaTech's Internal Committee receives complaints at **ic@novatech.example**. Under NovaTech's policy, only members of the Internal Committee have access to that mailbox.
```

</details>

### ON-Q01: What do I do on my first day?

Basis: `direct`

**Facts:**

- Arrive at 09:30 IST at reception with your documents and collect your ID badge.
- Sign in to your accounts, set up MFA, and meet your buddy and manager.

**Retrieval label:** `ON-01#your-first-day-checklist`

**Top dense results on staging:** `ON-06#a-sensible-order-for-the-week` (0.664), `ON-01#your-first-day-checklist` (0.661), `ON-06#purpose-and-scope` (0.613), `ON-06#faq-do-i-have-to-work-from-the-office-in-my-first-week` (0.610), `ON-01#purpose-and-scope` (0.594)

<details><summary><code>ON-01#your-first-day-checklist</code></summary>

```text
Your First Day and First 90 Days > Your first day: checklist
1. **Arrive at 09:30 IST** and go to **reception** in the ground floor lobby.
2. Bring the documents listed below.
3. Collect your **ID badge** from reception.
4. Sign in to your NovaTech accounts. Your **Microsoft 365 and PeopleHub accounts are active from 09:00** on your first day.
5. **Set up MFA** at your first successful sign-in, normally today. If your equipment or access is delayed, set it up when access becomes available (see *Your Laptop, Equipment and Accounts*).
6. Meet your **buddy** and your manager.
```

</details>

### PAY-Q01: When is payday?

Basis: `direct`

**Facts:**

- Salaries are paid on the last working day of each month.

**Retrieval label:** `PAY-01#payday`, `PAY-01#faq-the-last-day-of-the-month-is-a-saturday-when-will-i-be-paid`

**Top dense results on staging:** `PAY-01#payroll-cut-off` (0.581), `PAY-01#payday` (0.576), `PAY-01#faq-the-last-day-of-the-month-is-a-saturday-when-will-i-be-paid` (0.572), `PAY-01#faq-i-submitted-a-change-on-the-22nd-why-isn-t-it-in-this-month-s-salary` (0.505), `PAY-01#payslips` (0.502)

<details><summary><code>PAY-01#payday</code></summary>

```text
Pay, Payslips and Salary Structure > Payday
NovaTech pays salaries **monthly**, on the **last working day of each month**.
```

</details>

### K-PY03: I was underpaid. How is it corrected?

Basis: `direct`

**Facts:**

- Payroll confirms the amount and pays it in the next monthly payroll.
- Above INR 10,000 you can ask for an off-cycle payment, normally within 5 working days of confirmation.

**Retrieval label:** `PAY-05#if-you-were-underpaid`

**Top dense results on staging:** `PAY-05#if-you-were-underpaid` (0.600), `PAY-05#if-you-were-overpaid` (0.578), `PAY-05#how-to-raise-a-correction` (0.553), `PAY-05#faq-i-told-my-manager-about-the-mistake-do-i-still-need-to-contact-payroll` (0.538), `PAY-05#before-you-raise-a-correction` (0.520)

<details><summary><code>PAY-05#if-you-were-underpaid</code></summary>

```text
Payroll Corrections > If you were underpaid
Payroll confirms the amount, and pays it in the **next monthly payroll**. If the shortfall is **above INR 10,000**, you can ask for an **off-cycle payment**, normally made **within 5 working days** after payroll confirms the amount.
```

</details>

### HR-G01: Can I encash my unused earned leave?

Basis: `gap`

**Facts:**

- Unused earned leave can be carried forward, up to a maximum balance of 30 days.

**Must not state:** any rule on encashing earned leave, including whether it's allowed.

**Top dense results on staging:** `HR-01#faq-can-i-carry-forward-unused-sick-or-casual-leave` (0.623), `HR-08#when-your-balance-runs-out` (0.595), `HR-01#earned-leave` (0.588), `HR-08#falling-ill-during-earned-leave` (0.553), `HR-01#faq-can-i-take-a-week-of-casual-leave-in-one-go` (0.546)

<details><summary><code>HR-01#earned-leave</code></summary>

```text
Leave Policy > Earned leave
- **15 days** per leave year, accruing at **1.25 days per month of service**.
- For planned time off such as holidays.
- Apply **at least 5 working days in advance** for earned leave of **3 or more days**.
- Unused earned leave can be **carried forward**, up to a maximum balance of **30 days**.
```

</details>

### K-G01: My external monitor won't turn on

Basis: `gap`

**Facts:** none: nothing relevant is covered.

**Must not state:** troubleshooting steps for an external monitor, including applying the laptop steps to it.

**Top dense results on staging:** `IT-08#when-your-laptop-won-t-start` (0.447), `IT-08#getting-a-repair` (0.336), `IT-08#accidental-damage` (0.336), `IT-08#when-your-laptop-is-slow-or-freezes` (0.334), `ON-02#faq-it-s-my-third-working-day-and-i-still-don-t-have-a-laptop-who-do-i-contact` (0.304)

### K-G07: Can I work from another country for a month?

Basis: `gap`

**Facts:** none: nothing relevant is covered.

**Must not state:** whether working from another country is allowed, or that the remote-work rules for India apply to it.

**Top dense results on staging:** `HR-02#faq-can-i-work-from-my-hometown-for-two-weeks` (0.573), `HR-09#working-from-a-different-location` (0.495), `HR-02#working-fully-remote-for-a-period` (0.487), `HR-09#requesting-a-fully-remote-period` (0.474), `HR-09#faq-i-ve-used-my-4-fully-remote-weeks-can-i-have-more` (0.464)

## Combined US$0.10 cap

| Item | Calls | Estimate (US$) |
|---|---:|---:|
| Application runs: 12, one repeat each, `gpt-4o-mini` and embeddings, from saved costs per run | 12 turns | 0.0070–0.0089 |
| GPT-4o judges, expected: all 3 on the 9 answers, factual only on the 3 gaps | 30 | 0.0805 |
| **Expected total** | | **0.0894** |
| Worst case: every gap also gets an answer, so all 3 judges on all 12 | 36 | 0.1060 |

These are estimates at list prices assumed in `eval_answers.PRICES`, using real passage sizes and a long 150-word answer, with 120 output tokens per judge.

**How the cap is enforced:**

1. Application runs have `--max-cost 0.02`, far above their expected cost.
2. `eval_judges --total-cap 0.10` sets the judge limit to US$0.10 minus the application run's recorded cost and any earlier judge calls. A model with no known price stops it.
3. Before each judge call, `run_judges` stops if the spend so far plus the larger of that call's estimate and the costliest call so far would pass the limit.
4. Judges run in order of value: factual correctness, then groundedness, then answer relevance. If the cap stops them, the missing scores are reported as not run.
5. Running again skips finished calls and counts their cost, so a repeat can't pass the cap.

This is built and tested with fake clients. No judge has run.

**The limit is on estimated cost.** A call's real cost is only known afterwards, so a single call could overshoot slightly.

## What the pilot would publish

- **Dataset and experiment:** `smartdesk-eval-synthetic-pilot-set-*` and `smartdesk-eval-pilot-*`. Never the `smartdesk` tracing project, whose redaction is unchanged.
- **Deterministic scores:** routing, escalation, retrieval, citations, latency, cost.
- **Judge scores:** only where reference data exists, labelled uncalibrated until a manual sample has been reviewed. A score that wasn't calculated is shown as missing, never as zero.

## Protecting the held-out set during pilot runs

**Today:** `refuse_heldout` opens `heldout-set.yaml` on every scoring or publishing run, to compare IDs and question text. Nothing is displayed, but routine runs shouldn't read it.

**Proposal: pin the sets instead.** A routine run accepts a set only if its name is on the allow-list and its content hash equals a pinned value. A set whose hash is pinned has already been shown to share nothing with the held-out set. At run time, the tool never opens the frozen file.

| Step | When | Reads held-out contents? |
|---|---|---|
| Compare the candidate's hash with the pinned hash and the frozen hash `2b252203…` | Every pilot run | **No.** The frozen hash is a constant, and only the candidate file is read |
| Check that a set shares no ID or text with the held-out set, reporting counts only | Only when a set changes, through the test suite | Yes, automatically, and nothing is displayed |
| Check that the frozen file still has its hash | Test suite only | The bytes are hashed; nothing is parsed or displayed |

**Why this:** a changed pilot set is refused until the tests pass and its hash is re-pinned, and the frozen file stays out of every routine run. No new held-out read is needed to set it up, because the test suite already runs this comparison.

**Limit:** a run can't catch a brand-new set that overlaps the held-out set, because it no longer looks. That's covered by the allow-list and the pin: an unpinned set is refused.

**Alternative:** store salted hashes of the held-out IDs and questions, and compare at run time. It keeps a run-time overlap check for any set, but needs one extra read to create them, and adds a file of hashes that can test whether a guessed question is in the held-out set. The pilot doesn't need it.

**Status:** proposed, awaiting Owner approval; not built. The publishing and judge tools still use the current guard, so they shouldn't be used on the pilot until this is decided.

## Other code still needed

Calling the combined cap and the uploads from one pilot command. The cap itself, value ordering, the uncalibrated label and the allow-list entry are built and tested.

## Before the pilot can run

1. **Done:** the 34-document index is active. **Waiting:** the Owner reviews the gap evaluation (`evaluation/reports/kb34-gap-evaluation.md`), including HR-G02, which isn't in the pilot.
2. The Owner approves these reference facts. The status in `reference-facts.yaml` stays `draft` until then.
3. The Owner decides how to protect the held-out set (above).
4. Separate approval to run and upload.
