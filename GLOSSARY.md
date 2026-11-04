# SmartDesk AI

A first-line IT and HR help desk agent: it answers employee questions from a curated knowledge base, escalates questions it can't answer as support tickets, and reports the status of an employee's tickets.

## Language

### People

**Employee**:
The person talking to SmartDesk, identified only by the email address they give.
_Avoid_: User, customer, requester, reporter

**Support Team**:
The human IT or HR staff who work Tickets on the ticketing platform.
_Avoid_: Agent (reserved for SmartDesk and its Specialist Agents), admin

### SmartDesk's agents

**Specialist Agent**:
The part of SmartDesk responsible for one domain, IT or HR. It decides, within fixed limits, how a message in that domain is handled. It answers only from its domain's guides, and it never creates a Ticket itself.
_Avoid_: Sub-agent, bot, assistant, worker

**IT Agent**:
The Specialist Agent for IT support and IT onboarding. It gives self-service guidance first. It gathers the facts the Support Team would need to fix an IT problem, and starts a Ticket Draft straight away when the Employee asks for one.
_Avoid_: IT bot, tech support agent

**HR Agent**:
The Specialist Agent for HR policies, HR onboarding, and payroll and compensation. It decides whether an HR message is a policy question, a routine HR issue or a possible Sensitive Disclosure, and sends possible Sensitive Disclosures to Confidential Reporting Channels.
_Avoid_: HR bot, people agent

**Triage Notes**:
The facts the IT Agent gathered about an IT problem (device, error message, when it started, what was tried, impact), added to the Ticket Draft for the Support Team.
_Avoid_: Metadata, diagnostics, ticket fields

**Mixed Question**:
An In-Scope Question with both an IT part and an HR part. Each part is answered by its own Specialist Agent, and any part that can't be answered is named.
_Avoid_: Compound question, multi-domain query

### Questions

**Knowledge Base**:
The curated set of general IT, HR, Onboarding and Payroll policy and how-to documents of NovaTech Solutions (the fictional company) that SmartDesk answers from.
_Avoid_: KB docs, wiki, corpus

**Citation**:
A reference in an answer to the specific retrieved Knowledge Base passage that supports the claim it accompanies.
_Avoid_: Source link, reference, footnote

**Partial Answer**:
An answer to an In-Scope Question where the Knowledge Base supports some parts but not others; the unsupported parts are stated explicitly and may be escalated.
_Avoid_: Incomplete answer, best-effort answer

**Answer Coverage**:
How much of an In-Scope Question the Knowledge Base supports: answered, partially answered or unanswered.
_Avoid_: Confidence, certainty, score

**Evaluation Set**:
The labelled collection of example questions, each with its expected Answer Coverage or handling, used to calibrate and test SmartDesk.
_Avoid_: Golden set, test data, benchmark

**Company Fact Sheet**:
The single source of truth for NovaTech's numbers, names, contacts and URLs that every Knowledge Base document must agree with.
_Avoid_: Config, master data

**Coverage Matrix**:
The mapping from each IK-required Knowledge Base topic to the document that covers it, representative questions, and expected answerability.
_Avoid_: Topic list, traceability table

**Gap Register**:
The list of topics the Knowledge Base deliberately leaves out or only partly covers, each with its expected handling.
_Avoid_: Missing topics, exclusions list

**Chunk**:
A retrievable passage of a Knowledge Base document (a section, part of a long section, or one FAQ entry) with a stable identifier; the unit that Citations point to.
_Avoid_: Snippet, fragment, node

**In-Scope Question**:
A question about general IT, HR, Onboarding or Payroll policy or procedure, whether or not the Knowledge Base covers it.
_Avoid_: Valid question, supported query

**Unanswered Question**:
An In-Scope Question the Knowledge Base can't answer; it leads to an Escalation Offer.
_Avoid_: Unknown query, fallback, low-confidence query

**Personal Request**:
An In-Scope request that needs an individual Employee's records or an action SmartDesk can't perform; answered with self-service guidance first, and an Escalation Offer if that doesn't resolve it.
_Avoid_: Account request, private query

**Sensitive Disclosure**:
An Employee describing harassment, discrimination, a whistleblowing concern, a sensitive health matter or a serious grievance; routed to Confidential Reporting Channels, never to a Ticket.
_Avoid_: Complaint, sensitive ticket, confidential request

**Confidential Reporting Channel**:
An official NovaTech route for Sensitive Disclosures (e.g. the Internal Committee, ethics line, HR business partner), as documented in the Knowledge Base.
_Avoid_: Hotline, private ticket

**Safety Emergency**:
A message indicating immediate risk to someone's safety; answered first with a fixed, pre-approved safety response.
_Avoid_: Crisis, urgent ticket

**Clarifying Question**:
The single question SmartDesk asks instead of guessing when it can't tell what an In-Scope Question refers to; it is never followed by an Escalation Offer.
_Avoid_: Follow-up question, disambiguation prompt

**Out-of-Scope Request**:
A request outside SmartDesk's job, answered with an explanation and a redirection, never an Escalation Offer.
_Avoid_: Off-topic query, invalid question

### Conversation

**Session**:
One conversation between an Employee and SmartDesk, from start until New Conversation or idle expiry; nothing carries over to the next Session.
_Avoid_: Chat, thread, context

### Tickets

**Ticket**:
A support request on the external ticketing platform, created by SmartDesk on an Employee's behalf or by the Support Team.
_Avoid_: Issue, case, incident, request

**Ticket Draft**:
The proposed Ticket (email, title, description, category, priority) shown to the Employee for confirmation, editing or cancellation before anything is created.
_Avoid_: Preview, ticket summary, pending ticket

**SmartDesk Reference**:
A unique identifier SmartDesk assigns to each Ticket creation attempt and stores on the Ticket, used to reconcile uncertain outcomes.
_Avoid_: Request ID, correlation ID, idempotency key

**Creation-Request Ledger**:
The persistent record of every Ticket creation attempt and its state, keyed by SmartDesk Reference, used to prevent duplicates and reconcile uncertain outcomes.
_Avoid_: Request log, outbox, idempotency table

**Escalation**:
Turning an Unresolved Request into a Ticket. It always requires the Employee's explicit confirmation of the Ticket Draft.
_Avoid_: Handoff, fallback

**Unresolved Request**:
An Employee's request SmartDesk couldn't fully resolve: an Unanswered Question, the unanswered part of a Partial Answer, a Personal Request whose self-service guidance is missing, or a request whose guidance didn't work. It keeps the Employee's own words and any troubleshooting they've already tried; plain confirmations such as "yes" are not part of it.
_Avoid_: Issue, open query, problem

**Escalation Offer**:
SmartDesk's offer to create a Ticket for an Unresolved Request. Accepting it only starts a Ticket Draft; it never creates a Ticket. An Out-of-Scope Request never gets one.
_Avoid_: Ticket prompt, auto-escalation

**Employee-Visible Update**:
A Support Team comment on a Ticket that is explicitly marked as intended for the Employee; the only kind of comment SmartDesk shows.
_Avoid_: Public comment, reply, note

**Ticket Status Check**:
Looking up the current state of an Employee's Tickets, and their Employee-Visible Updates, by the Employee's email.
_Avoid_: Ticket lookup, ticket query
