"""Removing negative policy claims the cited passages don't support (ADR-0003, 2026-11-05).

A Knowledge Base that doesn't mention something hasn't banned it. "Not specified" and "not allowed"
are different answers, and a Citation that was really retrieved doesn't show the difference. So a
clause saying something isn't allowed, covered or available has to find support in the passages the
answer cites: a sentence that states a limit and shares the claim's key words. A scope note ("does
not cover sabbaticals") never counts, because it says the document is silent, not that the answer
is no.

This is a deterministic safety net behind the answer prompt's rule, not proof of grounding. It looks
for shared words, so it can miss a claim that reuses a passage's vocabulary, it doesn't see a limit
stated without a negation ("only managers can do this"), and it can remove a correct claim worded
very differently from its passage. Removing is the safe direction: the Employee gets the rest of the
answer, is told what isn't covered, and is offered a Ticket.
"""

import math
import re
from collections.abc import Sequence

# "no later than" and "not only" state a limit or an addition, not that something is refused.
_NEGATION = re.compile(
    r"\b(?:not(?!\s+(?:only|later|more|less|earlier|fewer)\b)|never|cannot|none|"
    r"no(?!\s+(?:later|more|less|earlier|fewer)\b)|prohibited|forbidden|banned|ineligible|"
    r"disallowed|unavailable|\w+n't)\b",
    re.IGNORECASE,
)
# A sentence states a limit if it negates or restricts something.
_LIMIT = re.compile(
    r"\b(?:not|never|cannot|no|none|without|prohibited|forbidden|banned|ineligible|disallowed|"
    r"unavailable|\w+n't|only|limited|limit|at most|up to|must|required|requires?|needs?|"
    r"exceptional|before|within|lapses?|lapsed|except|unless|maximum|capped|after|replaces?|"
    r"replaced)\b",
    re.IGNORECASE,
)
# The passage is silent on it: this says nothing about whether it's allowed.
_SCOPE_NOTE = re.compile(
    r"\b(?:does|do)\s+not\s+(?:cover|set out)\b|\b(?:doesn't|don't)\s+cover\b", re.IGNORECASE
)
# The answer says the material is silent, which is the honest form of "I don't know". "Policy" isn't
# a subject here: "the policy doesn't allow it" is a claim, and so is "doesn't cover" unless a
# passage says so (`_SCOPE_NOTE`).
_SAYS_SILENT = re.compile(
    r"\b(?:passages?|knowledge base|documents?|pages?|guides?|information|materials?)\b"
    r"[^.?!]*(?:\bnot|n't)\s+(?:\w+\s+)?(?:mention|cover|specify|state|say|address|detail)"
    r"|(?:\bnot|n't)\s+(?:specified|mentioned|stated|detailed|specify|mention|say)\b"
    r"|\bnot\s+covered\s+(?:by|in)\s+(?:the\s+)?(?:knowledge base|passages?|documents?)\b"
    r"|\bno information\b|\bnot sure\b|n't\s+(?:find|have)\s+(?:any\s+)?(?:information|details)\b",
    re.IGNORECASE,
)
_CONDITIONAL = re.compile(r"\b(?:if|when|whenever|unless|whether|in case)\b[^,;:]*$", re.IGNORECASE)
_LEADING_NO = re.compile(r"^\W*no\b\s*[,:;.!-]", re.IGNORECASE)
# An FAQ answer opening with a refusal: "No. ...", or "Not one of your last 10 passwords."
_ANSWERS_NO = re.compile(r"^(?:no\b\s*[.,]|not\b)", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_CLAUSE_END = re.compile(r"[,;:()]|\b(?:and|but|because|so|although|however|unless)\b")
_WORD = re.compile(r"[a-z0-9]+")
_MAX_KEYS = 4
# Words that say a claim is negative, or that any sentence could share, so they identify nothing.
_GENERIC = frozenset(
    """a about after all allowed also am an and any anything are as at available be been before
    being but by can claim claims could did do does eligible entitled every everyone for from get
    gets getting going had has have he her here his how i if in into is it its itself just like may
    me might more most must my need needed needs now of on one only or other our out own part
    permitted please possible provide provided really receive received anymore longer require
    required she should so some someone something such take taken than that the their them then
    there these they this those to too under up us use used using very was we were what when where
    which while who why will with would yes yet you your novatech employee employees staff company
    policy therefore thus hence however note""".split()  # noqa: SIM905  (a word list reads better than 150 quoted strings)
)
_APOSTROPHES = str.maketrans({0x2019: "'", "*": None})  # typographic apostrophe


def _normalise(text: str) -> str:
    return text.translate(_APOSTROPHES)


def _stem(word: str) -> str:
    return (word[:-1] if len(word) > 3 and word.endswith("s") else word)[:4]


def _keys(text: str) -> list[str]:
    """The stems of a text's identifying words. Negations are removed first: "no" and the "don" of
    "don't" say a claim is negative, not what it is about."""
    plain = _NEGATION.sub(" ", _normalise(text).lower())
    words = [w for w in _WORD.findall(plain) if w not in _GENERIC and len(w) > 1]
    return list(dict.fromkeys(_stem(w) for w in words))


def _sentences(text: str) -> list[str]:
    return [
        part.strip(" -|\t")
        for line in _normalise(text).splitlines()
        for part in _SENTENCE.split(line)
        if part.strip(" -|\t")
    ]


def _matches(keys: Sequence[str], line: str, subject: Sequence[str] = ()) -> bool:
    """The line has the claim's main word, two thirds of its words and something of its subject, so
    sharing only the subject ("earned leave") doesn't support a claim about something else
    ("encash"), and a shared common word ("claim") doesn't support a claim about something else
    ("flights")."""
    stems = set(_keys(line))
    if keys[0] not in stems or len(stems.intersection(keys)) < math.ceil(len(keys) * 2 / 3):
        return False
    return not subject or bool(stems.intersection(subject))


def _evidence(passages: Sequence[str]) -> list[str]:
    """Every sentence stating a limit. Scope notes never count. A passage that answers a question
    with a refusal, as FAQ entries do, also counts as a whole, because the refusal applies to the
    question: "Can I reuse an old password? Not one of your last 10 passwords."."""
    found: list[str] = []
    for passage in passages:
        sentences = [s for s in _sentences(passage) if not _SCOPE_NOTE.search(s)]
        found += [s for s in sentences if _LIMIT.search(s)]
        if any(_ANSWERS_NO.match(s) for s in sentences):
            found.append(" ".join(sentences))
    return found


def _scope_notes(passages: Sequence[str]) -> list[str]:
    return [s for p in passages for s in _sentences(p) if _SCOPE_NOTE.search(s)]


def _clause_around(sentence: str, start: int, end: int) -> tuple[str, str]:
    """The text from the clause's start up to the negation, and from there to the clause's end."""
    before = sentence[:start]
    openers = list(_CLAUSE_END.finditer(before))
    opening = openers[-1].end() if openers else 0
    rest = sentence[end:]
    closing = _CLAUSE_END.search(rest)
    return sentence[opening:end], rest[: closing.start()] if closing else rest


def _clause_unsupported(
    sentence: str, match: re.Match[str], passages: Sequence[str], question: str
) -> bool:
    if _CONDITIONAL.search(sentence[: match.start()]):
        return False  # "if you can't complete the reset, ..." isn't a claim that you can't
    head, tail = _clause_around(sentence, match.start(), match.end())
    clause = head + tail
    if _SAYS_SILENT.search(clause):
        return False
    claim = _keys(tail)[:_MAX_KEYS]
    # Only the negated clause's own subject: "Therefore, you do not need X" is about X, not about
    # "therefore" (a false removal seen in live runs, 2026-11-05).
    subject = _keys(head)[-_MAX_KEYS:]
    if not claim:  # "parking is not available": what's negated comes before the negation
        claim, subject = list(reversed(subject)), []
    if not claim:  # "that isn't allowed": only the question says what's negated
        return bool(question) and _no_support_for_question(passages, question)
    if _SCOPE_NOTE.search(clause) and any(_matches(claim, s) for s in _scope_notes(passages)):
        return False  # repeats a passage's own scope note: "it does not cover X"
    return not any(_matches(claim, s, subject) for s in _evidence(passages))


def _no_support_for_question(passages: Sequence[str], question: str) -> bool:
    keys = _keys(question)[:_MAX_KEYS]
    return bool(keys) and not any(_matches(keys, s) for s in _evidence(passages))


def is_unsupported(sentence: str, passages: Sequence[str], question: str = "") -> bool:
    """Whether this sentence makes a negative claim that these passages don't support. `question`
    is the Employee's words for this part, the only clue to what a bare "No" refers to."""
    sentence = _normalise(sentence)
    negations = list(_NEGATION.finditer(sentence))
    if not negations:
        return False
    if _LEADING_NO.match(sentence):
        rest = sentence[_LEADING_NO.match(sentence).end() :]  # type: ignore[union-attr]
        if _SAYS_SILENT.search(rest):
            return True  # "No, the passages don't mention it" still says no
        if not rest.strip():
            return bool(question) and _no_support_for_question(passages, question)
        negations = negations[1:] or negations
    return any(_clause_unsupported(sentence, m, passages, question) for m in negations)


def remove_unsupported(answer: str, passages: Sequence[str], question: str = "") -> tuple[str, int]:
    """The answer without its unsupported negative claims, and how many sentences were removed. A
    bare "No." stays if another sentence kept from this answer states a supported limit, since that
    sentence is what it refers to."""
    split = [_SENTENCE.split(line) for line in answer.splitlines()]
    has_supported_limit = any(
        _NEGATION.search(_normalise(s))
        and not _LEADING_NO.fullmatch(_normalise(s).strip())
        and not _bare(s)
        and not is_unsupported(s, passages, question)
        and not _SAYS_SILENT.search(_normalise(s))
        for line in split
        for s in line
    )
    removed = 0
    lines: list[str] = []
    for line, sentences in zip(answer.splitlines(), split, strict=True):
        kept = []
        for sentence in sentences:
            if _bare(sentence) and has_supported_limit:
                kept.append(sentence)
            elif is_unsupported(sentence, passages, question):
                removed += 1
            else:
                kept.append(sentence)
        if kept or not line.strip():
            lines.append(" ".join(kept))
    return "\n".join(lines).strip(), removed


def _bare(sentence: str) -> bool:
    return re.fullmatch(r"\W*no\W*", _normalise(sentence), re.IGNORECASE) is not None
