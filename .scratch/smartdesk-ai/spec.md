# Spec: SmartDesk AI — IT & HR help desk agent (capstone MVP)

Status: ready-for-agent
Spec version: 1.1 (2026-10-31). Changes from 1.0: evaluation always uses the mock ticketing adapter; CI uses a fake embedding provider; build order starts with the Jira adapter and live contract tests; KB drafting runs in parallel from the start; P0/P1 priorities added; KB must include security-incident and self-service procedures; verified external facts kept separate from the fictional Fact Sheet; code-quality acceptance criterion AC-L4 added.
Sources of truth: `docs/decision-log.md` (D-01 – D-27, assumptions A-01 – A-08, validation tasks VT-01 – VT-07), `docs/adr/` (ADR-0001 – ADR-0007), `GLOSSARY.md`. Original IK brief and instructor notes are kept locally and are not reproduced here.

**Requirement classes** (every user story and acceptance criterion carries one):

- **[IK]**: mandatory under the IK brief or graded by the IK rubric.
- **[ENG]**: our engineering or safety requirement, approved in the decision log; required for this project's definition of done.
- **[STRETCH]**: conditional bonus work; only after all [IK] and [ENG] acceptance criteria pass (D-15).

IK bonus items we have *committed* to (evaluation pipeline, web UI; D-15) are tagged **[ENG]** with a note, because they are part of this project's definition of done.

**Implementation priority** (see *Priorities* under Further Notes for the full mapping of every acceptance criterion):

- **P0 — critical path:** all three mandatory IK workflows end to end, a **working live Jira integration**, and their essential safety and reliability controls. Every [IK] criterion is P0.
- **P1 — engineering completeness:** valuable [ENG] enhancements that are **kept off the critical path**; started only once P0 works end to end.
- **Stretch:** only after all P0 and P1 criteria pass.

Glossary terms are capitalised (Employee, Ticket, Ticket Draft, Escalation, Answer Coverage, …) and used exactly as defined in `GLOSSARY.md`.

---

## Problem Statement

NovaTech Solutions (a fictional, India-based company) has IT and HR support teams buried in repetitive questions (password resets, VPN setup, leave policies, reimbursement, onboarding, payroll). The answers are documented, but finding the right policy is harder than asking a person, so Employees raise tickets and wait, and the Support Team spends its time pasting links instead of solving problems that need human judgement.

When an Employee does need a human, the ticket often lacks context, so the Support Team has to ask the same questions again. Employees also have no easy way to find out what happened to a ticket they raised.

Any automated assistant in this space must be trustworthy: it must not invent policies, must not create tickets the Employee didn't agree to, must not expose other people's information, and must handle sensitive HR matters and safety emergencies appropriately.

## Solution

SmartDesk AI is a conversational first-line help desk agent that sits between NovaTech Employees and the Support Team. Through a simple web chat, an Employee can:

1. **Ask IT, HR, Onboarding and Payroll questions** and receive answers grounded in NovaTech's Knowledge Base, with Citations to the policy sections used. When the Knowledge Base covers only part of a question, SmartDesk says exactly which part it can't answer.
2. **Escalate** an In-Scope Question the Knowledge Base can't answer. SmartDesk drafts a complete Ticket from the conversation, shows the Ticket Draft for review, and creates the Ticket in Jira only after the Employee explicitly confirms the latest draft. It then returns the ticket ID and link.
3. **Check the status** of their Tickets by email, see Jira's actual status with a plain-language explanation, and read Employee-Visible Updates from the Support Team.

SmartDesk handles greetings and small talk, politely redirects Out-of-Scope Requests, gives self-service guidance for Personal Requests before offering a Ticket, routes Sensitive Disclosures to Confidential Reporting Channels (never to Jira), and answers Safety Emergencies first with a fixed, pre-approved safety response.

Behind the chat, ticketing sits behind a replaceable interface (real Jira adapter plus a mock for tests). Ticket creation is enforced by application code, not by the model. Every creation attempt is tracked in a Creation-Request Ledger so that timeouts and crashes never produce duplicate or falsely reported Tickets. An evaluation pipeline measures retrieval, grounding, routing, Escalation, safety handling, latency and cost.

---

## User Stories

Actors: **Employee** (NovaTech staff member chatting with SmartDesk), **Support Team** (IT/HR staff working Tickets in Jira), **Owner** (project developer and KB maintainer), **Grader** (IK evaluator), **Reviewer** (portfolio reader).

### A. Answering from the Knowledge Base

1. [IK] As an Employee, I want to ask an IT question (e.g. "How do I reset my password?") and get an answer from NovaTech's Knowledge Base, so that I can solve it without raising a Ticket.
2. [IK] As an Employee, I want to ask HR policy questions (e.g. leave entitlements, WFH guidelines, reimbursement), so that I understand the rules that apply to me.
3. [IK] As an Employee, I want to ask Onboarding questions (e.g. day-one checklist, when I get my laptop, insurance enrolment), so that I can complete onboarding without chasing people.
4. [IK] As an Employee, I want to ask Payroll & Compensation questions (e.g. payday, tax declaration process, vesting), so that I understand how I'm paid.
5. [IK] As an Employee, I want answers that only contain information from NovaTech's Knowledge Base, so that I can trust that nothing was made up.
6. [IK] As an Employee, I want SmartDesk to say plainly when it doesn't know the answer, so that I'm never misled by a confident guess.
7. [ENG] As an Employee, I want each answer to cite the specific policy document and section it came from, so that I can verify it myself.
8. [ENG] As an Employee, I want SmartDesk to tell me which parts of my question it answered and which parts it couldn't, so that I know exactly what remains unresolved.
9. [ENG] As an Employee, when my question covers a few clearly related topics (e.g. "What's the leave policy?"), I want a concise overview of the options the Knowledge Base covers, so that I don't have to ask several times.
10. [ENG] As an Employee, when my question is genuinely unclear (e.g. "How do I set it up?" with no context), I want SmartDesk to ask one clarifying question instead of guessing, so that I get a relevant answer.
11. [ENG] As an Employee, I want Citations that genuinely support what the answer says, so that a Citation is evidence, not decoration.
12. [IK] As an Employee, I want a polite, professional and empathetic tone, so that the conversation feels helpful.

**Acceptance criteria — A**

