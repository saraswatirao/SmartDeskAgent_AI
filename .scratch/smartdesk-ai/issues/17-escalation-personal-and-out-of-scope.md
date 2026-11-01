# 17: Escalation, Personal Requests and Out-of-Scope Requests

**Priority:** P0 · **Spec:** AC-B1, AC-B2, AC-B4, AC-B5, stories 13–14, 17–21 · **Decisions:** D-01, D-02, D-04, D-08

**What to build:** An Unanswered Question, or the unanswered part of a Partial Answer, ends with an offer to create a Ticket that leads into the existing draft and confirmation flow; nothing is created without confirmation. A Personal Request gets Knowledge Base self-service guidance first, and a Ticket offer only if no guidance exists, it didn't work, or the Employee asks. An Out-of-Scope Request gets a polite explanation and redirection with no Ticket offer. Greetings and small talk are handled naturally.

**Blocked by:** 16, 07

**Status:** ready-for-agent

- [ ] The Intent Classifier adds the Personal Request, Out-of-Scope Request and small-talk labels
- [ ] An Unanswered Question or a Partial Answer produces an Escalation offer; accepting it starts the Ticket Draft flow (tickets 06–07), with the draft pre-filled from the unresolved question
- [ ] A Personal Request gets self-service guidance with Citations when available; a Ticket offer only when guidance is missing or failed, or on request
- [ ] SmartDesk states that it can't access personal records or take actions on company systems
- [ ] An Out-of-Scope Request never gets a Ticket offer
- [ ] Scripted tests: gap question → offer → accept → draft; Personal Request with and without guidance; out-of-scope; greeting
