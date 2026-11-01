# 32: [Stretch] Hybrid search with reranking

**Priority:** Stretch · **Spec:** AC-M1 · **Decisions:** D-15, D-21, VT-03

**What to build:** Dense plus sparse retrieval with reranking, adopted only if the evaluation shows a measurable improvement over the dense-only baseline on the same Evaluation Set.

**Blocked by:** 24, 25, 26, 27, 28, 29, 30, 31

**Status:** ready-for-agent

- [ ] Qdrant local-mode support for the needed sparse-retrieval features is verified first
- [ ] Hybrid and dense-only results are compared on the same Evaluation Set, with sample sizes
- [ ] Kept only if it improves results; otherwise documented and disabled
- [ ] No [IK] or [ENG] acceptance criterion regresses
