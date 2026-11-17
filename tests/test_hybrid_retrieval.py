"""Hybrid retrieval: identifier-gated BM25, dense-anchored fusion, optional reranking, and the
confidence gate (ticket 32).

Key properties:
- a question without identifier terms gets exactly the dense result;
- fusion and reranking only choose which passages are used; the chosen passages come back in
  cosine order and keep their cosine scores, so the confidence threshold (ADR-0003) means the
  same thing in every mode;
- all phrasings of a question are searched together, and a reranker runs at most once.
"""

import json
import logging
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

import pytest

from smartdesk.answering.engine import AnswerEngine
from smartdesk.conversation import Turn
from smartdesk.kb.chunking import Chunk, ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder, ScriptedLLM
from smartdesk.observability.logging import LOGGER_NAME
from smartdesk.retrieval import index as index_module
from smartdesk.retrieval import sparse
from smartdesk.retrieval.index import (
    CROSS_DOMAIN_EXTRAS,
    Retriever,
    build_index,
    expectations_for,
    open_index,
)
from smartdesk.retrieval.rerank import LLMReranker
from smartdesk.retrieval.sparse import BM25Index, reciprocal_rank_fusion, tokens
from smartdesk.retrieval.vector_store import ScoredChunk, merge_by_cosine
from smartdesk.tools.eval_retrieval import Question, evaluate, summarise

FIXTURES = Path(__file__).parent / "fixtures" / "kb-agents"
IDENTIFIER_QUERY = "How do I connect to the VPN?"  # "VPN" is an identifier in the fixture KB
NATURAL_QUERY = "My laptop won't turn on"


def chunk(chunk_id: str, text: str, category: str = "IT") -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        document_id=chunk_id.split("#")[0],
        title="T",
        section_path=("S",),
        domain="IT Support" if category == "IT" else "HR Policies",
        category=category,  # type: ignore[arg-type]
        version="1.0",
        effective_date="2026-04-01",
        source_path="x.md",
        text=f"T > S\n{text}",
        content_hash="0",
    )


def open_fixture(tmp_path: Path, **options: object) -> Retriever:
    build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), "hashing", ChunkingConfig())
    expected = expectations_for(FIXTURES, "hashing", ChunkingConfig())
    return open_index(tmp_path / "index", HashingEmbedder(), expected, top_k=3, **options)  # type: ignore[arg-type]


@pytest.fixture
def retriever(tmp_path: Path) -> Iterator[Retriever]:
    opened = open_fixture(tmp_path)
    yield opened
    opened.close()


def events(caplog: pytest.LogCaptureFixture, name: str) -> list[dict[str, object]]:
    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == LOGGER_NAME]
    return [r for r in records if r["event"] == name]


def ids(hits: Iterable[ScoredChunk]) -> list[str]:
    return [h.chunk.chunk_id for h in hits]


def same(a: Sequence[ScoredChunk], b: Sequence[ScoredChunk]) -> bool:
    """The same Chunks in the same order with the same cosines (to float precision: batched
    and single embeddings can differ in the last digits)."""
    return ids(a) == ids(b) and all(
        x.score == pytest.approx(y.score) for x, y in zip(a, b, strict=True)
    )


# --- tokens, identifiers and fusion -------------------------------------------------------------


def test_tokens_keep_numbers_join_hyphenated_names_and_fold_plurals() -> None:
    assert tokens("Form 124, INR 30,000 and NovaTech-Guest leaves") == [
        "form",
        "124",
        "inr",
        "30000",
        "novatech",
        "guest",
        "novatechguest",
        "leave",
    ]


def test_identifiers_are_rare_names_numbers_and_acronyms_from_the_knowledge_base() -> None:
    common = [chunk(f"C#{i}", f"Common text {i} about NovaTech policies.") for i in range(6)]
    index = BM25Index(
        [
            chunk("A#1", "Use Form 124 to declare your investments."),
            chunk("A#2", "Visitors join NovaTech-Guest with a voucher."),
            chunk("A#3", "Install NovaConnect and enrol in Intune, then call ext. 2911."),
            chunk("A#4", "Raise a POSH complaint with the committee."),
            *common,  # "NovaTech" is in 8 Chunks: too common to identify anything
        ]
    )

    assert {"124", "novatechguest", "novaconnect", "intune", "2911", "posh"} <= index.identifiers
    assert "novatech" not in index.identifiers
    assert not {"declare", "voucher", "committee", "visitor"} & index.identifiers


def test_only_identifier_terms_reach_the_keyword_search() -> None:
    index = BM25Index([chunk("A#1", "Use Form 124 to declare your investments.")])

    assert "124" in index.identifier_terms("What is Form 124 for?")
    assert index.identifier_terms("How do I declare my investments?") == []


