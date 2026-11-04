# 33: [Stretch] Specialised IT and HR agents

**Priority:** Stretch · **Spec:** AC-M2 · **Decisions:** D-15, ADR-0006

**What to build:** Specialised IT and HR sub-agents plugged into the existing IT/HR domain boundaries, if the core is stable and the complexity is manageable.

**Blocked by:** 24, 25, 26, 27, 28, 29, 30, 31

**Status:** ready-for-agent

- [ ] Routing accuracy and every [IK] and [ENG] criterion are at least as good as before, measured on the Evaluation Set
- [ ] The confirmation gate and safety routing are unchanged
- [ ] Removed or disabled if reliability drops

## Comments

**2026-11-03, re-prioritised and implemented with ticket 18 (Owner approved the plan: bounded IT and HR agents, domain-aware RAG, mixed questions, feature flag). Awaiting Owner review; not closed.**
- `agents/`: `it_agent.py` (one triage call: how-to vs problem report, explicit ticket request, troubleshooting facts, priority signal, IT search wording; self-service from the IT guides first; missing-facts question on the offer; triage notes on any draft), `hr_agent.py` (one screening call: policy question / routine issue / sensitive disclosure / uncertain; HR answers; the confidential route), `mixed.py` (each agent answers its own sub-question; deterministic merge of text, Citations and Answer Coverage), `base.py` (domain-aware answering with one bounded retry, kept only if it answers), `safety.py`.
- Orchestrator: conditional edges classify → safety / confidential / screen / agents / respond; `active_domain` keeps follow-ups with the same agent. Retrieval *prefers* the agent's Category with up to two cross-domain chunks (D-21: no hard filters). Classifier adds `domain`, `sub_questions`, `sensitive`. Flag `SMARTDESK_AGENTS` (default on; the service defaults off, so existing tests run the single path).
- Unchanged: confirmation gate, ledger, Jira adapter (no diff); agents can only answer or start the existing draft flow.
- Behaviour baseline (18 live cases, real model and index, mock ticketing) before and after: mixed questions now answered from both domains (were partial), disclosures and safety handled (were out of scope), all other cases unchanged. Two regressions found and fixed during validation: a noisy classifier disclosure label on a routine salary issue (now screened by the HR Agent, AC-E5) and an agent-rewritten query that turned the "office parking" gap into a clarifying question (the classifier's query is searched first now).
- Validation: 418 tests pass (13 live skipped); Ruff, format and Pyright clean. New: `tests/test_agents.py` (36) and `tests/fixtures/kb-agents/`.
- Not yet done: the evaluation set to measure routing accuracy and "no regression" quantitatively (tickets 21–22), which this ticket's first checklist item needs.

**Review and docs (2026-11-04):** two-axis review done; the critical finding (an email reply skipping the classifier) is fixed in ticket 18. Architecture recorded in ADR-0008 (D-28), amending ADR-0006 §5–6 and ADR-0007 §4; GLOSSARY.md gains Specialist Agent, IT Agent, HR Agent, Triage Notes and Mixed Question. Still open: routing accuracy on the Evaluation Set (tickets 21–22).