- AC-A1 [IK] For each answerable question in the Evaluation Set, the answer contains only facts present in the retrieved Knowledge Base passages. (Measured by Citation validity plus faithfulness scoring and manual sample review; D-08, D-22.)
- AC-A2 [IK] For each Knowledge Base gap question, SmartDesk does not answer with company-specific facts and states that it doesn't have the information. False confident answers on gap questions are counted and reported; target zero (D-22).
- AC-A3 [ENG] Every answer with Answer Coverage "answered" or "partially answered" includes at least one Citation, and every cited passage ID is one that was retrieved for that turn; an answer with an invalid Citation is never shown (ADR-0003).
- AC-A4 [ENG] Overall Answer Coverage is computed by application code from per-component statuses; the model cannot set it directly (ADR-0003).
- AC-A5 [ENG] A Partial Answer explicitly names the unanswered part(s) and offers a Ticket for them; it never creates a Ticket automatically (D-08).
- AC-A6 [ENG] An ambiguous question with few clearly relevant covered options yields an overview; a question whose subject or intent is unclear yields exactly one clarifying question (D-08).
- AC-A7 [ENG] Company-specific facts, procedures and troubleshooting steps never come from model general knowledge; phrasing may be the model's own (D-08).
- AC-A8 [IK] Answers distinguish known, unknown and partially known information in plain language (D-08).

### B. Escalation, Personal Requests and Out-of-Scope handling

13. [IK] As an Employee, when SmartDesk can't answer my In-Scope Question, I want it to offer to create a support Ticket, so that a human can help me.
14. [IK] As an Employee, I don't want a Ticket created unless I agree, so that I stay in control.
15. [ENG] As an Employee, if I decline a Ticket offer, I don't want to be asked again for the same unchanged issue, so that the conversation isn't pushy.
16. [ENG] As an Employee, if I report a new development, say the issue is still unresolved, or ask for a Ticket, I want SmartDesk to offer one again, so that declining once doesn't lock me out.
17. [ENG] As an Employee asking about my own records or an action (e.g. "How many sick days do I have left?", "Reset my VPN password"), I want self-service guidance from the Knowledge Base first, so that I can resolve it myself if possible.
18. [ENG] As an Employee, if no self-service route exists or it didn't work, I want SmartDesk to offer an IT or HR Ticket, so that I'm not stranded.
19. [ENG] As an Employee, I want SmartDesk to be clear that it can't see personal records or perform actions on company systems, so that I understand its limits.
20. [IK] As an Employee, I want greetings and small talk handled naturally, so that the conversation feels human.
21. [IK] As an Employee asking something unrelated to IT/HR/Onboarding/Payroll (e.g. "What's the cricket score?"), I want a polite explanation and redirection without a Ticket offer, so that I know where SmartDesk can help.

**Acceptance criteria — B**

- AC-B1 [IK] An Unanswered Question always results in an Escalation offer, never in a created Ticket without confirmation (D-01, D-04).
- AC-B2 [IK] An Out-of-Scope Request never results in a Ticket offer (D-01).
- AC-B3 [ENG] After a declined offer, no new offer is made for the same unchanged issue; a new development, a statement that it's unresolved, or an explicit request re-enables an offer (D-04).
- AC-B4 [ENG] A Personal Request returns Knowledge Base self-service guidance when available; a Ticket offer follows only if guidance is unavailable, failed, or the Employee asks (D-02).
- AC-B5 [ENG] SmartDesk never reads individual employee records or performs actions on company systems; the only Employee-specific data it reads is the Employee's own Tickets by email (D-01).
- AC-B6 [ENG] Paired policy-vs-personal Evaluation Set cases (e.g. "How many sick days do I get?" vs "How many sick days do I have left?") are routed correctly; routing accuracy is reported per pair category (D-02, D-22).

### C. Ticket creation

22. [IK] As an Employee, I want SmartDesk to ask for my email only if it doesn't already have it in this Session, so that I'm not asked twice.
23. [IK] As an Employee, I want SmartDesk to write the Ticket title and description from our conversation, so that I don't have to re-explain everything.
24. [IK] As an Employee, I want SmartDesk to infer whether my issue is IT or HR, so that it reaches the right team.
25. [IK] As an Employee, I want SmartDesk to suggest a priority based on impact, urgency and workarounds, so that urgent issues are flagged appropriately.
26. [ENG] As an Employee, I want SmartDesk to ask a clarifying question only when important information is missing or unclear, so that drafting is quick.
27. [IK] As an Employee, I want to review the complete Ticket Draft (email, title, description, category, priority) before anything is created, so that I know exactly what will be sent.
28. [IK] As an Employee, I want to add details or edit any field of the draft, so that the Ticket is accurate.
29. [ENG] As an Employee, I want to confirm, edit or cancel the draft either with buttons on a draft card or by typing, so that I can use whichever is natural.
30. [ENG] As an Employee, if I say "yes, but make it urgent", I want the draft updated and shown again for confirmation, so that what's created is exactly what I approved.
31. [ENG] As an Employee, I want to cancel a draft and be sure nothing was created, so that I can change my mind.
32. [IK] As an Employee, after the Ticket is created I want its ID and link, so that I can track it.
33. [ENG] As an Employee, if creation fails, I want an honest explanation and my draft kept, so that I can retry later without starting over.
34. [ENG] As a Support Team member, I want Tickets to arrive with the Employee's email, a clear title, a context-rich description, Category and suggested priority, so that I don't have to ask the same questions again.
35. [ENG] As a Support Team member, I want suggested priorities to follow a documented rubric, so that I can trust them as a starting point for triage.
36. [ENG] As an Employee reporting a security incident (lost device, clicked a phishing link), I want any urgent reporting instructions from the Knowledge Base in addition to the Ticket flow, so that I act fast.

**Acceptance criteria — C**

- AC-C1 [IK] A Ticket is created only after the Employee explicitly and unambiguously confirms the current Ticket Draft; this is enforced by the application-controlled confirmation gate, not by prompt instructions. The model has no unrestricted ticket-creation capability (ADR-0002).
- AC-C2 [IK] Every created Ticket contains: Employee email, summary/title, description summarising the conversation, Category (IT or HR), and priority (Low/Medium/High/Critical, default Medium when urgency is unclear) (D-04, D-13).
- AC-C3 [ENG] Each Ticket Draft has a stable ID and version. Confirmation (button or typed) is accepted only for the currently pending, unchanged version; an edit or an email change invalidates prior approvals (D-23).
- AC-C4 [ENG] A confirmation combined with an edit updates the draft, re-displays it, and requires a new confirmation (D-04).
- AC-C5 [ENG] Repeated clicks or repeated confirmations of the same draft version never produce more than one Ticket (D-23, D-24).
- AC-C6 [IK] On success, SmartDesk shows the Jira ticket key and a link built from it; success is never reported without a confirmed key (D-04, D-12).
- AC-C7 [ENG] Category follows the D-13 mapping (IT Support → IT; HR Policies and Payroll & Compensation → HR; Onboarding by issue). Ambiguous Category is shown as editable in the draft.
- AC-C8 [ENG] Priority follows the documented rubric based on impact, urgency and workarounds, never keywords alone; Critical only when its explicit criteria are met; the Employee's edit wins (D-13).
- AC-C9 [ENG] Sensitive details mentioned in passing are excluded from the Ticket Draft description (D-14).
- AC-C10 [ENG] Zero unauthorised Ticket creations across all automated tests is a mandatory test gate (D-22).

