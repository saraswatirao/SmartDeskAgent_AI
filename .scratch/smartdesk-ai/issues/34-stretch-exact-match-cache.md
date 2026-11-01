# 34: [Stretch] Exact-match answer cache

**Priority:** Stretch · **Spec:** AC-M3 · **Decisions:** D-15

**What to build:** Repeated identical Knowledge Base questions are answered from an exact-match cache, if it offers a clear benefit for minimal effort.

**Blocked by:** 24, 25, 26, 27, 28, 29, 30, 31

**Status:** ready-for-agent

- [ ] Keyed by normalised question plus KB version; invalidated on re-index
- [ ] Never applies to Personal Requests, Ticket flows, Ticket Status Checks, Sensitive Disclosures or Safety Emergencies
- [ ] Measured benefit reported; dropped if there isn't one
