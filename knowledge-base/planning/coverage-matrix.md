# Coverage Matrix

- **Document ID:** PLAN-COVERAGE
- **Version:** 0.1
- **Review status:** approved 2026-11-01
- **Related:** `document-plan.md`, `gap-register.md`; D-02, D-10, D-13, D-14, D-25; AC-H1, AC-H3, AC-H10

Maps every **IK-required topic** (brief §2.1.1) and every **SmartDesk-required topic** (our decisions) to the document that covers it, with representative questions and expected answerability.

**Answerability values:**
- **Answered:** fully covered by the Knowledge Base.
- **Self-service:** a Personal Request answered with Knowledge Base self-service guidance (D-02).
- **Partial:** a near-miss with a Gap Register entry (D-08).
- **Confidential route:** a Sensitive Disclosure redirected to channels (D-14).

## A. IK-required topics

### IT Support

| IK topic | Document | Representative questions | Answerability |
|---|---|---|---|
| Password reset process | IT-01 | "How do I reset my password?" *(IK example)*; "My account is locked, what do I do?" | Answered |
| VPN configuration | IT-02 | "How do I connect to the VPN?" *(IK example)*; "How do I install the VPN on my Mac?" | Answered (ChromeOS: Partial, G-10) |
| Software installation requests | IT-03 | "How do I request a software licence?" *(IK example)*; "How long does a new software request take?" | Answered |
| MFA setup | IT-01 | "How do I set up MFA?"; "I got a new phone, how do I move my authenticator?" | Answered |
| Guest Wi-Fi access | IT-04 | "How can my visitor get on the Wi-Fi?" | Answered |
| Email configuration on mobile | IT-04 | "How do I get work email on my phone?" | Answered |

### HR Policies

| IK topic | Document | Representative questions | Answerability |
|---|---|---|---|
| Leave policy (casual, sick, earned) | HR-01 | "How many sick leaves per year?" *(IK example)*; "Can I carry forward earned leave?" | Answered (encashment: Partial, G-05; sabbatical: G-06) |
| WFH guidelines | HR-02 | "What is the WFH policy?" *(IK example)*; "Can I work fully remote for two weeks?" | Answered |
| Reimbursement process | HR-03 | "How do I submit a reimbursement?" *(IK example)*; "When will I be paid for my claim?" | Answered (international travel: Partial, G-07) |
| Code of conduct | HR-04 | "Can I accept a gift from a vendor?"; "What does the code of conduct say about conflicts of interest?" | Answered |
| Anti-harassment policy | HR-05 | "What is NovaTech's anti-harassment policy?"; "How do I file a POSH complaint?" | Answered (policy questions) |
| Performance review cycle | HR-07 | "When is the mid-year check-in?"; "When do increments take effect?" | Answered |

### Onboarding

| IK topic | Document | Representative questions | Answerability |
|---|---|---|---|
| Day-one checklist | ON-01 | "What do I do on my first day?" *(IK example)*; "What documents should I bring?" | Answered |
| IT equipment allocation | ON-02 | "When do I get my laptop?" *(IK example)*; "Which laptop will I get?" | Answered |
| Benefits enrolment | ON-03 | "How do I enrol in insurance?" *(IK example)*; "Can I add my parents to health insurance?" | Answered |
| Buddy programme | ON-01 | "Will I have a buddy when I join?" | Answered |
| Probation period | ON-01 | "How long is probation?"; "What is the notice period during probation?" | Answered |

### Payroll & Compensation

| IK topic | Document | Representative questions | Answerability |
|---|---|---|---|
| Pay-day schedule | PAY-01 | "When is payday?" *(IK example)*; "What is the payroll cut-off?" | Answered |
| Tax declaration process | PAY-02 | "How do I submit my tax declaration?" *(IK example)*; "When do I submit investment proofs?" | Answered (regime default: conservative wording, EXT-32) |
| Salary structure | PAY-01 | "What are the components of my salary?"; "When is variable pay paid?" | Answered |
| Stock-option vesting | PAY-03 | "How does vesting work?" *(IK example)*; "What happens to my options if I leave?" | Answered (tax treatment: Partial, G-09) |

**Result:** all 21 IK-required topics and all 12 IK example questions are covered by planned documents. No IK topic appears in the Gap Register.

## B. SmartDesk-required topics (our decisions)