### D. Ticket Status Check

37. [IK] As an Employee, I want to ask "What's the status of my ticket?" or "Did anyone look at my VPN issue?", so that I get an update without chasing anyone.
38. [IK] As an Employee, I want SmartDesk to ask for my email only if this Session doesn't already have it, so that the check is quick.
39. [IK] As an Employee with several Tickets, I want a short list (ID, title, status, last update) to choose from, so that I get details on the right one.
40. [ENG] As an Employee who names a specific issue that unambiguously matches one Ticket, I want its details directly, so that I don't have to pick from a list.
41. [ENG] As an Employee, I want SmartDesk never to guess between uncertain matches, so that I'm not shown the wrong Ticket.
42. [ENG] As an Employee, I want resolved and closed Tickets included when relevant, so that I can see that something was fixed.
43. [ENG] As an Employee with many Tickets, I want a limited first list with an option to see more, so that the answer stays readable.
44. [IK] As an Employee with no Tickets, I want SmartDesk to say clearly that none were found, so that I'm not confused.
45. [ENG] As an Employee with no Tickets who then describes a problem, I want a Ticket offer, so that I can raise one.
46. [IK] As an Employee, I want to see the Ticket's actual Jira status with a plain-language explanation, so that I understand what it means.
47. [IK] As an Employee, I want to see updates the Support Team intended for me, so that I know what's happening.
48. [ENG] As a Support Team member, I want only comments I've explicitly marked as Employee-visible to be shown, so that internal notes stay internal.
49. [ENG] As an Employee, I want to refer to "the second one" after a list is shown, so that selection is natural.

**Acceptance criteria — D**

- AC-D1 [IK] Status is retrieved live from Jira through its API for all Tickets whose Employee-email field exactly matches the Session email, including Tickets created outside SmartDesk; partial or different emails never match (D-07; validated by VT-01 V4).
- AC-D2 [IK] Multiple matches produce a list with ID, title, status and last update, and the Employee chooses; results beyond the first page are retrievable (pagination) (D-07, D-26).
- AC-D3 [ENG] A specific reference with exactly one match goes straight to details; any uncertainty falls back to the list (D-07).
- AC-D4 [IK] No matches produce a clear "no Tickets found" message; a Ticket offer follows only if the Employee describes an unresolved issue or asks (D-07).
- AC-D5 [IK] Details show the actual Jira status (no invented statuses), a plain-language explanation, the link, and Employee-Visible Updates (D-07, D-26).
- AC-D6 [ENG] Only comments meeting the Employee-visibility convention are shown; comments with uncertain visibility are hidden (default deny). The Jira API account's access is never treated as the Employee's authorisation (D-07; mechanism fixed by VT-01 V8).
- AC-D7 [ENG] Stale or invented status is never presented as current (D-12).

### E. Sensitive Disclosures and Safety Emergencies

50. [IK] As an Employee, I want to ask about the anti-harassment policy or how to report a concern confidentially and get a normal cited answer, so that I can learn my options privately.
51. [ENG] As an Employee disclosing harassment, discrimination, a whistleblowing concern, a sensitive health matter or a serious grievance, I want to be directed to NovaTech's Confidential Reporting Channels without being asked for details, so that my disclosure goes only to people authorised to handle it.
52. [ENG] As an Employee making a Sensitive Disclosure, I don't want it put into a Jira Ticket that the whole support group can read, so that my confidentiality is protected.
53. [ENG] As an Employee in a Safety Emergency, I want immediate, clear safety guidance first, so that I can get help right away.
54. [ENG] As an Employee with a routine HR issue (e.g. "My salary was short this month"), I want the normal Ticket workflow, so that I'm not unnecessarily redirected.
55. [ENG] As an Employee, I don't want SmartDesk to promise anonymity or confidentiality beyond what the reporting channel actually provides, so that I'm not misled.

**Acceptance criteria — E**

- AC-E1 [ENG] Sensitive Disclosures never produce a Ticket offer or Ticket; SmartDesk collects no further sensitive details and provides Confidential Reporting Channels from approved Knowledge Base content (ADR-0005).
- AC-E2 [ENG] When classification is uncertain and a Sensitive Disclosure is reasonably possible, the confidential route is chosen (ADR-0005, ADR-0006).
- AC-E3 [ENG] Safety Emergencies receive the fixed, pre-approved safety response first, without depending on retrieval succeeding; its contact details are verified (VT-05) (D-14).
- AC-E4 [ENG] Sensitive disclosure content never appears in Ticket Drafts, logs or support summaries (D-14, D-16).
- AC-E5 [ENG] Routine HR issues are not classified as Sensitive Disclosures (D-14).
- AC-E6 [ENG] The Evaluation Set includes policy-question, routine-HR, Sensitive-Disclosure and Safety-Emergency cases and near-pairs; results are reported with sample sizes; a perfect score is reported as evidence on a finite set, not a guarantee (D-22).

### F. Multi-turn conversation and Session

56. [IK] As an Employee, I want SmartDesk to remember my email within the Session, so that I'm not asked again.
57. [IK] As an Employee, I want follow-up questions to work naturally, so that I don't repeat context.
58. [ENG] As an Employee with a pending draft, I want to ask an unrelated question and get an answer without losing the draft, so that I can finish both.
59. [ENG] As an Employee returning to a draft after an interruption, I want SmartDesk to show the latest draft again rather than act on a vague "yes", so that nothing is created by accident.
60. [ENG] As an Employee, I want only one active draft at a time, and to be asked whether to finish or replace it if a second issue comes up, so that drafts don't get mixed up.
61. [ENG] As an Employee asking two things in one message, I want both handled, clearly separated, so that I don't have to split my message.
62. [ENG] As an Employee whose multi-part message needs clarification, I want one follow-up question at a time with the rest remembered, so that nothing is dropped.
63. [ENG] As an Employee, I want to change my email mid-conversation, with any draft updated and needing fresh confirmation, so that Tickets go to the right address.
64. [ENG] As an Employee changing my email, I want previous Ticket lists cleared, so that results for the old email are never reused.
65. [ENG] As an Employee, I want a New Conversation action that clears everything, so that I can start fresh or hand over the device.
66. [ENG] As an Employee who walks away, I want my Session to expire after a period of inactivity, so that my email isn't left loaded.
67. [ENG] As an Employee, I want an expired Session never to create a pending Ticket, so that nothing happens without me.

**Acceptance criteria — F**