def test_bm25_ranks_the_chunk_with_the_exact_term_first_and_respects_categories() -> None:
    index = BM25Index(
        [
            chunk("A#1", "Tax declarations are made every April."),
            chunk("A#2", "Use Form 124 to declare your investments."),
            chunk("H#1", "Form 124 questions go to HR.", "HR"),
        ]
    )

    assert ids(ScoredChunk(c, 0) for c, _ in index.search("124", 3))[0] in {"A#2", "H#1"}
    assert [c.chunk_id for c, _ in index.search("124", 3, categories=["IT"])] == ["A#2"]


def test_weighted_rank_fusion() -> None:
    fused = reciprocal_rank_fusion([["a", "b"], ["b", "c"]], [1.0, 0.5])

    assert fused["a"] == pytest.approx(1 / (sparse.RRF_K + 1))
    assert fused["b"] == pytest.approx(1 / (sparse.RRF_K + 2) + 0.5 / (sparse.RRF_K + 1))
    assert max(fused, key=fused.__getitem__) == "b"


# --- the retriever -----------------------------------------------------------------------------


def test_a_question_without_identifiers_gets_exactly_the_dense_result(
    retriever: Retriever,
) -> None:
    dense = retriever.search(NATURAL_QUERY)

    hybrid = retriever.variant("hybrid").search(NATURAL_QUERY)

    assert same(hybrid, dense) and all(h.rank_score is None for h in hybrid)


def test_an_identifier_question_is_fused_but_keeps_cosines_in_cosine_order(
    retriever: Retriever,
) -> None:
    cosine = {
        h.chunk.chunk_id: h.score
        for h in retriever._store.search(
            HashingEmbedder().embed([IDENTIFIER_QUERY])[0], retriever.manifest.chunk_count
        )
    }

    hits = retriever.variant("hybrid").search(IDENTIFIER_QUERY)

    assert hits and all(h.rank_score is not None for h in hits)
    assert all(h.score == pytest.approx(cosine[h.chunk.chunk_id]) for h in hits)
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


def test_rank_passage_order_keeps_the_fused_order(retriever: Retriever) -> None:
    by_rank = retriever.variant("hybrid", passage_order="rank").search(IDENTIFIER_QUERY)

    assert [h.order for h in by_rank] == sorted((h.order for h in by_rank), reverse=True)
    assert sorted(ids(by_rank)) == sorted(ids(retriever.variant("hybrid").search(IDENTIFIER_QUERY)))


def test_keyword_matches_below_the_cosine_floor_are_not_added(tmp_path: Path) -> None:
    strict = open_fixture(tmp_path, keyword_floor=0.99)  # no passage is that similar
    try:
        dense = strict.search(IDENTIFIER_QUERY)
        hybrid = strict.variant("hybrid").search(IDENTIFIER_QUERY)
    finally:
        strict.close()

    assert ids(hybrid) == ids(dense)  # fused from the dense ranking alone


def test_keyword_matches_far_below_the_best_cosine_get_no_vote(
    retriever: Retriever, monkeypatch: pytest.MonkeyPatch
) -> None:
    dense = retriever.search(IDENTIFIER_QUERY)
    monkeypatch.setattr(index_module, "KEYWORD_COSINE_MARGIN", -1.0)  # nothing is close enough

    hits = retriever.variant("hybrid").search(IDENTIFIER_QUERY)

    assert ids(hits) == ids(dense)  # fused from the dense ranking alone


def test_hybrid_with_a_preference_keeps_the_category_and_at_most_two_others(
    retriever: Retriever,
) -> None:
    hits = retriever.variant("hybrid").search("VPN salary payday laptop", prefer=["IT"])

    others = [h for h in hits if h.chunk.category != "IT"]
    assert len([h for h in hits if h.chunk.category == "IT"]) == 3
    assert len(others) <= CROSS_DOMAIN_EXTRAS


def test_dense_search_of_several_phrasings_merges_by_best_cosine(retriever: Retriever) -> None:
    phrasings = ["How do I connect to the VPN?", "VPN client sign in"]

    merged = retriever.search_many(phrasings)

    assert same(merged, merge_by_cosine([retriever.search(p) for p in phrasings]))


