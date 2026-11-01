# 30: [P1] Automated Company Fact Sheet consistency checks

**Priority:** P1 · **Spec:** AC-H4 · **Decisions:** D-25

**What to build:** Ingestion flags any Knowledge Base value, name, contact or URL that disagrees with the Company Fact Sheet, so contradictions are caught automatically rather than only in manual review.

**Blocked by:** 23

**Status:** ready-for-agent

- [ ] Fact Sheet values are machine-readable for checking
- [ ] Ingestion reports mismatched numbers, names, contacts and URLs, with document and section
- [ ] The current approved Knowledge Base passes the check, or its findings are fixed
- [ ] Tests with a deliberately inconsistent fixture document