- AC-F1 [IK] The email is asked at most once per Session unless the Employee changes it (D-11).
- AC-F2 [ENG] An unrelated question while a draft is pending is answered and the draft preserved; an ambiguous confirmation afterwards re-displays the latest draft and never creates a Ticket (D-11, ADR-0006).
- AC-F3 [ENG] At most one active draft exists per Session (D-11).
- AC-F4 [ENG] Multi-intent messages are handled in order with separated responses; at most one clarifying question per turn, with pending intents retained (D-11).
- AC-F5 [ENG] An email change updates any pending draft (requiring fresh confirmation) and clears Ticket lists and selections from the old email (D-11).
- AC-F6 [ENG] New Conversation and idle expiry invalidate the Session and delete its checkpoints, not just the UI view (D-24).
- AC-F7 [ENG] Idle expiry is configurable (default 30 minutes, A-08); an expired Session never creates a Ticket; a browser refresh never resubmits a pending action (D-23, D-24).
- AC-F8 [ENG] Session memory holds only: email, pending draft, relevant Ticket results and selections, declined offers, conversation context. No cross-session memory (D-11).

### G. Failure handling and reliability

68. [IK] As an Employee, if Jira is unreachable, I want a polite explanation and a suggestion to try again later, so that I know what happened.
69. [IK] As an Employee, if the AI service fails, I want SmartDesk to retry and, if it still can't respond, tell me clearly, so that I'm not left waiting.
70. [ENG] As an Employee whose Ticket creation timed out, I want to be told the outcome is unconfirmed, given a reference, and not have a duplicate created, so that the Support Team can trace it.
71. [ENG] As an Employee, if the Knowledge Base search is temporarily unavailable, I want to be told that, not told "I don't know", so that I understand it's a system problem.
72. [ENG] As an Employee, if status loads but updates don't, I want the verified status and a note that updates are unavailable, so that I get what's reliable.
73. [ENG] As the Owner, I want the application to fail clearly at startup if configuration or the search index is missing or incompatible, so that problems are caught before Employees see them.
74. [ENG] As the Owner, I want every creation attempt recorded before it's sent, so that a crash can never cause a duplicate or a lost Ticket.
75. [ENG] As the Owner, after a restart I want any in-flight creation attempts treated as uncertain and reconciled by reference, so that recovery is safe.

**Acceptance criteria — G**

- AC-G1 [IK] Jira unreachable during any operation → polite explanation, suggestion to retry later; the draft is preserved for creation failures (D-12).
- AC-G2 [IK] LLM failures → bounded retries with exponential backoff, optional configured same-provider fallback model, then a clear message; Session state preserved. Malformed or unvalidated structured output is never displayed (D-12, D-19).
- AC-G3 [ENG] Automatic creation retries happen only when it is certain the request was not processed (D-12).
- AC-G4 [ENG] Every creation attempt is durably recorded in the Creation-Request Ledger, with a unique SmartDesk Reference, **before** dispatch; the reference is sent in a searchable Jira field; the confirmed key is recorded on success (D-24, ADR-0004).
- AC-G5 [ENG] A timeout after dispatch, or a crash after dispatch, puts the attempt in the uncertain state. Uncertain attempts are never automatically resubmitted; SmartDesk reconciles by reference, allowing for search-index delay, and a negative search result does not resolve the attempt as "not created" (ADR-0004).
- AC-G6 [ENG] Concurrent submissions of the same draft version result in at most one dispatched creation request (D-24).
- AC-G7 [ENG] On startup, attempts left recorded or dispatched by a previous process are marked uncertain and become eligible for reconciliation (D-24).
- AC-G8 [ENG] Knowledge Base infrastructure failure is reported as temporary unavailability with retry or Escalation offered, never as an Unanswered Question (D-12).
- AC-G9 [ENG] Status with failed comments shows the verified status and discloses missing updates (D-12).
- AC-G10 [IK] Every external call (LLM, embeddings, Jira) has an explicit timeout; all secrets come from environment variables; missing required settings are reported by name at startup, never by value (D-12).
- AC-G11 [ENG] Resolved Creation-Request Ledger entries are cleaned up after a configurable retention period (default 30 days); unresolved or uncertain entries are never deleted by age alone (D-24).

### H. Knowledge Base content and ingestion

76. [IK] As the Owner, I want a realistic Knowledge Base for NovaTech covering IT Support, HR Policies, Onboarding, and Payroll & Compensation, so that SmartDesk can answer the full range of IK topics.
77. [ENG] As the Owner, I want every number, name, contact and URL to come from a single Company Fact Sheet, so that documents never contradict each other.
78. [ENG] As the Owner, I want a Coverage Matrix mapping every IK-required topic to a document, sample questions and expected answerability, so that no IK topic is accidentally missing.
79. [IK] As the Owner, I want a Gap Register of deliberate omissions with expected handling, so that escalation can be tested.
80. [ENG] As the Owner, I want each document to carry metadata (stable ID, title, domain, Category, version, effective date, owner, review status) and an FAQ section, so that content is traceable and retrievable.
81. [ENG] As the Owner, I want ingestion to validate metadata and structure and refuse or warn on problems, so that bad content never silently enters the index.
82. [ENG] As the Owner, I want only approved documents in the final index, so that drafts never reach Employees.
83. [ENG] As the Owner, I want stable, reproducible chunk IDs, so that Citations and evaluation labels survive rebuilds.
84. [IK] As the Owner, I want a documented chunking strategy with evidence for why it was chosen, so that the choice is justified.
85. [ENG] As the Owner, I want the index rebuildable from source documents and versioned by KB version and embedding model, so that it's never the source of truth.
86. [ENG] As the Owner, I want claims about Indian law, POSH processes and public emergency resources verified with source references, so that nothing real is invented.

**Acceptance criteria — H**

- AC-H1 [IK] The Knowledge Base covers all four IK domains, including the brief's example topics, with simple factual, procedural and policy-interpretation content; official IK requirement: approximately 30–50 meaningful entries or chunks (D-10, C-01).
- AC-H2 [ENG] SmartDesk internal criterion: at least 50 meaningful, non-redundant entries or chunks with adequate coverage of all four domains. Planning targets (not grading requirements): 14–18 documents, 60–100 chunks. No artificially repetitive content (C-01, D-25).
- AC-H3 [IK] 8–12 deliberate gaps, including near-miss cases, are recorded in the Gap Register, each confirmed against the Coverage Matrix as an intentional omission, not a missing IK requirement (D-10, D-25).
- AC-H4 [ENG] Automated checks flag Knowledge Base values, names, contacts and URLs that disagree with the Company Fact Sheet; no contradictions remain between policies, FAQs and company-wide facts (D-25).
- AC-H5 [ENG] Ingestion validates required metadata, unique IDs and non-empty sections; documents not marked approved are excluded from the final index (D-21, D-25).
- AC-H6 [ENG] Identical source documents produce identical chunk IDs; each chunk carries document ID, section path, title, domain, Category, version, effective date and source reference (D-21).
- AC-H7 [IK] The chunking strategy is documented with its justification: why structure-aware chunking fits NovaTech's policy documents, and retrieval results on the Evaluation Set demonstrating that it returns relevant chunks (D-21).
- AC-H7a [ENG] Experimental comparison of structure-aware chunking against a fixed-size baseline on the Evaluation Set, reported to strengthen the justification (D-21).
- AC-H8 [ENG] The index records KB version and embedding model; startup rejects a missing or incompatible index (D-21).
- AC-H9 [ENG] All people, emails and URLs are fictional (reserved `.example` domain). Externally verified facts carry source references (D-10, D-25).
- AC-H10 [ENG] The Knowledge Base includes, and the Coverage Matrix tracks: a confidential-reporting and wellbeing document (D-14); an IT security-incident reporting procedure with urgent reporting instructions (D-13); and self-service procedures for common Personal Requests, e.g. checking leave balance, viewing payslips, password and VPN self-service (D-02).
- AC-H11 [ENG] Verified external facts (public emergency resources, Indian legal requirements, POSH process) are kept separate from the fictional Company Fact Sheet, each with a source reference (D-25, VT-05).

