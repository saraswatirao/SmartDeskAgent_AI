# 05: OpenAI provider and model access

**Priority:** P0 · **Spec:** AC-G2, AC-G10 · **Decisions:** D-12, D-19, VT-02

**What to build:** The real OpenAI adapter behind the LLM Provider interface, for structured chat output and embeddings, with bounded retries, an optional same-provider fallback model, explicit timeouts and token counting. Plus a check of which models the IK key can access, so the model IDs can be chosen.

**Blocked by:** 01

**Status:** done (2026-11-01, approved by Owner)

- [x] Chat, fallback and embedding model IDs are configurable; none are hard-coded
- [x] Structured output is validated; malformed output is retried once, then reported as a failure, and is never shown
- [x] Transient failures retry with exponential backoff up to a configured limit, then use the fallback model if one is configured, then fail clearly
- [x] Every call has an explicit timeout; token usage is recorded per call
- [x] Contract tests with simulated failures cover retry, fallback and timeout behaviour without real credentials
- [x] The model access check is run on demand, and the chosen model IDs are recorded in the decision log (OQ-29)

## Comments

**2026-11-01, implemented.** `llm/provider.py` (interfaces + `ModelClient` seam), `llm/errors.py`, `llm/resilient.py` (retry with backoff, fallback chain, malformed-output retry, embeddings never switch models, per-attempt token logging), `llm/openai_client.py` (OpenAI adapter, SDK retries off, explicit timeouts, error classification), config for model IDs and the call policy, `tools/check_models.py` (on-demand access check; `--smoke` makes tiny real calls). 42 tests pass; Ruff, format and Pyright clean. Two-axis code review done; all 8 recommended fixes applied (`httpx2` declared, dependency direction, `Literal` types, no production asserts, one shared client builder, prompts out of the retry module, usage on malformed attempts, timeout and key-safety tests, honest model listing). Deferred to their tickets: estimated cost (31) and handling model failure in the Application Service (20).

**Pending:** the model access check needs the Owner's OpenAI key in the local `.env`; then record chosen model IDs (OQ-29).

**2026-11-01, model access verified.** The check found 9 models visible to the IK key. Smoke test passed: gpt-4o-mini structured output OK (1.5 s), gpt-4o structured output OK (0.7 s), text-embedding-3-small embeddings OK (1,536 dimensions, 2.6 s). Chosen IDs recorded in D-19 (OQ-29 closed). `.env` is git-ignored and was never read by tooling except to call OpenAI. Awaiting Owner approval to close.
