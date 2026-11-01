# 31: [P1] Full observability: log fields, cost, latency, opt-in tracing

**Priority:** P1 · **Spec:** AC-K2 (full field set), AC-K3, AC-K4 · **Decisions:** D-16

**What to build:** The Owner can debug and measure SmartDesk from structured per-turn logs with the full agreed field set, see token usage and estimated cost per request and per evaluation run, read a latency report (median, p95, per component), and optionally enable redacted tracing.

**Blocked by:** 23

**Status:** ready-for-agent

- [ ] Logs include session and request IDs, intent, Answer Coverage, retrieved passage IDs, per-component latency, tokens, error types, retry counts and Ticket-action outcomes with SmartDesk Reference, still excluding all privacy-protected data
- [ ] Estimated cost per request and per evaluation run
- [ ] Latency report against the soft targets, which are not enforced as CI gates
- [ ] Tracing is off by default, enabled only by explicit configuration, with redaction; the core works without it