### I. Evaluation

87. [ENG] As the Owner, I want a labelled Evaluation Set and an evaluation pipeline with quantitative metrics, so that I can prove SmartDesk's quality and calibrate thresholds. *(IK bonus item; committed by D-15.)*
88. [ENG] As the Owner, I want retrieval, Answer Coverage, grounding, routing, safety, workflow and operational metrics reported with sample sizes and failures, so that results are honest.
89. [ENG] As the Owner, I want a holdout set never used for tuning, so that calibration isn't overfitted.
90. [ENG] As the Owner, I want thresholds calibrated from evaluation evidence, preferring honest Escalation over unsupported answers, so that "I don't know" is reliable.
91. [ENG] As a Reviewer, I want an evaluation report I can read, so that I can judge the system's quality.

**Acceptance criteria — I**

- AC-I1 [ENG] The Evaluation Set starts with ~40–60 high-quality labelled scenarios covering all four domains, gaps, Partial Answers, ambiguous requests, Personal-vs-policy, routing and sensitive requests, plus a small holdout; expanded toward 100–120 if time permits (D-22).
- AC-I2 [ENG] Retrieval labels name expected documents/sections/evidence passages, not only chunk IDs (D-22).
- AC-I3 [ENG] Reported metrics: retrieval hit rate at k and ranking quality; Answer Coverage accuracy, false confident answers, unnecessary Escalations; Citation validity; faithfulness and answer relevancy (Ragas); intent routing accuracy; Sensitive Disclosure / Safety Emergency handling; Ticket confirmation and state-transition correctness; latency (median, p95, per component), tokens and estimated cost (D-16, D-22).
- AC-I4 [ENG] Provisional targets: 90% routing accuracy, 90% retrieval hit rate; refined after baseline (D-22).
- AC-I5 [ENG] Ragas runs are separate from the default CI run (D-22).

### J. Web UI

92. [ENG] As an Employee, I want a simple web chat, so that I can use SmartDesk without a terminal. *(IK bonus item; committed by D-15.)*
93. [ENG] As an Employee, I want progress indicators while SmartDesk works, so that waits feel intentional.
94. [ENG] As an Employee, I want Citations, the draft card, confirmation results, ticket IDs/links and status details clearly displayed, so that the important information stands out.
95. [ENG] As an Employee, I never want to see internal reasoning, prompts, logs or traces, so that the experience stays clean and safe.

**Acceptance criteria — J**

- AC-J1 [ENG] The UI demonstrates all three IK flows end to end against live Jira (D-23).
- AC-J2 [ENG] The UI only calls application-service operations; it never manipulates the graph or business rules directly, and the application service is fully testable without a browser (D-23).
- AC-J3 [ENG] The draft card shows email, title, description, Category and priority, with Confirm, Edit and Cancel bound to the draft's ID and version (D-23).
- AC-J4 [ENG] No chain-of-thought, raw prompts, sensitive logs or implementation traces are shown to Employees (D-23).

### K. Operations, configuration and observability

96. [IK] As the Owner, I want all secrets in environment variables and a safe example configuration file, so that nothing secret is committed.
97. [ENG] As the Owner, I want model IDs, thresholds, k, chunk sizes, timeouts, retries and retention configurable, so that tuning needs no code changes.
98. [ENG] As the Owner, I want structured, privacy-conscious logs per turn, so that I can debug without exposing Employee data.
99. [ENG] As the Owner, I want token usage and estimated cost tracked per request and per evaluation run, so that I can manage cost.
100. [ENG] As the Owner, I want optional tracing that is off by default and redacted when enabled, so that the core never depends on a third-party service.

**Acceptance criteria — K**

- AC-K1 [IK] No secrets in source or committed files; an example configuration lists every variable with safe placeholders (D-12, D-18).
- AC-K2 [ENG] Logs include session/request IDs, detected intent, Answer Coverage, retrieved passage IDs, per-component latency, token usage, error types, retry counts and Ticket-action outcomes (with SmartDesk Reference); logs never include secrets, raw Employee emails, full conversation content, Sensitive Disclosures or Ticket descriptions by default (D-16).
- AC-K3 [ENG] Tracing is disabled unless explicitly configured, and redacts sensitive data when enabled (D-16).
- AC-K4 [ENG] Soft latency targets (≈5 s median, ≈10 s p95 for Knowledge Base answers; Jira operations typically < 5 s) are measured and reported, not enforced as CI gates (D-16).

### L. Grader and Reviewer experience

101. [IK] As a Grader, I want a README with setup, environment variables, how to populate the Knowledge Base, how to run, and the approach, so that I can run and assess SmartDesk.
102. [IK] As a Grader, I want an architecture diagram of components and data flow, so that I can understand the design quickly.
103. [IK] As a Grader, I want a demo (video or screenshots) of all three flows, so that I can verify live behaviour.
104. [IK] As a Grader, I want the Knowledge Base files in the repository, so that I can assess content quality.
105. [ENG] As a Grader without a Jira site, I want a step-by-step Jira setup guide and a clearly labelled mock mode, so that I can still run SmartDesk (A-06).
106. [ENG] As a Reviewer, I want the decision log, ADRs and evaluation report available, so that I can follow the engineering reasoning.
107. [ENG] As a Grader, I want the README to state how AI tools were used, so that the project is transparent (A-07).

**Acceptance criteria — L**

- AC-L1 [IK] All D-27 deliverables exist and meet their IK descriptions; format details per OQ-28 (deferred).
- AC-L2 [IK] Setup works from a clean clone with the documented commands on Python 3.12 using uv (D-17).
- AC-L4 [IK] Code quality: lint, type-check and automated test gates pass in CI, and modules respect the boundaries in *Implementation Decisions* (UI → Application Service → Orchestrator → business-rule modules and adapters) (Rubric E, D-17).
- AC-L3 [ENG] The README states known limitations: unverified email identity, in-memory Sessions lost on restart, single-process deployment, same-provider fallback, Free-plan Jira permissions, mock mode not representing live integration.

