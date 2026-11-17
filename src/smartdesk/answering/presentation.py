"""Display wording and formatting for Knowledge Base answers (D-08, ADR-0003).

Everything here is deterministic. It guarantees that no model-written text reaches the Employee
without a Citation:

- uncovered parts are named only by quoting the Employee's own words (`quoted_part`);
- clarifying questions are built from retrieved passage metadata (`clarifying_question`);
- passage-label artifacts such as "(P1)" are removed from cited answers, while genuine terms
  that appear in the Knowledge Base itself, such as a priority "(P1)", are kept (`clean_answer`).
"""

import re
from collections.abc import Iterable, Sequence

from smartdesk.answering.models import AnswerStatus
from smartdesk.kb.chunking import Chunk

NO_INFORMATION = "I'm sorry, I don't have information about that in the NovaTech knowledge base."
NOT_RELIABLE = (
    "I'm sorry, I couldn't find a reliable answer to that in the NovaTech knowledge base."
)
# Added when an unsupported negative claim was removed, so that silence doesn't read as a refusal.
# It must stay true even if the check removed a correct claim, so it doesn't say the knowledge base
# is silent: only that silence isn't a no.
NOT_SPECIFIED = (
    "Where the knowledge base doesn't say, please don't take that as a no: "
    "the support team can confirm."
)
GENERIC_CLARIFYING_QUESTION = (
    "I'd like to help, but I'm not sure what you're asking about. "
    "Could you tell me a little more about what you need help with?"
)

# Wording for a part that isn't fully answered: (named, unnamed). `{part}` is the Employee's own
# words; the unnamed form is used when the part can't be verified as the Employee's words.
GAP_WORDING: dict[AnswerStatus, tuple[str, str]] = {
    "partially_answered": (
        'The knowledge base only partly covers "{part}".',
        "The knowledge base only partly covers this part of your question.",
    ),
    "unanswered": (
        'I couldn\'t find information in the NovaTech knowledge base about "{part}".',
        "Part of your question isn't covered by the NovaTech knowledge base.",
    ),
}

_CLARIFY = (
    "Your question could be about a few different topics in the NovaTech knowledge base: "
    "{options}. Which one do you mean?"
)
_MIN_PHRASE_CHARS = 4
_MAX_PHRASE_CHARS = 120


def _normalise(text: str) -> str:
    return " ".join(text.lower().split())


def quoted_part(part: str, message: str) -> str | None:
    """Return the Employee's own words for `part`, or `None` if `part` isn't a whole-word phrase
    from their message. Punctuation between words in the message (such as a comma) is allowed.
    """
    words = re.findall(r"\w+(?:['\u2019]\w+)*", part)  # \u2019: typographic apostrophe
    phrase = " ".join(words)
    if not words or not _MIN_PHRASE_CHARS <= len(phrase) <= _MAX_PHRASE_CHARS:
        return None
    pattern = r"(?<!\w)" + r"[\s,;:]+".join(re.escape(w) for w in words) + r"(?!\w)"
    match = re.search(pattern, message, re.IGNORECASE)
    return " ".join(match.group(0).split()) if match else None


def gap_sentence(status: AnswerStatus, part: str | None) -> str:
    named, unnamed = GAP_WORDING[status]
    return named.format(part=part) if part else unnamed


# A bracketed group containing only passage labels, optionally with "see" / "source(s)" /
# "passage(s)": "(P1)", "[p2, P3]", "(P1; P2)", "(P1-P2)", "(see P1)", "(sources: P1, P2)".
# Ranges may also use an en dash (\u2013) or em dash (\u2014), as models often write them.
_LABEL_GROUP = re.compile(
    r"\s*[\(\[]\s*(?:(?:see|sources?|passages?)\s*:?\s*)?"
    r"P\d+(?:\s*(?:,|;|and|&|-|\u2013|\u2014|to)\s*P\d+)*\s*[\)\]]",
    re.IGNORECASE,
)


def clean_answer(answer: str, passage_texts: Iterable[str]) -> str:
    """Remove passage-label artifacts, keeping any bracketed group that appears verbatim in the
    retrieved passages (a genuine Knowledge Base term, such as a priority "(P1)")."""
    genuine = {_normalise(m.group(0)) for t in passage_texts for m in _LABEL_GROUP.finditer(t)}

    def replace(match: re.Match[str]) -> str:
        return match.group(0) if _normalise(match.group(0)) in genuine else ""

    return re.sub(r"[ \t]+([.,;:!?])", r"\1", _LABEL_GROUP.sub(replace, answer)).strip()


def _option(chunk: Chunk) -> str:
    section = chunk.section_path[0] if chunk.section_path else ""
    if section == "FAQ":  # FAQ questions contain "?" and would read as extra questions
        section = ""
    label = f"{chunk.title} ({section})" if section else chunk.title
    return label.replace("?", "")


def clarifying_question(chunks: Sequence[Chunk]) -> str | None:
    """Build exactly one clarifying question from passage metadata, or `None` when the options
    don't amount to a real choice. Options from one document are an overview case, not a choice.
    """
    if len({c.document_id for c in chunks}) < 2:
        return None
    options = list(dict.fromkeys(_option(c) for c in chunks))
    options = [o for o in options if o]
    if len(options) < 2:
        return None
    listed = ", ".join(options[:-1]) + " or " + options[-1]
    return _CLARIFY.format(options=listed)
