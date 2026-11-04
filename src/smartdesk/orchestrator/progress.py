"""Progress stages the UI can show while SmartDesk works (ticket 35, story 93).

A stage is reported only when the matching operation actually runs, through an optional
callback the Application Service passes in: the graph reports understanding, searching,
drafting and looking up; the confirmation gate itself reports creating and checking, so a
refused or stale Confirm never claims to create anything. Turns with nothing worth naming
(cancelling, declining) report no stage. The wording is fixed, Employee-friendly and the same
in every ticketing mode: no intent labels, coverage, prompts or internal names (AC-J4).
"""

import contextlib
from collections.abc import Callable

from smartdesk.drafting.models import Action
from smartdesk.routing.intents import Intent

Progress = Callable[[str], None]

UNDERSTANDING = "Understanding your message"
SEARCHING = "Searching the knowledge base and writing a cited answer"
DRAFTING = "Writing your ticket draft"
UPDATING = "Updating your ticket draft"
CREATING = "Creating your ticket"
CHECKING = "Checking whether your ticket was created"
LOOKING_UP = "Looking up your tickets"
IT_GUIDES = "Checking the IT support guides"  # the IT Agent's domain-aware search
HR_GUIDES = "Checking the HR, onboarding and payroll guides"  # the HR Agent's
CONFIDENTIAL = "Finding the right confidential contact"  # the HR Agent's confidential route
REPLYING = "Writing a reply"

# None: no stage of its own. Confirming and checking are reported by the gate when it acts;
# DRAFTING is only a candidate here: the graph reports it only when a draft will be written.
_BY_INTENT: dict[Intent, str | None] = {
    "knowledge_base_question": SEARCHING,
    "personal_request": SEARCHING,
    "ticket_request": DRAFTING,
    "email_provided": DRAFTING,
    "draft_edit": UPDATING,
    "draft_cancel": None,
    "draft_confirm": None,
    "status_check": LOOKING_UP,
    "safety_emergency": None,  # the fixed safety response is immediate
    "sensitive_disclosure": None,  # reported by the HR Agent as it acts
    "small_talk": REPLYING,
    "out_of_scope": REPLYING,
    "unclear": REPLYING,
}
_BY_ACTION: dict[str, str | None] = {
    "accept_offer": DRAFTING,
    "decline_offer": None,
    "edit_draft": UPDATING,
    "cancel_draft": None,
    "confirm_draft": None,
    "check_ticket": None,
    "check_my_tickets": LOOKING_UP,
    "view_ticket": LOOKING_UP,
    "more_tickets": LOOKING_UP,
}


def stage_for_intent(intent: Intent) -> str | None:
    return _BY_INTENT.get(intent, REPLYING)


def stage_for_action(action: Action) -> str | None:
    return _BY_ACTION.get(action.kind)


def report(progress: object, stage: str | None) -> None:
    """Call the UI's callback if there is one; a failing callback never breaks a turn."""
    if stage is not None and callable(progress):
        # A display problem in the UI must never affect the conversation.
        with contextlib.suppress(Exception):
            progress(stage)
