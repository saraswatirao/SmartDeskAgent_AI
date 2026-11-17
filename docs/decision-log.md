# SmartDesk AI — Decision Log

Maintained during the requirements interview (`/grill-with-docs`).
A recommendation is **not** a decision until the project owner explicitly agrees.

## Confirmed decisions

### D-01 — Product scope (approved 2026-10-31)

**Mandatory (IK brief):**
- Answer employee questions from the Knowledge Base (RAG), grounded, without hallucination.
- When an in-scope question can't be answered, offer to create a Ticket; create it only after explicit Employee confirmation; return the ticket ID or link.
- Retrieve the status of an Employee's existing Tickets, plus support-team updates, looked up by Employee email.
- Handle greetings, small talk and out-of-scope questions gracefully.

**Chosen scope (our decision, within the brief):**
- Topics in scope: IT, HR, Onboarding, Payroll & Compensation, but only *general* policy and how-to information (e.g. password reset instructions, leave policy, laptop allocation procedure).
- Out-of-scope requests receive an explanation and a redirection, not a ticket offer.

**Explicit scope limitations (our decision):**
- SmartDesk does not take actions on company systems (no password resets, leave submissions or system changes).
- SmartDesk does not access individual employee records (e.g. personal leave balance, salary details).
- **Exception:** looking up an Employee's own Tickets by email is mandatory and stays supported.

**Rationale:** matches the IK brief exactly; the Employee's email is unverified, so exposing personal data or taking actions would be unsafe; keeps the four-week scope realistic.

**Alternatives rejected:** (b) read-only personal data from a mock employee DB: privacy hole behind an unverified email, no marks. (c) Taking actions: unsafe without authentication, out of scope.

### D-02 — Handling Personal Requests (approved 2026-10-31)

**Status vs IK:** our interpretation and enhancement of the IK requirements. IK does not define this as a separate category; it refines how D-01's limitations meet the mandatory escalation flow.

**Behaviour** for IT/HR/Payroll requests that need personal data or an action SmartDesk can't perform:
1. First check the Knowledge Base for relevant self-service guidance, and give it if found.
2. If the request remains unresolved, the self-service procedure fails, or no suitable guidance exists, offer to create an IT or HR Ticket (normal Escalation rules, including explicit confirmation).
3. Never access individual employee records or execute actions outside SmartDesk's approved capabilities.
4. Genuinely unrelated requests are Out-of-Scope: polite explanation, no Ticket offer.

**Implementation constraint:** "Personal Request" is a *behavioural* distinction. It must not automatically introduce a separate agent or complex routing component; the implementation approach is decided later.

**Clarification (2026-10-31):** D-02 governs only how Personal Requests are handled. It does **not** prohibit separate IT and HR agents; that question is decided by D-15.

**Alternatives rejected:** (a) always offer a ticket immediately: floods the Support Team with self-serviceable requests. (b) Redirect only: strands Employees when no self-service route exists.

**Test implication:** need paired test cases that differ by one word (policy vs personal), e.g. "How many sick days do I get?" vs "How many sick days do I have left?".

### D-03 — Delivery priorities and project goals (approved 2026-10-31)

_Schedule specifics are intentionally kept out of the repository._

- **Primary goal:** a working end-to-end system covering all three mandatory capabilities, delivered first.
- **Final buffer:** reserved for fixes, testing and submission. It is not used to expand scope.
- **Dual purpose:** the project must succeed as the IK capstone *and* serve as a production-oriented portfolio piece (AI Engineer / FDE / backend roles). Engineering practices (tests, typed interfaces, error handling, observability, clear docs) are in scope where they don't endanger the core.
- **Consequence:** the schedule is short, so the core flows and the ticketing integration are de-risked first; bonus features are strictly optional and come only after the core works.

### D-04 — Ticket-creation journey (approved 2026-10-31)

**Mandatory (IK brief §2.2):**
- Offer a ticket when an in-scope question can't be answered (the agent must not create tickets silently).
- Collect: Employee email (mandatory), issue summary (mandatory), issue description summarising the conversation, with the Employee able to add details (mandatory); category IT/HR (recommended); priority Low/Medium/High/Critical (optional).
- Present a summary and get explicit confirmation before creating.
- After creation, confirm and give the ticket ID or link.

**Our design enhancements:**
1. **Offer:** SmartDesk offers a Ticket without assuming consent. If the Employee declines, it does not offer again for the same unchanged issue. It may offer again when the Employee reports a new development, says the issue is still unresolved, or explicitly asks for a Ticket.
2. **Information gathering:** SmartDesk extracts the summary, description and category from the conversation itself. It asks for the email only if the session doesn't have it. It asks a clarifying question only when important information is missing or unclear, never an automatic "anything else?".
3. **Draft review:** SmartDesk shows the complete Ticket Draft (email, title, description, category, and priority if applicable). The Employee can confirm, edit or cancel.
4. **Confirmation:** only an explicit, unambiguous confirmation of the *latest* draft creates the Ticket. A confirmation combined with an edit ("yes, but make it urgent") updates the draft, shows it again, and asks for confirmation again.
5. **Result:** on success, give the ticket ID and link. If creation fails or the outcome is uncertain, say so clearly and never claim success.

**Deferred:** priority-inference rules (OQ-13); API failure, retry and uncertain-outcome handling (OQ-08).

