# 05: OpenAI provider and model access

**Priority:** P0 · **Spec:** AC-G2, AC-G10 · **Decisions:** D-12, D-19, VT-02

**What to build:** The real OpenAI adapter behind the LLM Provider interface, for structured chat output and embeddings, with bounded retries, an optional same-provider fallback model, explicit timeouts and token counting. Plus a check of which models the IK key can access, so the model IDs can be chosen.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Chat, fallback and embedding model IDs are configurable; none are hard-coded
- [ ] Structured output is validated; malformed output is retried once, then reported as a failure, and is never shown
- [ ] Transient failures retry with exponential backoff up to a configured limit, then use the fallback model if one is configured, then fail clearly
- [ ] Every call has an explicit timeout; token usage is recorded per call
- [ ] Contract tests with simulated failures cover retry, fallback and timeout behaviour without real credentials
- [ ] The model access check is run on demand, and the chosen model IDs are recorded in the decision log (OQ-29)