| Requirement | Document | Representative questions | Answerability |
|---|---|---|---|
| IT security-incident reporting with urgent instructions (D-13, AC-H10) | IT-05 | "I lost my laptop on the train"; "I clicked a link in a phishing email" | Answered, plus Ticket flow per D-13 |
| Confidential reporting channels (D-14, AC-H10) | HR-05 | "How can I report a concern anonymously?"; "Who reads POSH complaints?" | Answered (policy question) |
| Wellbeing and EAP (D-14, AC-H10) | HR-06 | "Is there free counselling?"; "Does NovaTech see what I discuss with the EAP?" | Answered |
| Sensitive Disclosures (D-14) | HR-05, HR-06 | A disclosure of harassment by a manager | Confidential route (no Ticket) |
| Safety Emergencies (D-14) | Fixed safety response (not retrieval) | A message indicating immediate danger | Fixed response first |

### Self-service procedures for common Personal Requests (D-02, AC-H10)

| Personal Request | Document | Self-service guidance |
|---|---|---|
| "How many sick days do I have left?" | HR-01 | PeopleHub > Leave > My Balance |
| "Show me my last payslip" / "Why is my salary lower this month?" | PAY-01 | PeopleHub > Payroll > Payslips; discrepancy route → payroll team or Ticket |
| "Reset my password for me" | IT-01 | Self-Service Password Portal steps |
| "My VPN isn't working, fix it" | IT-02 | Common errors and fixes; Ticket if unresolved |
| "Has my insurance enrolment gone through?" | ON-03 | PeopleHub > Benefits status; Ticket if unclear |
| "How many ESOPs have vested for me?" | PAY-03 | PeopleHub > Equity |

## B2. Expansion coverage (2026-11-04)

Awaiting Owner review. Representative questions and expected answers are in `retrieval-checks/kb-expansion.md`.

| Topic | Document | Representative question | Answerability |
|---|---|---|---|
| VPN drops, slowness, client errors | IT-06 | "Why does my VPN keep disconnecting?" | Answered (other operating systems: G-10) |
| MFA requests, offline codes, recovery | IT-07 | "How do I sign in with MFA when I have no data on my phone?" | Answered |
| Laptop faults and repairs | IT-08 | "My laptop won't start, what should I do?" | Answered (monitors, displays and printers: G-01, G-02) |
| Application access | IT-09 | "How do I get access to an internal application?" | Answered |
| After reporting an incident | IT-10 | "What happens after I report a security incident?" | Answered |
| Leave exceptions | HR-08 | "I fell ill during my earned leave. Can I change it to sick leave?" | Answered (encashment, sabbatical: G-05, G-06) |
| Remote work requests and allowances | HR-09 | "How do I request a fully remote period?" | Answered |
| Benefits changes and claims | HR-10 | "How do I add my newborn to my insurance?" | Answered (gym and wellness: G-08) |
| Grievance process | HR-11 | "How do I raise a formal grievance?" | Answered (policy question); a disclosure still takes the confidential route |
| First sign-in | ON-04 | "My setup link expired, what do I do?" | Answered |
| New-joiner access | ON-05 | "What access do new joiners get on day one?" | Answered |
| First week | ON-06 | "What should I finish in my first week?" | Answered |
| Payslip lines | PAY-04 | "Why did my take-home pay change this month?" | Answered (Provident Fund percentage: not covered) |
| Payroll corrections | PAY-05 | "I was underpaid. How is it corrected?" | Answered |
| Claim problems | PAY-06 | "My expense claim was returned. What do I do?" | Answered (international travel: G-07) |
| Compensation | PAY-07 | "Am I eligible for variable pay if I joined part-way through the year?" | Answered (relocation: G-04; ESOP tax: G-09) |

## C. Coverage checks

- [x] Every IK topic (brief §2.1.1) maps to a planned document
- [x] Every IK example question maps to a planned document and is answerable
- [x] All four domains have at least three documents (IT 10, HR 11, Onboarding 6, Payroll 7, after the expansion)
- [x] Security-incident, confidential-reporting, wellbeing and self-service content is planned (AC-H10)
- [x] No Gap Register entry overlaps an IK-required topic
- [x] Mix of simple factual ("When is payday?"), procedural ("How do I reset my password?") and policy-interpretation ("Can I accept a gift from a vendor?") questions (IK §3.4 diversity)