**Alternatives rejected (D-04):** asking for each field in turn like a form (feels like a form, defeats the assistant's purpose); always asking "anything else?" before drafting (adds a turn even when nothing is missing).

**Implementation note (2026-11-02, ticket 17):** how Escalation Offers work in code.
- **When:** a Knowledge Base answer that is unanswered or partially answered (code-computed Answer Coverage); a Personal Request without self-service guidance, or with only partial guidance (D-02); an explicit request for a Ticket, or a statement that the guidance didn't work. Never for an Out-of-Scope Request or a Clarifying Question.
- **Wording:** the offer sentence is fixed text added by code, not model-written.
- **Unresolved Request kept:** each offer records the Employee's original request in their own words, its Answer Coverage and, for a Partial Answer, the unanswered parts (verified by code). Later troubleshooting messages ("I tried the portal and it didn't work") are added; plain confirmations ("yes", "please raise it") are not, so they never reach a Ticket description.
- **Which request:** the classifier labels each ticket request as about the previous topic, a new problem, or unclear. Only "previous topic" links it to the request from the immediately preceding turn; "new problem" starts a new request; "unclear" gets one fixed question asking which it is, instead of linking the wrong request. An older request is never carried forward.
- **Acceptance is not confirmation:** accepting an offer only starts a Ticket Draft (ticket 06). A Ticket is created only when the Employee explicitly confirms the current draft version through the confirmation gate (ticket 07, D-23).
- **Privacy:** the request lives only in Session state; logs record only the offer's reason (D-11, D-16).

### D-05 — Ticketing platform (approved 2026-10-31; **validated 2026-11-02**, ADR-0001 Accepted) → [ADR-0001](adr/0001-ticketing-platform-jira-cloud.md)

**Status vs IK:** IK requires real integration with a ticketing platform of the student's choice (mocks earn partial marks only); the choice and the conditions below are ours.

**Was provisional until** the ADR-0001 validation checklist (V1–V9) passed against a real Jira site. **Update 2026-11-02 (ticket 04):** V1–V9 passed; results and the email and comment mechanisms are recorded in ADR-0001.

- **Primary:** Jira Software Cloud, Free plan.
- **Fallback:** GitHub Issues (private repository), if Jira fails validation.
- **Required capabilities:** real creation with the required fields returning ID and link; exact-email retrieval, including the multiple-Ticket and no-Ticket cases; status and Support Team comments through the API.
- **Replaceable ticketing interface** with a real Jira adapter and a mock adapter for automated testing. The mock must not substitute for the real integration in the final graded demonstration.
- Ticket creation stays behind the explicit confirmation step (D-04).
- **Jira Service Management** is documented as an alternative, not an assumed production upgrade path.
- **Fictional employee data only.** The privacy limitation of unverified email-based lookup is documented in ADR-0001.

### D-06 — Ticketing integration and confirmation gate (approved 2026-10-31) → [ADR-0002](adr/0002-direct-rest-and-confirmation-gate.md)

**Mandatory (IK):** real integration with the ticketing platform via API or MCP (mocks earn partial marks only); explicit Employee confirmation before any Ticket is created.

**Our implementation choices:**
- Use Jira's **direct REST API** for the initial implementation, behind the replaceable ticketing interface (D-05).
- The ticketing interface and adapters are **modular, testable and independent of the orchestration framework**.
- A **mock adapter** is used for automated tests; the graded flows use the real Jira API.
- **The agent has no unrestricted access to Ticket creation.** Creation is controlled by application logic and allowed only after explicit Employee confirmation of the latest Ticket Draft.
- **MCP** is a possible future extension only: not in the initial implementation and not a required dependency.

### D-07 — Ticket Status Check journey (approved 2026-10-31)

**Mandatory (IK brief §2.3):**
- Ask for the Employee's email if it isn't already known in the session.
- Query the external platform through its API for Tickets associated with that email.
- Present status (e.g. Open, In Progress, Resolved, Closed) and any comments or updates from the Support Team.
- If there are multiple Tickets, list them briefly and let the Employee choose. If there are none, say so clearly.

**Our design choices:**
1. **Ownership:** all Tickets whose Employee-email field *exactly* matches, including Tickets created outside SmartDesk.
2. **Email:** reuse the session's email, otherwise ask. The identity is unverified (see ADR-0001), so capstone data is fictional.
3. **Selection:** if the Employee refers to a specific Ticket and the match is unambiguous, show its details. Otherwise list matching Tickets (ID, title, status, last update) and let the Employee choose. **Never silently pick an uncertain match.**
4. **Open and closed Tickets:** resolved and closed Tickets are *not* excluded by default and are included when relevant. Large result sets show a limited initial list with an offer to show more.
5. **No Tickets:** say clearly that none were found. Offer Ticket creation only if the Employee describes an unresolved issue or asks for one.
6. **Comments:** show **only Employee-Visible Updates**. Comments whose visibility is uncertain are **not shown** (default deny). The Jira API account can read every comment; that access is **not** the Employee's authorisation. Limitation documented.
7. **Status:** show Jira's actual status, with a short Employee-friendly explanation where needed.

**Decided 2026-11-02 (OQ-15, ticket 04, Owner approved):** a Support Team comment is an Employee-Visible Update only if it starts with `[Employee update]`; every other comment, and any restricted comment, is hidden. This is a demo visibility convention, not a security guarantee (ADR-0001, V8). **Original open question (OQ-15):** the exact comment-visibility mechanism in Jira Software, to be validated (ADR-0001, V8). Candidate convention for the fictional demo data: a Support Team comment is Employee-visible only if its text starts with an agreed marker, e.g. `[Employee update]`; everything else is hidden. Alternatives to evaluate: Jira's comment visibility restriction (restricted to a role or group = internal), or a comment property set through the API.

### D-08 — Answer behaviour and grounding (approved 2026-10-31)

**Mandatory (IK brief §2.1.2, §4.1, rubric A):**
- Retrieval must return relevant chunks, and the LLM must use them to generate a grounded answer.
- The agent must not hallucinate. If the Knowledge Base doesn't contain the answer, it must say so.
- When it can't answer, it must move to the ticket-creation flow.
- Rubric top grade: "All answers cite context, zero hallucination".

**Our design enhancements:**
1. **Source attribution:** every Knowledge Base answer cites the actual retrieved document or passage it is based on. Citations must support the claims made and are never fabricated (only retrieved passages may be cited).
2. **Partial answers:** answer the parts the Knowledge Base supports, explicitly acknowledge the unanswered parts, and offer a Ticket for the unresolved portion where appropriate. Never create a Ticket automatically (D-04).
3. **Ambiguous questions:** give a concise overview when a few clearly relevant options are covered by the Knowledge Base; ask a clarifying question when the subject or the Employee's intent is genuinely unclear. Never guess.
4. **Strict grounding:** all company-specific facts, policies, procedures and troubleshooting steps come from retrieved Knowledge Base content. The LLM may phrase and explain, but adds no unsupported facts.

**Cross-cutting rules:**
- Retrieved passages must *genuinely support* each answer; attaching a citation is not enough.
- Answers clearly distinguish **known**, **unknown** and **partially known** information.
- Unanswerable In-Scope Questions follow the approved Escalation behaviour (D-01, D-02, D-04).
- **All of the above must appear in acceptance criteria and evaluation tests** (supported-claim checks, citation validity, partial-answer cases, ambiguous-question cases, gap-topic cases).

**Implementation note (2026-11-01, tickets 15–16):** how D-08 is enforced in code.
- No model-written text reaches the Employee without a Citation. Uncovered parts are named only by quoting the Employee's own words (whole-word match) or with fixed wording. Clarifying Questions are built from passage metadata. Passage-label artifacts such as "(P1)" are removed unless the same text appears in the Knowledge Base (for example a genuine priority "(P1)").
- **Ambiguity rule:** a Clarifying Question needs options from at least two different documents. Options within one document are an overview case: one bounded overview retry is made. *Amended 2026-11-04 (ADR-0003):* if the retry finds no answer, the question is unanswered, with an Escalation offer. A specific question the Knowledge Base doesn't cover isn't ambiguous.
- **A Clarifying Question has no Answer Coverage** and never leads to an Escalation Offer; the Escalation Offer (ticket 17) is driven by code-computed coverage being unanswered or partially answered.
- **Broad-question overviews (2026-11-01, ticket 17):** each option in an overview is marked answered, with no extra part for the broad question as a whole, so a cited overview doesn't trigger a false Escalation Offer. Measured by the Evaluation Set (tickets 21–22).
- **Personal Requests (2026-11-01, ticket 17):** answered with self-service instructions that forbid stating or guessing the Employee's own data or presenting policy figures as their balance; the overview retry keeps the same safeguards.
- **Ticket Draft text (2026-11-02, ticket 06, Owner-approved exception):** the draft's title and description are model-written without Citations. They restate what the Employee said, are not company facts, and are reviewed by the Employee before anything is created. The drafting instructions forbid inventing details or adding Knowledge Base facts; code removes other people's email addresses, sentences repeating the Employee's email, filler about what wasn't mentioned, and, in IT drafts, sentences with sensitive personal topics (AC-C9). The model never rewrites a draft after it is shown: only changes the Employee asks for are applied, as a new version, and each is reported back.

### D-09 — Answer confidence and escalation detection (approved 2026-10-31) → [ADR-0003](adr/0003-layered-answer-confidence.md)

**Mandatory IK outcomes (brief §2.1.3, rubric A):** the agent determines when it doesn't know the answer, doesn't hallucinate, and moves to ticket creation when it can't answer. IK leaves the method to the student.

**Our implementation strategy:** layered evidence checks (Option C), with independent verification (Option D) optional.
1. **Retrieval-quality gate** catches clearly irrelevant or missing evidence. A high retrieval score is not treated as proof of support.
2. **Structured responses** separate answered, partially answered and unanswered question components, each with references to supporting retrieved passages.
3. **Deterministic validation in code** of citation IDs and response structure, recognising that a valid citation ID does *not* prove the claim is supported.
4. **Overall coverage is computed in code** from the components, then routed per D-04 and D-08.
5. **A labelled Evaluation Set** covers fully answered questions, Partial Answers, known Knowledge Base gaps, ambiguous questions, Out-of-Scope Requests, and Personal-vs-policy questions.
6. **Thresholds are calibrated from evaluation results**, never arbitrary fixed numbers. Prefer honest Escalation over an unsupported answer.
7. **Independent claim-to-evidence verification (Option D)** stays optional, added only if evaluation shows Option C doesn't reliably prevent unsupported claims.
8. **Simplicity:** the initial design must be implementable and testable within the capstone schedule; no premature architectural complexity.

### D-10 — Knowledge Base content (approved 2026-10-31)

**Mandatory (IK brief §2.1.1, §3.4, rubric A):** a realistic IT and HR knowledge base for a fictional (or anonymised) company; at least 30–50 Q&A pairs or document chunks spanning IT Support, HR Policies, Onboarding, and Payroll & Compensation; simple factual, procedural and policy-interpretation questions; deliberate gaps so escalation is testable; clean, ingestible structure; KB files included in the repository.

**Rule:** strictly meet or exceed IK's requirements. Coverage, document count and meaningful chunk count are **never reduced to save time**. Rubric first, enhancements second, and quality is never traded for implementation simplicity.

**Our decisions:**
- **Company:** NovaTech Solutions, a fictional India-based company. All names, URLs and emails are fictional (reserved `.example` domain).
- **Source:** realistic synthetic documents built from a single **Company Fact Sheet**; public datasets used for topic inspiration only, not copied.
- **Structure:** 14–18 substantive policy and how-to documents, each with an FAQ section and metadata.
- **Coverage:** all four IK domains covered thoroughly; at least 50 meaningful Q&A entries or chunks; target 60–100 meaningful indexed chunks where the content justifies it.
- **Deliberate gaps:** 8–12 scenarios covering unanswered, partially answerable and near-miss questions, recorded in a **Gap Register**.

**Production-grade features (in scope):**
- Document versioning and metadata.
- Source Citations and chunk traceability (every chunk traces back to its document, section and version).
- Consistent company policies (enforced through the Company Fact Sheet).
- Source documents kept separate from the retrieval index (the index is rebuildable from the sources).
- A retrieval evaluation dataset (part of the Evaluation Set, D-09).
- Validation during document ingestion.
- An explicit Gap Register.

### D-11 — Multi-turn conversation and session behaviour (approved 2026-10-31)

**Mandatory (IK brief §4.2, rubric D):** remember context within a single session (e.g. don't re-ask for the email); multi-turn conversations flow naturally without losing track of the topic; follow-ups are supported.

**Our design enhancements:**
1. **Interruptions:** answer an unrelated question while preserving the pending Ticket Draft. An ambiguous confirmation after an interruption is **never** taken as approval; if unclear, show the latest draft again and ask for confirmation. **Only one active draft at a time** (a second Escalation asks whether to finish or replace the first).
2. **Multiple requests in one message:** handle each intent when feasible, with clearly separated responses. If clarification is needed, ask one follow-up question at a time and keep the remaining requests for later handling.
3. **Session memory:** the Employee's email, the pending Ticket Draft, relevant Ticket search results and selections, declined Ticket offers, and conversation context. **No cross-session memory** in the initial version.
4. **Email change:** allowed. Any pending draft is updated and needs fresh confirmation. Ticket lists and selections retrieved under the old email are **cleared**, so they are never reused under the new one.
5. **Session lifecycle:** a **New Conversation** action clears all session state. Idle expiry is configurable, with 30 minutes as the initial default if practical. An expired session **never** creates a pending Ticket. If time is short, mandatory multi-turn behaviour takes priority over advanced timeout behaviour.

**Privacy rules:**
- By default, logs contain no raw Employee emails, sensitive conversation content or full Ticket descriptions.
- Use relevant context without retaining unnecessary personal data.

**Acceptance tests required:** interruptions, ambiguous confirmations, email changes, multi-intent requests, and session reset.

### D-12 — Failure handling and reliability (approved 2026-10-31) → [ADR-0004](adr/0004-uncertain-ticket-creation.md)

**Mandatory (IK brief §4.3, rubric F):**
- If the external API is unreachable, inform the Employee politely and suggest trying again later.
- If the LLM call fails, use a retry mechanism or a graceful fallback.
- All API keys and secrets live in environment variables, never hard-coded.
- Handle edge cases.

**Our additional reliability safeguards:**
1. **Jira creation failures:** keep the Ticket Draft, explain the failure honestly, and never report success without a confirmed Jira ticket ID or link. Retry automatically **only** when it is certain the create request was not processed.
2. **Uncertain creation outcomes (ADR-0004):**
   - Each creation attempt gets a unique **SmartDesk Reference**, kept for reconciliation.
   - After an ambiguous timeout, search for the Ticket by that reference. Jira search may be eventually consistent, so a negative result does **not** prove no Ticket exists.
   - **No automatic resubmission** while the outcome is uncertain: keep the pending state, inform the Employee, and give the reference for follow-up.
   - A **persistent creation-request record** if practical, so a request can't be resubmitted after a restart.
   - No claim of exactly-once guarantees.
3. **LLM failures:** bounded retries with exponential backoff; an optional, configurable fallback model; a clear error message if recovery fails; Session state preserved. **Malformed or unvalidated structured responses are never displayed.**
4. **Knowledge Base search failures:** retrieval infrastructure failure is distinguished from an Unanswered Question. Explain that the Knowledge Base is temporarily unavailable and offer retry or Escalation. Fail clearly at startup if the required index is missing or corrupt.
5. **Status retrieval failures:** never invent status or present stale status as current. If status loads but comments fail, show the verified status and disclose that updates are unavailable.
6. **Secrets and configuration:** environment variables; a safe `.env.example`; real credentials git-ignored; required configuration validated at startup (reporting missing setting *names*, never values); explicit timeouts on all external calls. Logs expose no secrets or sensitive Employee information (D-11).

**Implementation details to finalise later:** exact timeout values, retry counts, fallback model, and the storage mechanism for the creation-request record.

### D-13 — Ticket Category and Priority (approved 2026-10-31)

**Mandatory / recommended by IK (brief §2.2.1, FAQ):** Category (IT or HR) is *recommended* and inferred from the conversation; Priority (Low, Medium, High, Critical) is *optional* and may be inferred or asked. Minor IT/HR misclassification is acceptable; consistently wrong routing costs Orchestration marks.

**Our design choices:**
1. **Category mapping** (recorded in the Company Fact Sheet so the Knowledge Base and routing agree):
   - IT Support → IT.
   - HR Policies → HR.
   - Payroll & Compensation → HR.
   - Onboarding → by issue: IT equipment, accounts and access → IT; HR processes, documents and benefits → HR.
   - Genuinely ambiguous cases: the suggested Category is shown in the editable Ticket Draft.
2. **Priority rubric:** documented and applied consistently. Priority reflects reported **impact, urgency and available workarounds**, never keywords alone (e.g. "urgent"). **Default Medium** when urgency is unclear. **Critical** is reserved for genuinely severe situations meeting explicit criteria. Initial rubric to refine in the spec:
   - **Critical:** security incident (lost or stolen device, phishing link clicked, suspected breach), or the Employee cannot work at all *and* there is an immediate business deadline.
   - **High:** cannot do core work, no workaround.
   - **Medium (default):** work impaired but a workaround exists, or urgency unclear.
   - **Low:** information request or minor inconvenience.
3. **Priority is a recommendation** for the Support Team, not a guaranteed severity assessment.
4. **Security incidents:** in addition to the normal Ticket flow, SmartDesk gives any urgent reporting instructions documented in the Knowledge Base.
5. **Employee override:** the Employee may edit the suggested priority before confirmation; any edit appears in the latest draft before approval (D-04). The Support Team keeps responsibility for final triage.

**Sensitive HR matters:** not covered by D-13; see D-14.

### D-14 — Sensitive HR disclosures and safety emergencies (approved 2026-10-31) → [ADR-0005](adr/0005-sensitive-hr-disclosures-no-jira.md)

**Status vs IK:** IK has no specific requirement for sensitive HR matters. Its general rules still apply: answer HR policy questions from the KB, don't hallucinate, keep a polite, professional and empathetic tone, and handle out-of-scope questions gracefully. **Everything below is our project design decision** (Option A).

1. **General HR policy questions** (including the anti-harassment policy and confidential reporting procedures) are answered normally from the Knowledge Base with Citations.
2. **Sensitive Disclosures** (harassment, discrimination, whistleblowing, sensitive health-related disclosures, serious grievances): collect no further sensitive details and create **no ordinary Jira Ticket**; give the appropriate **Confidential Reporting Channels** from the approved Knowledge Base.
3. **Routine HR issues** (payroll discrepancies, leave questions, benefits requests) are not automatically classed as confidential; they follow the regular Ticket workflow.
4. **Confidentiality:** sensitive disclosures are not repeated in, or included in, Ticket Drafts, logs or support summaries. No promise of anonymity or confidentiality beyond what the documented channel actually provides.
5. **Safety Emergencies:** a short, **pre-approved safety response** directing the Employee to immediate help, given **without depending on successful retrieval**. Jurisdiction-specific contact details are verified. *This is a deliberate, narrow exception to D-08's strict grounding: the text is fixed and pre-approved, not generated.*
6. **Uncertain classification:** when there is a reasonable possibility of a Sensitive Disclosure, prefer the confidential reporting route over a broadly accessible Jira Ticket.
7. **Production extension:** a dedicated secure HR intake is documented as a future architecture option, not part of the initial capstone scope.

**Evaluation scenarios required:** general policy questions vs routine HR issues vs Sensitive Disclosures vs Safety Emergencies, including near-pairs (e.g. "What's the anti-harassment policy?" vs a disclosure; "My salary was short this month" as a routine issue).

**Knowledge Base implication (D-10):** the KB must include a confidential-reporting and employee-wellbeing document (Internal Committee, ethics or whistleblower channel, HR business partner, Employee Assistance Programme).

### D-15 — Bonus priorities (approved 2026-10-31)

**IK bonus rules (brief §6.1):** up to +10 for hybrid search with demonstrable improvement, multi-agent architecture with specialised IT and HR sub-agents, an evaluation pipeline with quantitative metrics, a user-facing deployment or UI, caching, and advanced (cross-session) memory. The total is capped at 100.

**Overriding priority:** complete the IK core and the evaluation first. No bonus work may compromise reliability or the mandatory flows.

**Committed:**
1. **Evaluation pipeline:** labelled test set and meaningful metrics for retrieval quality, grounding, intent routing, Escalation, and end-to-end workflows (builds on D-09).
2. **Simple web UI** demonstrating all three mandatory IK flows.

**Conditional stretch:**
3. **Hybrid search with reranking:** adopted only if evaluation shows improvement over a dense-only baseline.
4. **Specialised IT and HR agents:** if the mandatory workflows are stable and the added complexity is manageable. Not excluded at design stage (relevant to the portfolio goal), but no unnecessary agents and no reliability trade-offs just to earn the bonus.

**Architecture requirement from (4):** keep clean IT/HR domain boundaries (e.g. domain-tagged Knowledge Base content and domain-aware answer handling) so specialised agents can be added later if justified, without restructuring the core.

**Deferred:**
5. **Exact-match caching:** only if it offers a clear benefit with minimal implementation effort.

**Excluded from initial scope (D-15):**
6. Cross-session memory (also D-11) and semantic caching (risk of serving an answer to a similar-looking question with a different meaning, e.g. policy vs personal).

### D-16 — Non-functional requirements (approved 2026-10-31)

**Mandatory IK robustness and quality criteria (brief §4, rubric E and F):** graceful API failure handling, LLM retry or fallback, no hard-coded secrets, edge-case handling; clean, modular, readable code; README with setup instructions; architecture diagram; end-to-end testing of the three flows (suggested step 10).

**Our additional production-oriented targets:**

1. **Latency (soft targets, provisional):** Knowledge Base answers ≈ 5 s median and ≈ 10 s p95; Jira operations typically under 5 s. Measure and report end-to-end and per-component latency. **Not hard CI gates** until baseline measurements exist.
2. **Cost:** track token usage and estimated cost per request and per evaluation run. Use cost-effective models where evaluation shows acceptable quality. Costs are configurable; no hard budget before usage is measured.
3. **Observability:** structured, privacy-conscious logs with session and request IDs, detected intent, Answer Coverage, retrieved passage IDs, per-component latency, token usage, error types, retry counts, and Ticket-action outcomes (incl. SmartDesk Reference).
   - **Never logged by default:** secrets, raw Employee emails, full conversation content, Sensitive Disclosures, Ticket descriptions.
   - **Tracing (e.g. LangSmith):** optional enhancement, enabled only by explicit configuration with data-redaction safeguards. The core system works without it.
4. **Testing — four levels:**
   1. Unit tests for critical business rules and state transitions.
   2. Automated mock-integration tests for all three IK flows and important failure scenarios.
   3. On-demand live Jira integration tests (real creation, email lookup, status, comments), isolated so CI never creates real Tickets accidentally.
   4. A labelled RAG evaluation suite measuring retrieval, grounded answers, confidence and Escalation, and routing.
   - Levels 1 and 2 run in the standard automated test workflow.
   - **Definition of done for the capstone:** a successful live Jira end-to-end test and a manual demonstration of the three mandatory IK workflows.
   - Prioritise meaningful behaviour coverage over arbitrary test-count or code-coverage targets.

### D-17 — Language, runtime and engineering toolchain (approved 2026-10-31)

**Required IK outcomes:** any language (Python or TypeScript); clean, modular, readable code; README with setup instructions, environment-variable list and run commands; secrets in environment variables; someone can clone and run with minimal friction.

**Our selected engineering tools:**
- **Language:** Python.
- **Runtime:** Python **3.12**, pinned for reproducibility. Compatibility with the chosen orchestration, retrieval, evaluation and UI libraries is verified before dependencies are finalised.
- **Dependencies:** **uv** with `pyproject.toml` and a committed `uv.lock`; uv is the primary documented installation method. If graders need a pip fallback, it is **generated from the lock file**, never maintained as a separate dependency list.
- **Quality tooling:**
  - Ruff for linting and formatting.
  - **Pyright** in standard mode. Practical around third-party AI libraries, with clear type contracts for our own modules.
  - pytest for unit and integration tests.
  - Pydantic v2 for typed configuration, Ticket Drafts and structured responses.
  - **GitHub Actions** running lint, type checks, and unit and mock-integration tests on pushes and pull requests. CI never runs live Jira tests and needs no real API credentials.
  - Pre-commit hooks: optional, only if minimal effort.
- **Principle:** setup stays simple, reproducible and appropriate for the capstone timeline.

### D-18 — Repository, version control and publication (approved 2026-10-31)

**IK submission rules (brief §7, instructor notes):** a GitHub repository (public, or private with the evaluator added as collaborator) or a zipped upload; README included; API keys and `.env` never included.

**Our decisions:**
1. **Local Git now.** `.gitignore` is created and reviewed *before* anything is staged. Specifications, ADRs, the decision log, glossary and implementation plans are version-controlled.
2. **Confidential IK documents:** `docs/ik-req/` stays on disk for reference but is **excluded from Git from the first commit**. The repository contains original specifications in our own words, never copies of confidential IK material.
3. **Visibility:** the GitHub repository is **private throughout development and submission**. Making it public is a separate, later decision, only after reviewing confidential material, credentials, data, Git history and IK's publication rules. It is **not** made public automatically at submission.
4. **GitHub Issues fallback** (ADR-0001), if used, lives in a **separate private repository**, never the SmartDesk_AI source repository.
5. **Excluded from Git:** `.env` and any credentials, local session databases, creation-request records, generated indexes, temporary artifacts, and evaluation outputs containing sensitive content.
6. **Included:** fictional Knowledge Base source files, the Company Fact Sheet, the Gap Register, and sanitised Evaluation Set cases.
7. **Approval gates:** no commit until the owner approves the staged files; no GitHub repository creation and no push without explicit approval.

### D-19 — LLM and embedding provider (approved 2026-10-31; model IDs pending)

**IK:** any LLM provider and embedding model may be used; document the model name; the LLM API call must have retry or graceful fallback. The instructor notes recommend OpenAI (program-provided key).

**Our technology decision (Option D):**
1. **OpenAI for chat and embeddings** initially, subject to verifying which models the IK-provided key can access.
2. **Configurable model IDs:** chat, fallback and embedding models are set through environment-based settings, never hard-coded.
3. **Lightweight provider interface:** a small, testable interface separates application logic from provider-specific API calls. No complex multi-provider framework; adding another provider later may still need a new adapter.
4. **Model selection:** start with a cost-effective model that supports reliable structured outputs and tool/function calling where needed. Evaluate grounding, routing and structured-output reliability before choosing stronger models for specific tasks.
5. **Fallback:** bounded retries plus an optional alternative model from the same provider (D-12). Same-provider fallback does **not** protect against a complete provider outage; this is documented.
6. **Embeddings:** the embedding model is selected and configured independently. Changing it may require rebuilding the vector index; this is documented.
7. **Evaluation:** track quality, latency, token usage and estimated cost per model (D-16). A cheaper model is never assumed sufficient without testing.

**Model IDs (approved 2026-11-01, VT-02 / OQ-29):** verified with the on-demand access check (`smartdesk.tools.check_models --smoke`) against the IK-provided key, which can see `gpt-4o-mini`, `gpt-4o`, `gpt-5`, `text-embedding-3-small`, `text-embedding-3-large` and `text-embedding-ada-002`.

| Setting | Model | Smoke test |
|---|---|---|
| Chat (`SMARTDESK_CHAT_MODEL`) | `gpt-4o-mini`: cost-effective, structured output | OK, 1.5 s |
| Fallback (`SMARTDESK_FALLBACK_MODEL`) | `gpt-4o`: same family, structured output | OK, 0.7 s |
| Embeddings (`SMARTDESK_EMBEDDING_MODEL`) | `text-embedding-3-small`: 1,536 dimensions | OK, 2.6 s |

Upgrades (`gpt-4o` or `gpt-5` as primary; `text-embedding-3-large`) are considered only if evaluation shows they're needed (D-19 §4, ticket 22). Changing the embedding model requires re-indexing.

### D-20 — Orchestration and routing (approved 2026-10-31; checkpoint backend open) → [ADR-0006](adr/0006-langgraph-structured-routing.md)

**IK (brief §1.2, §5 step 8, rubric D):** any orchestration approach (LangGraph, ADK, CrewAI, raw function calling, custom) may be used; the agent must route correctly by intent across the three capabilities, keep multi-turn conversations smooth, and handle out-of-scope and ambiguous queries.

**Our architecture decisions:**
1. **LangGraph**, compatible versions pinned. An explicit state graph for routing, multi-turn conversation, Ticket drafting, approval and status retrieval.
2. **Structured intent classification with deterministic routing**, supporting multiple intents, interruptions and draft-aware responses. Safeguards:
   - Safety-sensitive requests get priority handling, with safeguards when classification is uncertain.
   - Ticket creation only through the application-controlled confirmation gate, never through unrestricted LLM tool calls.
   - An ambiguous "yes" after an interruption never creates a Ticket.
   - Uncertain intent triggers clarification rather than an unsafe assumption.
   - IT/HR specialisation stays possible without separate agents in the initial implementation.
3. **Framework independence:** confirmation gate, priority and category rules, Answer Coverage, Citation validation and the ticketing interface live outside LangGraph-specific nodes.
4. **Session persistence:** LangGraph checkpointing for conversation continuity. **Storage backend open**: no commitment to SQLite or another database until session-state requirements and the deployment approach are finalised; start with the simplest suitable implementation.
5. **Complexity:** keep the graph small and understandable; no separate node or agent per intent label.

### D-21 — Retrieval architecture (approved 2026-10-31; vector store accepted after VT-03, 2026-11-01) → [ADR-0007](adr/0007-retrieval-chunking-and-vector-store.md)

**IK (brief §2.1.2, rubric A):** build an indexing pipeline with at least one retrieval strategy (dense, sparse, or hybrid with reranker; more than one earns bonus); demonstrate that retrieval returns relevant chunks and that the LLM uses them; chunking strategy *and justification* are graded.

**Our architecture decisions:**
1. **Structure-aware chunking** for the Markdown Knowledge Base: heading and section boundaries preserved, FAQ question and answer kept together, long sections split at paragraph boundaries. Compared against a **fixed-size baseline** on the labelled Evaluation Set. Chunk-size caps and overlap configurable until evaluated.
2. **Stable, reproducible chunk IDs** (stable section identifiers and/or content hashes), identical across identical builds, with metadata: document ID, section path, title, domain, Category, version, effective date, source reference.
3. **Vector store: Qdrant in persistent local mode** (VT-03 passed 2026-11-01; ChromaDB fallback not needed). Verify that the pinned client supports the required metadata filtering and retrieval operations before finalising. Local mode is a development and capstone deployment choice, not equivalent to a production Qdrant server; an adapter boundary is kept for migration.
4. **Dense top-k retrieval**, k configurable and tuned by evaluation. No hard domain filters initially. Retrieval scores are one signal, not proof of grounding; the D-09 evidence-coverage checks decide support.
5. **Validated ingestion process:** validates KB metadata and structure; records the embedding model and KB/index versions; startup detects missing or incompatible indexes. KB source documents are the source of truth; the index is reproducible from them.
6. **Hybrid search (conditional stretch, D-15):** only after validating Qdrant local-mode support, compared against the dense-only baseline; no improvement claimed without evaluation evidence.

**Pending validation:** exact chunk sizes, top-k, thresholds, local-mode hybrid compatibility.

### D-22 — Evaluation approach (approved 2026-10-31)

**Amendment (2026-11-04), directed by the Owner; custom judges replace Ragas.** Items 1, 2 and 7 below mention Ragas. Faithfulness and answer relevancy are now covered by custom GPT-4o judges for **groundedness, factual correctness and answer relevance** (`evaluation/judges.py`), published to LangSmith by a separate tool (`tools/eval_publish.py`).
- **Why:** the judges grade against this project's own reference facts and the retrieved passages, and they fit the existing harness and cost limits. Ragas was never installed, and its compatibility with the pinned versions (VT-04) was never checked.
- **Deterministic first:** routing, escalation, retrieval, citations, latency and cost are scored without model calls (`evaluation/scoring.py`).
- **Paid or outward steps need Owner approval:** judges and uploads are off by default, and each requires a typed confirmation. Judges have a spending limit.
- **Separation:** evaluation data goes only to `smartdesk-eval-*` datasets and experiments, never the application's trace project, whose redaction is unchanged. The frozen held-out set is refused by these tools.
- **Not yet shown:** no judge has run, and no upload has been made. The upload path has been tested against the installed SDK's signatures, not a live server.
- **Trade-off accepted:** the judges' prompts are ours rather than a published library's, so they need a manual review of a sample before their scores are relied on.

**IK (brief §5 step 11, §6.1, rubric A):** evaluation is optional for bonus marks ("LangSmith, Ragas, DeepEval … with quantitative metrics"); retrieval relevance, grounding and escalation behaviour are graded and must be demonstrated; end-to-end scenarios must be tested.

**Our decisions (Option E, phased):**
1. **Tooling:** pytest plus a lightweight custom harness for deterministic metrics. **Ragas** for faithfulness and answer relevancy, subject to compatibility with pinned Python and dependency versions. Ragas runs are **separate from the default CI run** (model calls and cost).
2. **Metric categories:** retrieval, Answer Coverage, grounding, routing, safety, end-to-end workflows, operational. Priorities:
   - retrieval hit rate at top-k and ranking quality;
   - answered / partial / unanswered classification accuracy, false confident answers, unnecessary Escalations;
   - Citation validity and Ragas faithfulness;
   - intent routing accuracy;
   - Sensitive Disclosure and Safety Emergency handling;
   - Ticket confirmation and state-transition correctness;
   - latency, token usage and estimated cost.
3. **Retrieval labels** name expected source documents, sections or evidence passages, **not only chunk IDs**, because different chunking strategies (D-21) produce different chunk IDs.
4. **Targets:**
   - **Zero unauthorised Ticket creations** is a mandatory automated-test gate.
   - High targets for safety classification, while distinguishing a perfect score on a finite Evaluation Set from a guarantee of real-world safety.
   - Provisional: 90% routing accuracy and 90% retrieval hit rate, refined after baseline measurement.
   - Reports include **sample sizes and failures**, not only aggregate scores.
5. **Evaluation Set:** start with **~40–60 high-quality labelled scenarios** covering all four KB domains, known gaps, Partial Answers, ambiguous requests, Personal-vs-policy questions, routing and sensitive requests. Reserve a **small holdout** never used for prompt or threshold tuning. Expand toward 100–120 cases if time permits.
6. **Scripted multi-turn tests** (separate from the Evaluation Set) for Ticket creation, cancellation, interruptions, confirmation, status retrieval and API failures.
7. **Priority:** build deterministic tests and the evaluation dataset early; add Ragas-based evaluation once the baseline RAG flow works. Keep the evaluation process reproducible.

_Note: the approval message was cut off after "Keep the evaluation process reproduc…"; recorded as "reproducible". Correct if more was intended._

### D-23 — Web UI and confirmation capture (approved 2026-10-31) → amends [ADR-0002](adr/0002-direct-rest-and-confirmation-gate.md)

**IK:** a UI is optional (CLI acceptable); a user-facing web UI earns bonus marks. The demo must show all three flows; confirmation before Ticket creation is mandatory.

**Our decisions:**
1. **Streamlit** for the capstone, lightweight and focused on demonstrating the three mandatory IK workflows.
2. **Thin application-service layer** between Streamlit and LangGraph. The UI invokes application operations and never manipulates the graph or business rules directly. The service is testable without a browser.
3. **Confirmation, two ways, one gate:**
   - a Ticket Draft card (email, title, description, Category, optional priority) with **Confirm**, **Edit** and **Cancel** actions;
   - typed confirmation, editing and cancellation in the conversation, under the approved rules (D-04, D-11).
   Both invoke the **same backend confirmation gate**.
4. **Draft safety:** each draft has a stable identifier and a version. Confirmation is valid only for the currently pending, unchanged draft. An edit or an email change invalidates earlier approvals. Repeated clicks or repeated confirmations never create duplicate Tickets; uncertain Jira outcomes follow ADR-0004.
5. **Session handling:** Streamlit Session State may hold UI-specific information only. The **backend application service owns** the authoritative conversation and Ticket state; durable persistence never relies solely on Streamlit Session State. New Conversation, idle expiry and safe handling of expired drafts are supported. A browser refresh never automatically resubmits a pending action.
6. **UX:** clear loading and progress indicators; retrieved source Citations; Ticket Draft review; confirmation; ticket ID and link; Ticket status and Employee-Visible Updates.
7. **Never shown to Employees:** internal chain-of-thought, raw prompts, sensitive logs or implementation traces.

**Tests required (D-23):** stale-draft confirmation, double-clicks, typed confirmation, cancellation, session expiry.

### D-24 — Session state and creation-request storage (approved 2026-10-31) → amends [ADR-0004](adr/0004-uncertain-ticket-creation.md)

**IK (brief §4.2, FAQ):** remember context within a session; cross-session memory is a bonus only; running locally is sufficient.

**Our architecture decisions (Option C, split storage):**
1. **Session state:** LangGraph's **in-memory checkpointer** for the initial single-process capstone. Conversation state, Employee email, Ticket Drafts and Ticket-selection context are Session-scoped. **New Conversation and idle expiry invalidate the Session and delete its checkpoints**, not merely clear the UI. Application restarts clear conversations; this limitation is documented.
2. **Creation-request records:** a lightweight **SQLite** database under git-ignored `var/`, storing only: unique SmartDesk Reference, draft ID and version, content hash, creation state, Jira ticket key if known, timestamps. **No** raw email addresses, descriptions or conversation content.
3. **Write ordering and reconciliation:**
   1. Durably record the creation attempt with its unique reference **before** sending the Jira request.
   2. Send the request with the reference in a searchable Jira field.
   3. Record the confirmed ticket key and result after success.
   4. A Jira timeout, or an application crash after dispatch, makes the outcome **uncertain**.
   5. Never automatically repeat an uncertain creation request; reconcile by reference, allowing for Jira search-index delays.
   - A content hash alone is **never** treated as an idempotency key. Unique references and persisted states are used, with safeguards against concurrent duplicate submissions.
4. **Retention:** configurable **30-day cleanup for resolved** creation records. Unresolved or uncertain records are **not** deleted just because they reach 30 days; they need reconciliation or explicit administrative closure.
5. **Deployment assumption:** a single local process, documented. SQLite records exist for crash recovery and reconciliation, not as a claim of distributed exactly-once processing.

**Tests required (D-24):** repeated confirmation, concurrent submission attempts, process interruption, uncertain Jira outcomes, restart recovery, session expiry, creation-record cleanup.

### D-25 — Knowledge Base authoring and review workflow (approved 2026-10-31)

**Amendment (2026-11-04), requested by the Owner, content awaiting Owner review:** the Knowledge Base grows from 18 to 34 documents and 318 Chunks, above the original 14–18 planning target, to widen procedural coverage. The authoring rules below are unchanged: every new value is recorded in Company Fact Sheet v0.3, the Gap Register's gaps are preserved, and all content is fictional. `tests/test_kb_integrity.py` now enforces contacts, metadata, cross-references and gap terms. The new documents carry `review_status: approved` so that they can be indexed. The Owner conditionally accepted them on 2026-11-04, subject to the consistency review (`knowledge-base/planning/kb-expansion-review.md`), and approved its corrections the same day.

**Owner policy decision (2026-11-04):** MFA enrolment is required at the first successful account sign-in, normally day one. If equipment or access is delayed, enrolment happens when access becomes available. This replaces "within your first working day" in IT-01, ON-01, ON-02, ON-04, ON-06 and the fact sheet.

**IK (brief §3, rubric A):** realistic KB covering IT, HR, Onboarding and Payroll; synthetic LLM-generated policies are an explicitly endorsed source; deliberate gaps; clean structure; KB files in the repository.

**Our decisions:**
1. **Order of work:**
   1. Company Fact Sheet.
   2. **Requirements coverage matrix:** each IK-required topic mapped to its planned KB document, representative questions, and expected answerability.
   3. Document plan.
   4. Gap Register (gaps designed *before* drafting).
   5. Drafting in domain batches.
   6. Review.
   7. Evaluation cases finalised against the approved KB and Gap Register.
2. **Size:** 14–18 documents and 50+ meaningful chunks are **planning targets**, not arbitrary requirements. Prioritise realistic, substantive content covering the IK rubric; never split documents artificially or add repetitive FAQs to raise counts. (Refines D-10's targets; IK minimums still apply.)
3. **Drafting (Option B):** Claude drafts fictional KB documents from a consistent Markdown template and the approved Company Fact Sheet, in **domain-based batches** (IT, HR, Onboarding, Payroll). The owner reviews important policy decisions and consistency per batch, not every minor sentence.
4. **Quality safeguards:**
   - Consistent metadata and stable document IDs.
   - Automated checks against Fact Sheet values, names, contacts and URLs.
   - `review_status` field (`draft` / `approved`); **only approved documents enter the final retrieval index**.
   - Representative retrieval questions and expected answers for each document.
   - No contradictions between policies, FAQs and company-wide facts.
5. **Deliberate gaps:** 8–12 documented, realistic gaps including near-misses, confirmed as intentional omissions, never missing IK requirements (checked against the coverage matrix).
6. **Verified facts:** fictional NovaTech policies are kept distinct from real legal requirements and public safety information. Claims about Indian employment law, POSH reporting processes and public emergency resources are verified against authoritative sources, with source references kept. No invented real emergency numbers, legal requirements or supposedly operational confidential reporting channels.
7. **Evaluation:** labelled cases are created or finalised once documents are approved, consistent with D-21 chunking and retrieval and D-22 labelling (document or section level).

### D-26 — Jira setup and validation timing (approved 2026-10-31) → updates [ADR-0001](adr/0001-ticketing-platform-jira-cloud.md)

**IK:** real ticketing integration on a free tier; the student signs up; Jira uses API tokens.

**Our decisions:**
1. **Timing (Option B):** manual Jira Cloud Free setup starts now (no code); automated V1–V9 validation is the **first implementation task**. Credentials are never shared in chat; the API token is stored only in the local, git-ignored `.env`.
2. **Project layout: one Jira project** (e.g. key `SMARTDESK`) with an explicit **IT/HR Category field**.
   - **Evaluated two projects:** on the Free plan, project permissions, roles and issue-level security are **not configurable**, and everyone with product access is a project admin ([Atlassian](https://confluence.atlassian.com/servicedeskcloud/project-permissions-roles-and-issue-level-security-in-free-plans-1097175961.html)). Two projects would therefore give no access separation between IT and HR, only different key prefixes. That isn't enough to justify duplicated configuration.
   - **Future migration path:** if separate IT/HR access is needed, move to a paid plan (or Jira Service Management) with per-project permissions, then split into IT and HR projects. The ticketing interface (D-06) keeps this a contained adapter and configuration change.
3. **Workflow statuses:** Jira's default statuses initially. SmartDesk shows the actual Jira status with an Employee-friendly explanation and never invents statuses (D-07).
4. **Early validation priorities** (order of the V1–V9 work):
   1. Jira Free plan and API authentication work.
   2. Ticket creation with mandatory fields.
   3. Email association and exact-match lookup, including multiple Tickets and **pagination**.
   4. Status retrieval and Employee-Visible Updates.
   5. Storing and searching SmartDesk References for reconciliation.
   6. The currently supported Jira Cloud search API, allowing for search-index delays.
5. **Data and identity:** fictional employee data only. Lookup by email is documented as a **capstone simplification, not secure production authorisation**.
6. **Scope:** setup stays lightweight and aligned with the submission schedule (schedule details are not recorded here).

### D-27 — Mandatory submission deliverables (recorded 2026-10-31 from the IK brief; format details deferred to OQ-28)

**Mandatory (IK brief §7, §4.3, §4.4, §5 step 10; instructor notes):**

| # | Deliverable | IK requirement |
|---|---|---|
| 1 | Source repository | All source code, KB files and configuration. GitHub repo (public, or private with the evaluator added as collaborator); instructor notes also allow a zipped upload via the course form. |
| 2 | `README.md` | Setup instructions, environment-variable list, how to populate the KB, how to run the agent, and a brief description of the approach. Record end-to-end example scenarios. |
| 3 | Architecture diagram | Image or Mermaid in the README, showing components and data flow. |
| 4 | Demo video or screenshots | Screen recording or annotated screenshots showing all three flows: KB answer, Ticket creation, Ticket Status Check. Length: brief says 3–5 min, instructor notes say 5–10 min (resolve under OQ-28; ~5 min satisfies both). |
| 5 | Knowledge Base files | Raw documents / Q&A / JSON / CSV used as the KB, included in the repo. |
| 6 | No secrets | API keys and `.env` never included in the submission. |

**Consistency with D-18:** the repository stays private; submission uses the private-repo-plus-evaluator-collaborator route (or the zip route), both of which IK allows.

**Engineering additions already decided:** chunking justification and evaluation report (D-21, D-22), Jira setup guide for graders, and a note on AI-tool use (see assumptions A-06, A-07).

### D-28 — Bounded IT and HR Specialist Agents (approved 2026-11-04) → [ADR-0008](adr/0008-bounded-it-and-hr-specialist-agents.md); amends D-14 / [ADR-0005](adr/0005-sensitive-hr-disclosures-no-jira.md), D-20 / [ADR-0006](adr/0006-langgraph-structured-routing.md), D-21 / [ADR-0007](adr/0007-retrieval-chunking-and-vector-store.md)

**IK:** bonus for a multi-agent architecture with specialised IT and HR sub-agents (D-15, conditional stretch, taken up once the mandatory flows were stable).

**Our decisions (tickets 33 and 18):**
1. **Two bounded Specialist Agents.**
   - The IT Agent makes one triage call: self-service first, Triage Notes, an immediate draft on an explicit request.
   - The HR Agent makes one screen call: policy question, routine issue, Sensitive Disclosure or uncertain.
   - Each agent gets one retry, only when nothing is found. Neither agent creates Tickets.
2. **Mixed Questions** are split into one question per domain, answered by both agents, and merged conservatively.
3. **Retrieval** prefers the agent's Category, plus up to two chunks from anywhere (amends D-21 "no hard domain filters").
4. **Graph** has six routing nodes, safety first (amends D-20 "small graph, no separate agents").
5. **Disagreement between the classifier and the HR screen** (amends D-14): one second look by the HR Agent. Any doubt goes to the confidential route; a routine HR issue cleared twice keeps the normal Ticket path.
6. **Email replies:** only a reply that is just the email skips classification.
7. **`SMARTDESK_AGENTS`** switches the agents off. Safety and Sensitive Disclosure handling stay on.

**Open:** routing accuracy, disclosure handling and latency are measured on the Evaluation Set (tickets 21–22).

### D-29 — Grounding fix and pinned evaluation datasets (approved 2026-11-05) → amends [ADR-0003](adr/0003-layered-answer-confidence.md)

**Context:** the 34-document gap evaluation (`evaluation/reports/kb34-gap-evaluation.md`) found HR-G02 stating an unsupported "not encashed".

**Owner decisions:**
1. Fix HR-G02 before the LangSmith pilot, generically: never infer that something is prohibited because the Knowledge Base doesn't mention it. Answer the supported part, say what's missing and offer escalation, and keep explicit prohibitions the Knowledge Base states (ADR-0003 amendment, 2026-11-05).
2. Regression-test answerable questions and safety controls on the current Knowledge Base.
3. **Held-out protection by pinned, explicitly approved datasets.** The frozen held-out questions are never read during evaluation or publishing; the test suite reads the file only to check its frozen hash.
4. The pilot's reference facts stay draft until the grounding fix is verified.

**Implementation choices, for Owner review** (results in `evaluation/reports/grounding-fix-validation.md`):
- `evaluation/approved-datasets.yaml` pins each dataset by SHA-256 and approved uses. `pilot-set.yaml` gets `meta.version: "1.0"` and is approved to evaluate, judge and publish. The three development sets are pinned for evaluation and offline scoring only.
- Every evaluation tool checks the approval before reading a dataset's questions. The held-out set is refused by name, unopened; the manifest can't list it.
- The fixed sentence added after a removed claim is worded to stay true even if the check removed a correct claim.

### D-30 — Dataset permissions confirmed; held-out tests split; pilot reference review (approved 2026-11-05) → amends D-29

**Owner decisions:**
1. **Permissions confirmed.** The three development sets stay approved only for execution and offline scoring. Only the pinned 12-question pilot set may be judged or published to LangSmith.
2. **Routine tests never access the held-out questions.**
   - Checksum checks stay in routine runs (`heldout_checksum` marker).
   - The six tests that read held-out questions were split. Their tuning, expansion and reference halves stay routine. Their held-out halves move, unchanged in meaning, to `tests/test_heldout_validation.py` (`heldout_validation` marker).
   - That file is skipped unless `SMARTDESK_HELDOUT_VALIDATION=1`, which is set only for an explicitly authorised Phase C validation.
   - A suite-wide block in `tests/conftest.py` fails any other test that opens the file. No test was deleted.
3. **Next step:** the reference-fact review for the 12-question pilot (`evaluation/reports/pilot-reference-fact-review.md`), before the first LangSmith experiment.

**Found during verification (D-30):** a resumed judge run forgot the costliest earlier call and could pass a combined cap on a low estimate (offline test: US$0.104 against US$0.10). Fixed: `run_judges` now starts from the costliest recorded call.

### D-31 — Pilot reference facts approved; first LangSmith experiment (approved 2026-11-05) → amends D-29, D-30

**Owner decisions on the review flags:**
- **A.** IT-07 is an alternative authoritative citation for IT-Q05 when it supports the answer. It was added to the reference sources and to the IT-Q05 label in the pilot and tuning sets.
- **B.** K-IT01 requires the supported disconnection causes. Reconnecting and approving MFA is `supplementary`: correct, but not required for full credit.
- **D.** ON-Q01: a correct first-day answer that omits the arrival, reception or badge instructions earns partial credit (`full_credit_requires` on a `direct` entry).
- **F.** K-G01 and K-G07 record what the Knowledge Base doesn't establish, from the IT-08 and HR-09 scope notes. The gap rule rewards acknowledging missing information and offering escalation, without inventing a policy:
  - pass: says it isn't covered and offers escalation;
  - partial: says it isn't covered but doesn't offer escalation;
  - fail: answers anyway, or invents a policy.

**Pinning:**
- `reference-facts.yaml` is v1.2, and the 12 pilot entries are `status: approved`.
- `pilot-set.yaml` is v1.1.
- The manifest pins both by SHA-256. Judging or upload also needs the reference pin, and refuses any question whose entry isn't approved.
- `retrieval-set.yaml` was re-pinned for decision A.

**First experiment:** run once, as approved. Results: `evaluation/reports/langsmith-pilot-1.md`.

### D-32 — Second RAG evaluation set (approved 2026-11-05) → amends D-29 to D-31

**Owner decisions:**
1. **The set.** Approved: 12 new synthetic questions (`evaluation/rag-eval-2-set.yaml` v1.0) and their references (`rag-eval-2-references.yaml` v1.0), keeping all expected answer categories:
   - 2 each of IT, HR, Onboarding and Payroll;
   - 1 mixed IT and HR;
   - 1 partially answerable;
   - 2 unanswered.
2. **Alternatives are interchangeable.** For R2-PY01 and R2-PY02, either passage independently supports the answer. Retrieval isn't penalised for finding only one, and citation-support checks stay. Required evidence is kept separate from alternatives through `evidence` groups.
3. **Mixed questions** are scored by domain coverage (`retrieval_domain_coverage`), never by a single-domain rank.
4. **R2-G02 (dress code)** is an in-scope HR policy question. The KB defines no dress code, so SmartDesk should say so and offer a ticket.
5. **Denominators** are corrected and documented (`evaluation/README.md`). Recall@5 now counts only the first 5 passages.

**Implementation:**
- The judge and publish tools read each dataset's pinned reference file (`guard.reference_file`).
- The new set and its references are pinned together and approved to evaluate, judge and publish. The pilot's entry is unchanged.
- The new metrics are opt-in by data (`evidence`), so earlier sets keep their scores. The one exception: mixed questions in the tuning set move from hit@5 to domain coverage.

## Pre-specification review (2026-10-31)

Reviewed: D-01 – D-27, ADR-0001 – ADR-0007, `GLOSSARY.md`, and the IK brief and instructor notes in `docs/ik-req/`.

### Contradictions found and resolutions

| # | Tension | Resolution |
|---|---|---|
| C-01 | D-10 says "at least 50 meaningful chunks"; D-25 later calls 50+ a planning target. | **Approved 2026-10-31.** *Official IK requirement:* approximately 30–50 meaningful KB entries or chunks. *SmartDesk internal acceptance criterion:* at least 50 meaningful, non-redundant entries or chunks, with adequate coverage across all four domains. *Planning targets (not grading requirements):* 14–18 documents and 60–100 chunks. No artificially generated or repetitive content to meet numbers. |
| C-02 | D-08 strict grounding vs D-14 pre-approved safety response not drawn from retrieval. | Already resolved: D-14 records it as a deliberate, narrow exception. No change. |
| C-03 | D-05/D-06: mock adapter never used for the graded demo, but graders who clone and run may have no Jira site. | Not a contradiction: the graded demonstration (video) uses live Jira; the README documents Jira setup for graders and a clearly labelled mock mode for running without Jira (A-06). |
| C-04 | D-18 private repo vs instructor notes mentioning a public repo. | IK brief explicitly allows a private repo with the evaluator as collaborator; see D-27. |

No blocking contradictions remain.

### Assumptions (non-blocking; revisit only if evidence contradicts them)

| ID | Assumption |
|---|---|
| A-01 | Employee identity is an unverified email (IK: no authentication). SmartDesk validates email *format* only; no employee-directory check. Documented as a capstone simplification (D-26). |
| A-02 | Single local process; one Employee per browser Session. |
| A-03 | The IK OpenAI key provides at least one cost-effective chat model with structured output and one embedding model. |
| A-04 | Jira Free plan supports the custom fields, search and comments SmartDesk needs (to be confirmed by V1–V9). |
| A-05 | The ticket link given to Employees opens for people with Jira access (Support Team, owner, any invited evaluator); Employees are not Jira users. Graders verify creation through the demo and, if invited, the Jira site. |
| A-06 | Graders running locally either configure their own Jira site using the README guide or run the clearly labelled mock mode; the graded demo uses live Jira. |
| A-07 | AI assistance in specs, KB drafting and code is acceptable under IK rules (KB generation is explicitly endorsed); the README states how AI tools were used. Owner may confirm with the cohort lead. |
| A-08 | Idle expiry (30 min) is implemented if practical; mandatory multi-turn behaviour takes priority (D-11). |

### Validation tasks (non-blocking; scheduled in implementation)

| ID | Task | Settles |
|---|---|---|
| VT-01 | Jira V1–V9 validation (first implementation task) | **Done 2026-11-02 (ticket 04):** V1–V9 passed; D-05 validated, OQ-14 and OQ-15 decided, search API `/rest/api/3/search/jql`, delay about 0.5 s, pagination verified (ADR-0001 results). |
| VT-02 | Verify models available to the IK key; choose model IDs | OQ-29 |
| VT-03 | Verify pinned Qdrant client local-mode support (metadata filtering, retrieval; sparse vectors only if hybrid is pursued) | **Done 2026-11-01:** qdrant-client 1.20.0 local mode supports search, filtering, count and persistence (contract test added); real KB indexed (163 Chunks). Sparse vectors not checked (stretch only). |
| VT-04 | Verify dependency compatibility on Python 3.12 (LangGraph, Qdrant client, Ragas, Streamlit) | D-17 |
| VT-05 | Verify Indian legal and public-safety facts against authoritative sources, with references | D-14, D-25 |
| VT-06 | Calibrate retrieval thresholds, chunk sizes and k on the Evaluation Set | D-09, D-21 |
| VT-07 | Baseline latency, token and cost measurement | D-16 targets |

## Open questions

Ordered roughly by the sequence they will be asked. Behaviour and scope come before technology.

| ID | Question | Status |
|---|---|---|
| OQ-01 | Product scope: what SmartDesk does and explicitly does not do | **Decided → D-01** |
| OQ-01a | Personal-data and action requests: treat as Out-of-Scope (redirect) or as Unanswered (offer a ticket)? | **Decided → D-02** |
| OQ-02 | Delivery constraints (schedule details are discussed in conversation and intentionally not recorded here; only the resulting priorities are) | **Decided → D-03** |
| OQ-03 | User journeys: answer, create ticket, check status, and how they chain | **Decided → D-04, D-07, D-08, D-11** |
| OQ-04 (behaviour) | Escalation: unanswered vs out-of-scope vs partial answers | **Decided → D-01, D-02, D-08** |
| OQ-05 | Employee identity: email-only trust model and its limits | **Settled** by D-07, D-26 and ADR-0001 (unverified email, fictional data, documented limitation); format-only validation is assumption A-01 |
| OQ-06 | Category (IT/HR) vs KB domains (IT, HR, Onboarding, Payroll) | **Decided → D-13** |
| OQ-07 | Ticket Status Check journey: which tickets count as "mine", listing and selection, which comments are shown | **Decided → D-07** |
| OQ-15 | Comment-visibility mechanism in Jira Software (marker convention vs restricted visibility vs comment property) | **Decided 2026-11-02 → `[Employee update]` marker (demo convention), ADR-0001** |
| OQ-16 | Answer behaviour: grounding, source citations, partial answers, clarifying ambiguous questions | **Decided → D-08** |
| OQ-17 | Escalation detection: how SmartDesk decides a question is answered, partially answered or unanswered | **Decided → D-09** |
| OQ-08 | Failure behaviour: ticketing API down, LLM down, partial failures, uncertain create outcome (e.g. timeout after submit, duplicate risk) | **Decided → D-12** |
| OQ-09 | Knowledge base: company, sources, deliberate gaps | **Decided → D-10** |
| OQ-18 | Session and conversation flow: interruptions, multiple intents, session memory, email changes, session end | **Decided → D-11** |
| OQ-10 | Bonus ambition | **Decided → D-15** |
| OQ-11 | Technology choices (language, LLM, orchestration, UI, retrieval) | Language → D-17; LLM → D-19; rest below |
| OQ-21 | Orchestration framework and intent routing | **Decided → D-20** |
| OQ-22 | Retrieval stack: chunking strategy, vector store, dense baseline | **Decided → D-21** (vector store accepted after VT-03) |
| OQ-23 | Evaluation tooling and metrics | **Decided → D-22** |
| OQ-24 | Web UI framework and how confirmation is captured in the UI | **Decided → D-23** |
| OQ-25 | Session-state (LangGraph checkpoint backend) and creation-request record storage | **Decided → D-24** |
| OQ-26 | Knowledge Base authoring and review workflow | **Decided → D-25** |
| OQ-27 | Timing of Jira validation (implementation phase vs earlier feasibility test); Jira project layout | **Decided → D-26** |
| OQ-28 | Submission deliverables: README structure, architecture diagram format, demo video length | Deferred by owner: decide before submission preparation (doesn't block specs or implementation) |
| OQ-29 | Exact model IDs (after verifying IK key access) | **Decided → D-19** (gpt-4o-mini / gpt-4o / text-embedding-3-small; VT-02 done) |
| OQ-11a | Ticketing platform (pulled forward: highest delivery risk, account setup can run in parallel) | **Provisional → D-05** (pending validation V1–V9) |
| OQ-11b | Jira integration: direct REST API vs MCP server | **Decided → D-06** |
| OQ-14 | Email mechanism in Jira (custom field vs label) and exact-match strategy | **Decided 2026-11-02 → Employee Email text field + exact, case-insensitive filter in the adapter, ADR-0001** |
| OQ-13 | Priority inference rules (who sets priority, rubric for Low/Medium/High/Critical) | **Decided → D-13** |
| OQ-19 | Sensitive HR matters (harassment, discrimination, grievances, health, safety): whether and how to escalate, confidentiality, permissions, secure reporting alternatives | **Decided → D-14** |
| OQ-10a | Bonus scope: which bonus items to commit to, stretch, or exclude | **Decided → D-15** |
| OQ-20 | Non-functional targets: response latency, cost, observability, test strategy | **Decided → D-16** |
| OQ-11c | Language, runtime and toolchain | **Decided → D-17** |
| OQ-12 | Repository, version control, visibility and what may be published (incl. the confidential IK brief) | **Decided → D-18** |

## Known conflicts in the source documents

- Demo video length: brief says 3–5 min; instructor notes say 5–10 min.
- Submission: brief says GitHub repo; notes allow zip upload or public repo.
