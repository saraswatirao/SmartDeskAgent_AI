"""Finding and checking the Employee's email in their own words (D-11, AC-F1).

Done by code, never by the model. Any domain is accepted, because all Employee data is
fictional (ADR-0001); email is unverified, which is a documented capstone limitation.
"""

import re

from smartdesk.ticketing.models import normalise_email

_IN_TEXT = re.compile(r"(?<![\w.%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_VALID = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}")
MAX_EMAIL_CHARS = 254


def is_valid_email(email: str) -> bool:
    value = normalise_email(email)
    return len(value) <= MAX_EMAIL_CHARS and _VALID.fullmatch(value) is not None


# Words that can surround an email in a plain reply ("Sure, my email is jane@... thanks").
_FILLER = frozenset(
    {
        "a",
        "address",
        "am",
        "and",
        "at",
        "can",
        "correct",
        "e",
        "email",
        "go",
        "hello",
        "here",
        "hi",
        "i",
        "i'm",
        "id",
        "im",
        "is",
        "it",
        "it's",
        "its",
        "mail",
        "my",
        "new",
        "ok",
        "okay",
        "one",
        "or",
        "please",
        "sure",
        "thank",
        "thanks",
        "that",
        "the",
        "this",
        "to",
        "try",
        "use",
        "work",
        "yes",
        "you",
    }
)


def only_an_email(text: str) -> bool:
    """Whether `text` is just an email address, perhaps with a few filler words. Anything
    more is classified (and screened for Sensitive Disclosures) like any other message."""
    rest = _IN_TEXT.sub(" ", text).lower().replace("\N{RIGHT SINGLE QUOTATION MARK}", "'")
    return all(word in _FILLER for word in re.findall(r"[a-z']+", rest))


def emails_in(text: str) -> list[str]:
    """Distinct email addresses in `text`, normalised, in order of appearance."""
    found = (normalise_email(m.group(0).rstrip(".")) for m in _IN_TEXT.finditer(text))
    return list(dict.fromkeys(found))