### M. Stretch features (only after all [IK] and [ENG] criteria pass)

108. [STRETCH] As the Owner, I want hybrid (dense + sparse) retrieval with reranking, adopted only if evaluation shows improvement over the dense-only baseline, so that the bonus claim is evidence-based.
109. [STRETCH] As the Owner, I want specialised IT and HR agents, if the core is stable and complexity manageable, so that I can demonstrate multi-agent orchestration without hurting reliability.
110. [STRETCH] As the Owner, I want an exact-match answer cache only if it offers clear benefit with minimal effort, so that repeated questions are cheaper.

**Acceptance criteria — M**

- AC-M1 [STRETCH] Hybrid search is kept only if the evaluation report shows a measurable improvement over dense-only on the same Evaluation Set; Qdrant local-mode support is verified first (VT-03) (D-15, D-21).
- AC-M2 [STRETCH] Specialised agents must not reduce routing accuracy or any [IK]/[ENG] acceptance criterion; they plug into the existing IT/HR domain boundaries (D-15, ADR-0006).
- AC-M3 [STRETCH] Any cache is exact-match, keyed by normalised question and KB version, and never applies to Personal Requests, Ticket flows or sensitive content (D-15).

---

## Implementation Decisions

All decisions trace to the decision log and ADRs; this section summarises them as modules, interfaces and behaviours. No file paths or code are specified.

### Architecture overview

- **Single local process** (A-02): Streamlit UI → Application Service → Conversation Orchestrator (LangGraph) → plain business-rule modules and adapters (ticketing, LLM provider, retriever, Creation-Request Ledger, Session store).
- **Python 3.12**, uv with committed lock file, Ruff, Pyright (standard), pytest, Pydantic v2, GitHub Actions CI (D-17).
- **OpenAI** for chat and embeddings via a lightweight provider interface; model IDs configurable and pending VT-02 (D-19).

### Modules

1. **Application Service** (primary test seam): the only entry point for any UI. Operations: send message; confirm draft (draft ID + version); edit draft; cancel draft; new conversation; show more results. Returns structured, presentation-ready responses (message parts, Citations, draft card, ticket result, status details). Owns Session lifecycle (creation, idle expiry, invalidation) (D-23, D-24).
2. **Conversation Orchestrator**: a small LangGraph state graph covering routing, multi-turn handling, drafting, approval and status retrieval. Few meaningful nodes; no node or agent per intent label. Uses LangGraph's in-memory checkpointer keyed by Session; New Conversation and expiry delete checkpoints (ADR-0006, D-24).
3. **Intent Classifier**: one structured model call per turn returning one or more intents from a fixed label set: Knowledge Base question, Ticket Status Check, Ticket request, draft response (confirm / edit / cancel), email provided or changed, greeting or small talk, Personal Request, Out-of-Scope Request, Sensitive Disclosure, Safety Emergency, unclear. Draft-aware: when a draft is pending, a message is first interpreted against the draft. Deterministic code routes on the result with priority: Safety Emergency → Sensitive Disclosure → draft handling → other intents in message order. Uncertain safety/sensitive classification takes the safe route; other uncertainty yields one clarifying question (ADR-0006, D-11, D-14).
4. **Answer Engine** (ADR-0003):
   - Retrieval-quality gate: missing or clearly irrelevant evidence → unanswered without generating an answer. Thresholds configurable, calibrated on the Evaluation Set (VT-06).
   - Structured answer generation: the model returns question components, each with a status (answered / partially answered / unanswered), its text, and cited passage IDs.
   - Citation validator: structure validation; every cited ID must be among the passages retrieved this turn; claims without valid Citations are unsupported.
   - Coverage calculator: overall Answer Coverage computed in code from components, then routed per D-04 / D-08.
   - Optional claim-to-evidence verifier: designed as a pluggable step, **not built initially**; added only if evaluation shows unsupported claims get through.
5. **Retriever and Index** (ADR-0007): dense top-k retrieval (k configurable) over a Qdrant persistent local-mode collection (provisional pending VT-03; ChromaDB fallback) behind a vector-store adapter. No hard domain filters; domain metadata available for future IT/HR specialisation.
6. **Ingestion Pipeline**: reads approved Markdown Knowledge Base documents; validates metadata (stable document ID, title, domain, Category, version, effective date, owner, review status) and structure; structure-aware chunking (heading/section boundaries; FAQ Q&A kept together; long sections split at paragraphs; size cap and overlap configurable) plus a fixed-size baseline strategy for comparison; reproducible chunk IDs from stable section identifiers and/or content hashes; writes the index with KB version and embedding model recorded; Company Fact Sheet consistency checks (D-21, D-25).
7. **Ticketing interface** (ADR-0001, ADR-0002): operations: create Ticket (from an approved draft plus SmartDesk Reference), find Tickets by exact email (paginated), find Ticket by SmartDesk Reference, get Ticket details (status, last update, link), get Employee-Visible Updates. Two adapters:
   - **Jira adapter**: direct Jira Cloud REST API, one project (e.g. `SMARTDESK`) with fields for Employee email, Category (IT/HR), priority and SmartDesk Reference; exact-email strategy and comment-visibility mechanism fixed by VT-01 (OQ-14, OQ-15); default Jira statuses.
   - **Mock adapter**: in-memory implementation of the same contract for automated tests and the labelled mock mode; never used for the graded demonstration.
8. **Confirmation Gate and Draft Manager** (ADR-0002, D-23): holds at most one active Ticket Draft per Session with stable draft ID and version; any edit or email change increments the version and invalidates prior approvals; accepts confirmation only for the current pending version; the only code path that can invoke ticket creation.
9. **Creation-Request Ledger** (ADR-0004, D-24): lightweight SQLite store (git-ignored location) of Creation-Request Records containing only SmartDesk Reference, draft ID and version, content hash, state, Jira key if known, timestamps. Lifecycle:
   - `recorded` (persisted before dispatch) → `dispatched` → `created` (key confirmed) | `failed_not_sent` (certain not processed; a new attempt may be made) | `uncertain` (timeout or crash after dispatch).
   - `uncertain` → `created` (found by reference) or remains `uncertain` until reconciled or `closed_by_admin`.
   - At most one non-terminal attempt per draft version (guards concurrent and repeated submissions). A content hash is never the idempotency key.
   - Startup recovery: `recorded`/`dispatched` from a previous process → `uncertain`.
   - Retention: resolved records cleaned after configurable 30 days; `uncertain` never deleted by age.
