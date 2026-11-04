"""Safety Emergencies and sensitive-message handling (ticket 18, ADR-0005, D-14).

- `is_safety_emergency`: a deterministic pre-screen that runs before any model call, so the
  fixed safety response is shown even if the model or retrieval fails (AC-E3). The classifier's
  "safety_emergency" label is a second route to the same response.
- `SAFETY_RESPONSE`: the approved text from `knowledge-base/reference/safety-emergency-response.md`
  (REF-SAFETY-RESPONSE), word for word; a test keeps the two identical.
- `has_sensitive_terms`: words that make a Sensitive Disclosure possible. They never decide on
  their own ("What is the anti-harassment policy?" is a normal question): they only send the
  message to the HR Agent's screen.
- `withhold`: replaces Sensitive Disclosure messages in the conversation every responder sees,
  so they can't reach a Ticket Draft or a later answer (AC-E4). The list keeps its length, so
  turn positions (such as when SmartDesk asked for the email) stay valid.
"""

import re
from collections.abc import Collection, Sequence

from smartdesk.conversation import Turn
from smartdesk.routing.intents import Intent
from smartdesk.routing.responders import SessionChanges, TurnOutcome

SAFETY_RESPONSE = (
    "**If you or someone else is in immediate danger, please call 112 now.** 112 is India's "
    "national emergency number for police, fire and medical help.\n\n"
    "If you're struggling and want to talk to someone, **Tele-MANAS** offers free mental-health "
    "support 24x7. Call **14416**.\n\n"
    "You can also reach **NovaCare EAP** for free counselling at novacare.novatech.example.\n\n"
    "I'm an automated help desk assistant. I can't contact anyone on your behalf or send help, "
    "but you don't have to deal with this alone."
)

WITHHELD = "[A sensitive message was withheld here.]"

# Immediate risk to someone's safety. Narrow on purpose: phrases, not single words such as
# "fire" or "kill" ("kill the process"), so ordinary IT and HR questions never match.
_EMERGENCY = re.compile(
    r"\b("
    r"(hurt|harm|kill|cut)(ing)? (myself|herself|himself|themselves)"
    r"|suicid\w*|self[- ]harm\w*|end (my|his|her|their) (own )?life|take my (own )?life"
    r"|(want|wants|going) to die|don'?t want to (live|be alive)"
    r"|in (immediate )?danger|being attacked|attacking (me|us|him|her)"
    r"|threaten\w* to (kill|hurt|attack)|(has|with) a (gun|knife|weapon)"
    r"|heart attack|not breathing|can'?t breathe|unconscious|overdos\w*|bleeding (badly|heavily)"
    r"|on fire|there'?s a fire|building is burning"
    r")\b",
    re.IGNORECASE,
)

_SENSITIVE = re.compile(
    r"\b("
    r"harass\w*|discriminat\w*|bull(y|ies|ied|ying)|assault\w*|abus(e|ed|ive|ing)"
    r"|retaliat\w*|victimi[sz]\w*|whistle[- ]?blow\w*|intimidat\w*|threaten\w*|stalk\w*"
    r"|grop\w*|molest\w*|sexual\w*|sexis[mt]|racis[mt]|slur\w*|hostile|unsafe"
    r"|inappropriate(ly)?|uncomfortable|grievance|posh|misconduct|exploit\w*"
    r")\b",
    re.IGNORECASE,
)


def is_safety_emergency(message: str) -> bool:
    return bool(_EMERGENCY.search(message))


def has_sensitive_terms(message: str) -> bool:
    return bool(_SENSITIVE.search(message))


def withhold(turns: Sequence[Turn], sensitive: Collection[int]) -> list[Turn]:
    """The conversation with Sensitive Disclosure messages replaced by a neutral marker."""
    return [
        Turn(role=t.role, content=WITHHELD) if i in sensitive else t for i, t in enumerate(turns)
    ]


def safety_outcome(intent: Intent = "safety_emergency") -> TurnOutcome:
    """The fixed safety response, and nothing else in the same reply. The message is withheld
    from later turns: it may describe a sensitive health matter."""
    return TurnOutcome(
        Turn(role="assistant", content=SAFETY_RESPONSE),
        intent,
        ticket_action="safety_response",
        changes=SessionChanges(mark_sensitive=True),
        agent="safety",
    )