def test_a_failing_keyword_search_falls_back_to_dense_and_is_logged(
    retriever: Retriever, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    def broken(*args: object, **kwargs: object) -> list[object]:
        raise RuntimeError("index corrupted")

    monkeypatch.setattr(BM25Index, "search", broken)

    hits = retriever.variant("hybrid").search(IDENTIFIER_QUERY)

    assert same(hits, retriever.search(IDENTIFIER_QUERY))
    [event] = events(caplog, "retrieval_fallback")
    assert event["component"] == "hybrid_search" and event["error_type"] == "RuntimeError"
    assert "VPN" not in json.dumps(event)  # never the query text


# --- reranking ----------------------------------------------------------------------------------


def scored(*chunk_ids: str) -> list[ScoredChunk]:
    return [
        ScoredChunk(chunk(i, f"text {i}"), score=0.5 + n / 100, rank_score=1.0 - n / 10)
        for n, i in enumerate(chunk_ids)
    ]


def test_the_reranker_reorders_repairs_bad_labels_and_keeps_cosines() -> None:
    hits = scored("a#1", "b#1", "c#1", "d#1")
    llm = ScriptedLLM([{"ranking": ["P3", "P1", "P3", "P9"]}])  # a repeat and an unknown label

    reranked = LLMReranker(llm).rerank("question", hits)

    assert ids(reranked) == ["c#1", "a#1", "b#1", "d#1"]
    assert {h.chunk.chunk_id: h.score for h in reranked} == {
        h.chunk.chunk_id: h.score for h in hits
    }
    assert "<passage id=" in llm.instructions[0]  # passages are wrapped as data


def test_the_reranker_runs_once_for_all_phrasings_and_returns_cosine_order(
    retriever: Retriever,
) -> None:
    llm = ScriptedLLM([{"ranking": ["P2", "P1"]}])

    hits = retriever.variant("dense", LLMReranker(llm)).search_many(
        ["How do I connect to the VPN?", "VPN client sign in"]
    )

    assert len(llm.calls) == 1  # once per question, not per phrasing
    assert len(hits) == 3
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


def test_a_failing_reranker_keeps_the_fused_choice(
    retriever: Retriever, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER_NAME)

    class Broken:
        def rerank(self, question: str, hits: Sequence[ScoredChunk]) -> list[ScoredChunk]:
            raise TimeoutError

    expected = ids(retriever.variant("hybrid").search(IDENTIFIER_QUERY))

    hits = retriever.variant("hybrid", Broken()).search(IDENTIFIER_QUERY)

    assert sorted(ids(hits)) == sorted(expected)
    assert events(caplog, "retrieval_fallback")[0]["component"] == "rerank"


# --- the confidence gate and the answer engine --------------------------------------------------


class FixedSearcher:
    def __init__(self, *results: list[ScoredChunk]) -> None:
        self._results = list(results)

    def search(self, query: str) -> list[ScoredChunk]:
        return self._results.pop(0) if len(self._results) > 1 else self._results[0]

    def close(self) -> None:
        pass


class MultiOnly(FixedSearcher):
    def __init__(self, hits: list[ScoredChunk]) -> None:
        super().__init__(hits)
        self.calls: list[list[str]] = []

    def search_many(
        self, queries: Sequence[str], prefer: Sequence[str] | None = None
    ) -> list[ScoredChunk]:
        self.calls.append(list(queries))
        return self._results[0]


def test_fused_scores_never_pass_the_gate_on_their_own() -> None:
    weak = [ScoredChunk(chunk("a#1", "text"), score=0.1, rank_score=0.9)]
    llm = ScriptedLLM([])

    result = AnswerEngine(llm, FixedSearcher(weak), min_score=0.35).answer(
        [Turn(role="employee", content="Is there parking?")]
    )

    assert result.outcome == "no_evidence" and llm.calls == []  # the model is never asked


def test_the_engine_searches_all_phrasings_together_when_it_can() -> None:
    searcher = MultiOnly([ScoredChunk(chunk("a#1", "text"), score=0.1)])

    AnswerEngine(ScriptedLLM([]), searcher, min_score=0.35).answer(
        [Turn(role="employee", content="question")], "rewritten question"
    )

    assert searcher.calls == [["question", "rewritten question"]]


def test_a_plain_searcher_is_merged_by_best_cosine() -> None:
    first = [ScoredChunk(chunk("a#1", "a"), 0.4), ScoredChunk(chunk("b#1", "b"), 0.7)]
    second = [ScoredChunk(chunk("a#1", "a"), 0.6)]
    engine = AnswerEngine(ScriptedLLM([]), FixedSearcher(first, second), min_score=0.35)

    merged = engine._retrieve(["question", "rewritten question"])

    assert [(h.chunk.chunk_id, h.score) for h in merged] == [("b#1", 0.7), ("a#1", 0.6)]


# --- the retrieval evaluation tool --------------------------------------------------------------


def test_the_evaluation_reports_ranks_hits_and_the_gate() -> None:
    questions = [
        Question("answerable", "Q1", "vpn", ("IT-01#a",)),
        Question("answerable", "Q2", "leave", ("HR-01#b",)),
        Question("gap", "G1", "parking", ()),
    ]

    def search(query: str, prefer: Sequence[str] | None) -> list[ScoredChunk]:
        ranked = {"vpn": ["IT-01#a"], "leave": ["X#1", "HR-01#b"], "parking": ["X#1"]}[query]
        return [ScoredChunk(chunk(i, i), score=0.5) for i in ranked]

    rows = evaluate(search, questions, min_score=0.6)
    summary = {(s["group"], s["scope"]): s for s in summarise(rows, k=5)}

    assert [r["rank"] for r in rows if r["scope"] == "global"] == [1, 2, None]
    assert summary[("answerable", "global")]["hit@1"] == 0.5
    assert summary[("answerable", "global")]["mrr@5"] == pytest.approx(0.75)
    assert summary[("answerable", "global")]["recall@5"] == 1.0
    assert summary[("gap", "global")]["gate_pass"] == 0.0
    assert ("gap", "preferred") not in summary  # gaps have no expected Category