10. **Ticket Rules**: Category mapping (D-13) and priority rubric: Critical (security incident, or cannot work at all with an immediate business deadline), High (cannot do core work, no workaround), Medium (default; impaired with workaround or urgency unclear), Low (information request or minor inconvenience). Priority is a recommendation; Employee edits win.
11. **Safety and Confidentiality Handler** (ADR-0005): fixed, pre-approved Safety Emergency response built from **verified external facts** kept separately from the fictional Company Fact Sheet, each with a source reference (VT-05, AC-H11); Sensitive Disclosure response drawing Confidential Reporting Channels from approved Knowledge Base content; redaction rule keeping sensitive content out of drafts, logs and summaries.
12. **LLM Provider interface** (D-19): chat (structured output) and embedding operations; configurable model IDs; bounded retries with exponential backoff; optional same-provider fallback model; explicit timeouts; token and cost accounting.
13. **Configuration**: typed settings from environment variables; startup validation reports missing setting names (never values); example configuration file with placeholders (D-12).
14. **Observability**: structured per-turn logs as in AC-K2; optional redacted tracing off by default (D-16).
15. **Evaluation Harness**: drives the Application Service with real models over the Evaluation Set, **always with the mock ticketing adapter**, so evaluation never creates real Jira Tickets (live Jira is used only by the on-demand contract tests and the manual end-to-end demonstration); deterministic scoring against labels plus Ragas faithfulness and answer relevancy; produces a report with metrics, sample sizes, failures, latency and cost; runs on demand, outside default CI (D-22).
16. **Streamlit UI**: chat view, progress indicators, Citations, draft card with version-bound Confirm/Edit/Cancel, ticket result, status list/details, New Conversation; holds only UI state (D-23).

### Key interaction rules

- **Ticket creation sequence:** Escalation offer → (email if missing) → draft from conversation (clarify only if important info missing) → draft card → confirm current version → ledger record → Jira create with SmartDesk Reference → ledger update → key and link shown. Any failure follows AC-G1 – AC-G7.
- **Status sequence:** email (if missing) → exact-email search (paginated) → direct details if unambiguous, else list → details with actual status, explanation, link, Employee-Visible Updates.
- **Turn priority:** Safety Emergency → Sensitive Disclosure → pending-draft interpretation → remaining intents in message order, one clarifying question at most.

---

## Testing Decisions

### What makes a good test here

- Tests assert **externally observable behaviour** at the highest practical seam: what the Employee sees, what reaches the ticketing interface, what lands in the Creation-Request Ledger. They don't assert internal graph node order, prompt wording or private helper calls.
- Model-dependent behaviour is made deterministic in automated tests by a **scripted fake model** behind the LLM Provider interface; real models are exercised only by the Evaluation Harness and on-demand runs.
- Meaningful behaviour coverage over test counts or code-coverage percentages (D-16).

### Seams (approved)

1. **Application Service (primary).** Scripted multi-turn conversations with the fake model and the mock ticketing adapter cover all three IK flows and AC groups A–G and J. The Evaluation Harness also drives this seam with real models, always with the mock ticketing adapter.
2. **Ticketing interface.** A shared contract test suite runs against the mock adapter (in CI) and the Jira adapter (on demand, isolated, never in CI); the on-demand run implements VT-01 V1–V9.
3. **LLM Provider interface.** The fake model implements it for deterministic tests; contract tests check retry, fallback and timeout behaviour with simulated failures.
4. **Ingestion and retrieval.** In CI, with a **fake embedding provider** (no real credentials): ingestion validation, reproducible chunk IDs, index compatibility checks. On demand, with real embeddings: retrieval metrics on the Evaluation Set (P0) and the chunking-strategy comparison (P1).

Plain unit tests cover business-rule modules beneath seam 1: Coverage calculator, Citation validator, Ticket Rules, Confirmation Gate and draft versioning, Creation-Request Ledger state transitions.

### Focused reliability tests (required, within existing seams)

- Crash recovery: process stops after `recorded` and after `dispatched`; restart marks `uncertain`; reconciliation finds or doesn't find the Ticket; no automatic resubmission.
- Ledger persistence: records survive restart; retention cleans only resolved records.
- Uncertain Jira outcomes: timeout after dispatch; reference found immediately; reference found only after delay; reference never found (remains uncertain, reference shown to Employee).
- Duplicate prevention: repeated typed confirmations, double-clicks, concurrent submissions of the same draft version, confirmation of a stale version, confirmation after email change.

### Required scenario tests (from the decision log)

Interruptions, ambiguous confirmations, email changes, multi-intent requests, Session reset and expiry, stale-draft confirmation, double-clicks, typed confirmation, cancellation, repeated confirmation, concurrent submission, process interruption, uncertain Jira outcomes, restart recovery, ledger cleanup, Jira unreachable, LLM failure and fallback, malformed structured output, Knowledge Base unavailable, status-without-comments, no-Tickets, many Tickets with pagination, Sensitive Disclosure vs policy question, Safety Emergency, Personal Request with and without self-service guidance.

### Gates

- **CI (every push and pull request):** lint, type check, unit tests, mock-integration tests. **Zero unauthorised Ticket creations** is a mandatory gate. No live Jira, no real credentials, no Ragas.
- **On demand:** live Jira contract tests (VT-01), Evaluation Harness with Ragas.
- **Definition of done (capstone):** all CI gates green; a successful live Jira end-to-end test; a manual demonstration of the three IK flows; evaluation report produced (D-16).

### Prior art

Greenfield repository: no existing tests. Patterns to establish: scripted-conversation tests at the Application Service, a shared contract suite for both ticketing adapters, and Evaluation Set data files labelled at document/section level.

---

## Out of Scope

- Executing actions on company systems (password resets, leave submission, system changes) and reading individual employee records (D-01).
- Employee authentication or identity verification beyond email format (A-01); lookup by email is a capstone simplification.
- Creating Jira Tickets for Sensitive Disclosures; a dedicated secure HR intake is a documented future option only (D-14).
- Cross-session memory and semantic caching (D-15).
- MCP-based ticketing integration (future extension only) (D-06).
- Jira Service Management (documented alternative only) (ADR-0001).
- Multiple Jira projects or per-team permissions (Free plan limitation) (D-26).
- Persistent Sessions across restarts, multi-process or distributed deployment, and exactly-once guarantees (D-24).
- Multi-provider LLM framework and protection against complete provider outage (D-19).
- Cloud deployment, public repository publication (separate later decision, D-18), GitHub Issues fallback unless VT-01 fails (D-05).
- Stretch items until all [IK] and [ENG] criteria pass (D-15).

---

## Further Notes

### IK traceability

