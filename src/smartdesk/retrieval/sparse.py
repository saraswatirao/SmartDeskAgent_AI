"""Keyword (BM25) retrieval and rank fusion for hybrid search (ticket 32, ADR-0007 §6).

Dense embeddings handle meaning well but can rank exact NovaTech identifiers ("Form 124",
"ext. 2911", "NovaConnect", "Tele-MANAS") below paraphrases. Keyword search is the opposite:
weak on natural questions, strong on identifiers. So keywords get a vote only for
**identifier terms**: terms the Knowledge Base itself writes as an identifier (a number, a
CamelCase or hyphenated name, an acronym, or a capitalised name mid-sentence) and that appear in
only a few Chunks (`MAX_IDENTIFIER_CHUNKS`). A question with no identifier term is searched by
dense retrieval alone. Tuned on the tuning set only (`evaluation/retrieval-set.yaml`).

The BM25 index is built in memory when the retrieval index opens, from the Chunks stored in
it, so it always matches the verified index and needs no re-indexing or schema change.

Reciprocal Rank Fusion (RRF) combines rankings by position only: a Chunk's fused score is the
weighted sum of 1 / (RRF_K + rank) over the rankings it appears in. Fused scores only order
results. They are never cosine similarities, so they must not be compared with the confidence
threshold (ADR-0003): callers keep each Chunk's cosine score for that.
"""

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence

from smartdesk.kb.chunking import Chunk

K1 = 1.2  # term-frequency saturation
B = 0.75  # document-length normalisation
RRF_K = 60  # the usual RRF constant: damps the advantage of the very first ranks
MAX_IDENTIFIER_CHUNKS = 5  # an identifier names something specific, so it's rare in the KB

_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_THOUSANDS = re.compile(r"(\d),(\d{3})")
# How the Knowledge Base writes identifiers: hyphenated names (NovaTech-Guest, Tele-MANAS),
# anything with a digit (Form 124, 12BB, 2911), CamelCase (NovaConnect), acronyms (POSH, WFH),
# and capitalised names in the middle of a sentence (Intune, Speak Up).
_IDENTIFIER = re.compile(
    r"\b(?:[A-Z]\w*-[A-Z]\w*|[A-Za-z]*\d[\w.-]*|[A-Z][a-z]+(?:[A-Z][a-z]*)+|[A-Z]{2,}[a-z]?)\b"
)
_MID_SENTENCE_NAME = re.compile(r"(?<=[a-z,;:] )[A-Z][A-Za-z]+(?:-[A-Z][A-Za-z]+)*")
_STOP_WORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from",
        "how", "i", "if", "in", "is", "it", "its", "me", "my", "of", "on", "or", "our",
        "should", "so", "that", "the", "their", "there", "this", "to", "was", "what", "when",
        "where", "which", "who", "why", "will", "with", "you", "your",
    }
)  # fmt: skip


def tokens(text: str) -> list[str]:
    """Lower-case words and numbers without common stop words. "30,000" becomes "30000", and a
    hyphenated name gives its parts plus the joined form ("novatech", "guest",
    "novatechguest"), so "NovaTech-Guest" matches as one identifier."""
    words = _WORD.findall(_THOUSANDS.sub(r"\1\2", text.lower()))
    found: list[str] = []
    for word in words:
        parts = [p for p in word.split("-") if p]
        found.extend(_stem(p) for p in parts if p not in _STOP_WORDS and len(p) > 1)
        if len(parts) > 1:
            found.append("".join(parts))
    return found


def _stem(token: str) -> str:
    """A light plural fold ("leaves" -> "leave", "options" -> "option"), nothing more."""
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _body(chunk: Chunk) -> str:
    """The Chunk text without its "Title > Section" context header."""
    return chunk.text.split("\n", 1)[1] if "\n" in chunk.text else chunk.text


class BM25Index:
    """Okapi BM25 over Chunk texts (title, section path and body), plus the Knowledge Base's
    identifier terms."""

    def __init__(self, chunks: Iterable[Chunk]) -> None:
        self._chunks = list(chunks)
        self._terms = [Counter(tokens(c.text)) for c in self._chunks]
        lengths = [sum(t.values()) for t in self._terms]
        self._lengths = lengths
        self._average = sum(lengths) / len(lengths) if lengths else 0.0
        frequency = Counter(term for terms in self._terms for term in terms)
        total = len(self._chunks)
        self._idf = {
            term: math.log(1 + (total - count + 0.5) / (count + 0.5))
            for term, count in frequency.items()
        }
        self.identifiers = self._identifiers(frequency)

    def _identifiers(self, frequency: Counter[str]) -> frozenset[str]:
        found: set[str] = set()
        for chunk in self._chunks:
            body = _body(chunk)
            for name in _IDENTIFIER.findall(body) + _MID_SENTENCE_NAME.findall(body):
                for term in tokens(name):
                    meaningful = not term.isdigit() or len(term) >= 3  # "124", not "2"
                    if meaningful and frequency[term] <= MAX_IDENTIFIER_CHUNKS:
                        found.add(term)
        return frozenset(found)

    def __len__(self) -> int:
        return len(self._chunks)

    def identifier_terms(self, query: str) -> list[str]:
        """The query's identifier terms, in order; empty for an ordinary question."""
        return [t for t in dict.fromkeys(tokens(query)) if t in self.identifiers]

    def search(
        self, query: str, limit: int, categories: Sequence[str] | None = None
    ) -> list[tuple[Chunk, float]]:
        """The best `limit` Chunks with a positive BM25 score, optionally of these Categories."""
        query_terms = set(tokens(query))
        scored: list[tuple[Chunk, float]] = []
        for chunk, terms, length in zip(self._chunks, self._terms, self._lengths, strict=True):
            if categories and chunk.category not in categories:
                continue
            score = 0.0
            for term in query_terms:
                tf = terms.get(term, 0)
                if tf:
                    norm = K1 * (1 - B + B * length / self._average)
                    score += self._idf[term] * tf * (K1 + 1) / (tf + norm)
            if score > 0:
                scored.append((chunk, score))
        scored.sort(key=lambda item: (-item[1], item[0].chunk_id))
        return scored[:limit]


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]], weights: Sequence[float] | None = None
) -> dict[str, float]:
    """Fused scores by Chunk ID: the weighted sum of 1 / (RRF_K + rank) over every ranking."""
    weights = weights if weights is not None else [1.0] * len(rankings)
    fused: dict[str, float] = {}
    for ranking, weight in zip(rankings, weights, strict=True):
        for rank, chunk_id in enumerate(ranking, start=1):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + weight / (RRF_K + rank)
    return fused
