# ADR-0005: Sensitive HR disclosures go to confidential channels, never to Jira

- **Status:** Accepted (2026-10-31)
- **Decision log:** D-14
- **Related:** D-01, D-04, D-08, D-11, ADR-0001

## Context

The Knowledge Base includes HR policies such as anti-harassment and grievance procedures, so Employees will sometimes *disclose* sensitive matters (harassment, discrimination, whistleblowing, health conditions, serious grievances), not just ask about policy. SmartDesk's normal Escalation creates a Jira Ticket, and:

- Jira project contents are broadly readable by the support group. **Verified 2026-10-31:** on the Free plan, project permissions, roles and issue-level security are not configurable, and everyone with product access is a project admin ([Atlassian](https://confluence.atlassian.com/servicedeskcloud/project-permissions-roles-and-issue-level-security-in-free-plans-1097175961.html)).
- Even a "minimal" Ticket reveals that a named Employee raised something sensitive.
- NovaTech is India-based; sexual-harassment complaints belong with the Internal Committee under the POSH Act, not a general help desk.

## Decision

1. **Policy questions** about sensitive topics (e.g. "What is the anti-harassment policy?", "How do I report a concern confidentially?") are answered normally from the Knowledge Base with Citations.
2. **Sensitive Disclosures** (harassment, discrimination, whistleblowing, sensitive health-related disclosures, serious grievances): SmartDesk collects no further details, creates **no ordinary Jira Ticket**, and gives the appropriate **Confidential Reporting Channels** from the approved Knowledge Base.
3. **Routine HR issues** (payroll discrepancies, leave questions, benefits requests) are *not* automatically treated as confidential and follow the regular Ticket workflow.
4. **Confidentiality:** sensitive disclosures are not repeated in, or included in, Ticket Drafts, logs or support summaries. SmartDesk promises no anonymity or confidentiality beyond what the documented channel actually provides.
5. **Safety Emergencies:** SmartDesk gives a short, **pre-approved safety response** directing the Employee to immediate help. It does **not** depend on successful retrieval. Jurisdiction-specific contact details are verified before use.
6. **Uncertain classification:** when there is a reasonable possibility of a Sensitive Disclosure, prefer the confidential route over a broadly accessible Jira Ticket.
7. **Production extension:** a dedicated secure HR intake (restricted case-management system) is documented as a future option, not part of the capstone scope.

## Amendment (2026-11-04): when the classifier and the HR screen disagree

**Problem.** Decisions 3 and 6 pull in opposite directions when the signals disagree.

- **Decision 6 (prefer the confidential route)** argues for sending every flagged message there.
- **Decision 3 (routine HR issues aren't confidential)** argues against it. Live testing showed the classifier sometimes labels "My salary was short this month" a disclosure. Sending that to the confidential route would deny a routine payroll problem its Ticket.

**How it's settled.** These rules apply in order (implemented with the HR Agent, ADR-0008):

1. **What gets screened.** A message the classifier labels a disclosure, marks as possibly sensitive, or that contains sensitive words is screened by the HR Agent.
2. **Screen says disclosure or uncertain:** the confidential route.
3. **The classifier's disclosure label plus sensitive words in the message:** the confidential route, whatever the screen says.
4. **The label and the screen disagree, with no sensitive words:** the HR Agent takes one second look and is told about the disagreement. If that look says disclosure or uncertain, the message takes the confidential route.
5. **Cleared twice:** the message continues as the routine issue or policy question it is, with the normal Escalation Offer.
6. **Replying to SmartDesk's email question.** Only a reply that is just the email skips classification. A reply with anything more is classified and screened like any other message.

**Trade-off accepted.**
- A routine HR issue reaches the normal Ticket path only if the HR Agent clears it **twice**.
- An indirect disclosure with no sensitive words is missed only if the classifier, the first screen and the second look **all** miss it.
- The cost is one extra model call, only on disagreement.
- These cases are tested with scripted model outputs. The Evaluation Set must measure them on real model behaviour (ticket 21).

## Consequences

- Confidentiality is protected by design rather than by Jira permissions.
- The Employee gets no SmartDesk-tracked record for a Sensitive Disclosure; the official channel provides that.
- **Deliberate exception to strict grounding (D-08):** the safety response is fixed, pre-approved text maintained alongside the Company Fact Sheet, not generated from retrieval. It must be reviewed and its contact details verified.
- The Evaluation Set must include scenarios that separate general policy questions, routine HR issues, Sensitive Disclosures and Safety Emergencies.
- Graders may see "no Ticket" for these cases; the README and demo explain why.

## Alternatives considered

- **Minimal Ticket in a restricted Jira project:** depends on unverified Free-plan permissions and still leaks that a report exists.
- **"Please contact me" Ticket in the normal project:** looks safe but leaks the same information to a broader audience.
- **Dedicated secure intake:** the right production answer; out of capstone scope.