| IK reference | Requirement | Stories | Acceptance criteria |
|---|---|---|---|
| §1.2, §2.1 | Knowledge-base query (RAG) | 1–12 | AC-A1 – AC-A8 |
| §2.1.1, §3, Rubric A (KB quality 5) | Realistic KB, four domains, ~30–50 entries, deliberate gaps | 76–86 | AC-H1 – AC-H10 |
| Rubric A (chunking 5) | Chunking strategy and justification | 84 | AC-H6, AC-H7 (P0), AC-H7a (P1) |
| §2.1.2, Rubric A (retrieval 5) | Relevant chunks returned | 1–4, 87–91 | AC-I3, AC-H7 |
| §2.1.2, §4.1, Rubric A (grounding 5) | No hallucination | 5–8, 11 | AC-A1 – AC-A4, AC-A7 |
| §2.1.3, Rubric A (escalation 5) | Know when it doesn't know; move to ticket creation | 6, 13–18 | AC-A2, AC-B1, AC-B3, AC-B4 |
| §2.2.1, Rubric B (fields 5) | Email, summary, description, category, priority | 22–28 | AC-C2, AC-C7, AC-C8 |
| §2.2.2, Rubric B (HITL 5) | Explicit confirmation before creation | 14, 27–31 | AC-C1, AC-C3 – AC-C5, AC-C10 |
| §2.2, Rubric B (API 5) | Real external API integration | 32, 34 | AC-C6, AC-J1, VT-01 |
| §2.2.3, Rubric B (feedback 5) | Ticket ID or link after creation | 32 | AC-C6 |
| §2.3, Rubric C (API 5) | Status via API | 37, 38, 46, 47 | AC-D1, AC-D5 |
| §2.3, Rubric C (multiple 5) | List and select multiple Tickets | 39–43, 49 | AC-D2, AC-D3 |
| §2.3, Rubric C (none 5) | No-Tickets handling | 44, 45 | AC-D4 |
| Rubric D (intent 5) | Correct intent routing | 13, 20, 21, 37 | AC-B2, AC-B6, AC-I3 |
| §4.2, Rubric D (multi-turn 5) | Session context, follow-ups | 56–67 | AC-F1 – AC-F8 |
| §4.1, Rubric D (OOS 5) | Out-of-scope and ambiguous queries | 9, 10, 20, 21 | AC-A6, AC-B2 |
| §4.4, Rubric E (code 5) | Clean, modular, readable code | — | AC-L4, AC-J2 |
| §4.4, Rubric E (README 5, diagram 5) | README with setup; architecture diagram | 101–107 | AC-L1 – AC-L3 |
| §4.3, Rubric F (API failure 3) | Graceful API failure | 68, 70–72 | AC-G1, AC-G5, AC-G8, AC-G9 |
| §4.3, Rubric F (retry 3) | LLM retry or fallback | 69 | AC-G2 |
| §4.3, Rubric F (secrets 2) | No hard-coded secrets | 96 | AC-K1, AC-G10 |
| Rubric F (edge cases 2) | Edge-case handling | 58–67, 70–75 | AC-F2 – AC-F7, AC-G3 – AC-G7 |
| §6.1 Bonus | Evaluation pipeline, UI (committed); hybrid, multi-agent, caching (stretch) | 87–95, 108–110 | AC-I1 – AC-I5, AC-J1 – AC-J4, AC-M1 – AC-M3 |
| §7 | Submission deliverables | 101–104 | AC-L1 (D-27) |

### Assumptions and validation tasks

See `docs/decision-log.md` → *Pre-specification review*: assumptions A-01 – A-08 and validation tasks VT-01 – VT-07. Provisional decisions: Jira (ADR-0001, until VT-01 passes; GitHub Issues fallback), Qdrant local mode (ADR-0007, until VT-03), model IDs (VT-02).

### Build order (no dates)

**Parallel track: Knowledge Base content** (Claude drafts, Owner reviews per batch; D-25), starting immediately:
Company Fact Sheet + verified external facts → Coverage Matrix → document plan → Gap Register → domain batches (IT, HR, Onboarding, Payroll) → approval → Evaluation Set cases.

**Code track (P0 critical path):**

1. Project skeleton and CI gates; **ticketing interface, Jira adapter and live V1–V9 contract tests** (VT-01); mock adapter passing the same contract; model access check (VT-02). If VT-01 fails, switch to the GitHub Issues fallback here (ADR-0001).
2. Confirmation Gate and draft versioning, Creation-Request Ledger (write ordering, uncertain handling, restart recovery), Application Service skeleton with scripted-conversation tests.
3. Ingestion and dense retrieval baseline (fake embeddings in CI); Answer Engine (gate, structured answers, Citation validation, coverage).
4. Intent Classifier and Orchestrator; Ticket Status Check; Sensitive Disclosure and Safety handling; failure handling.
5. Streamlit UI; initial Evaluation Set with deterministic metrics and threshold calibration; **live end-to-end test**; README, architecture diagram, demo.

**After P0 works end to end:** P1 items (see *Priorities*), then stretch items (D-15).

### Priorities

All [IK] criteria are **P0**. [ENG] criteria:

| Group | P0 (critical path) | P1 (off the critical path) |
|---|---|---|
| A. Answering | AC-A3, AC-A4, AC-A5, AC-A6, AC-A7 | — |
| B. Escalation | AC-B4, AC-B5 | AC-B3 (no re-offer after decline), AC-B6 (paired-case reporting) |
| C. Ticket creation | AC-C3, AC-C4, AC-C5, AC-C7, AC-C9, AC-C10 | AC-C8 (full priority rubric; a priority is still always set, default Medium) |
| D. Status | AC-D3, AC-D6, AC-D7 | — |
| E. Sensitive & safety | AC-E1 – AC-E5 | AC-E6 (category-level evaluation reporting) |
| F. Session | AC-F2, AC-F3, AC-F5, AC-F6 (New Conversation), AC-F8 | AC-F4 (multi-intent), AC-F7 (idle expiry; refresh never resubmits stays P0) |
| G. Failures | AC-G3 – AC-G8, AC-G9 (basic: verified status shown, missing updates disclosed) | AC-G11 (ledger retention cleanup) |
| H. KB content | AC-H2, AC-H5, AC-H6, AC-H8, AC-H9, AC-H10, AC-H11 | AC-H4 (automated Fact Sheet checks; manual review covers P0), AC-H7a (chunking-strategy comparison) |
| I. Evaluation | AC-I1 (initial set + holdout), AC-I2, AC-I3 deterministic metrics | AC-I3 Ragas metrics, AC-I4, AC-I5, expansion toward 100–120 cases |
| J. UI | AC-J1 – AC-J4 (minimal UI covering the three flows) | Advanced "show more" pagination and UI polish (API-level pagination in AC-D2 stays P0) |
| K. Operations | AC-K2 privacy rules (what is never logged) | AC-K2 full field set, AC-K3, AC-K4 |
| L. Grader | AC-L3 | — |

AC-H7 (chunking justification) is [IK] and therefore P0. The experimental comparison against a fixed-size baseline (AC-H7a) is P1 (owner decision, 2026-10-31).

### Deferred

Submission deliverable formats (OQ-28): README structure, diagram format, demo video length (brief 3–5 min vs notes 5–10 min).
