"""Progress stages for the UI (ticket 35, story 93), at the Application Service seam.

Stages are reported only when the matching operation actually starts, with fixed wording; no
intent labels or internals (AC-J4). Without a callback nothing changes.
"""

import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from smartdesk.answering.engine import AnswerEngine
from smartdesk.app.service import ApplicationService
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.fake import HashingEmbedder, ScriptedLLM
from smartdesk.orchestrator import progress as stages
from smartdesk.retrieval.index import Retriever, build_index, expectations_for, open_index
from smartdesk.ticketing.mock import InMemoryTicketing

FIXTURES = Path(__file__).parent / "fixtures" / "kb"
JANE = "jane.doe@novatech.example"
GAP = "printer toner cartridge jammed"


def intent(name: str, topic: str = "none") -> dict[str, object]:
    return {
        "intent": name,
        "search_query": "",
        "ticket_topic": topic,
        "domain": "none",
        "sub_questions": [],
        "sensitive": False,
    }


@pytest.fixture
def retriever(tmp_path: Path) -> Iterator[Retriever]:
    build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), "hashing", ChunkingConfig())
    expected = expectations_for(FIXTURES, "hashing", ChunkingConfig())
    opened = open_index(tmp_path / "index", HashingEmbedder(), expected, top_k=5)
    yield opened
    opened.close()


def service(retriever: Retriever, *outputs: object) -> ApplicationService:
    llm = ScriptedLLM(list(outputs))  # type: ignore[arg-type]
    return ApplicationService(
        llm=llm,
        answers=AnswerEngine(llm, retriever, min_score=0.2),
        ticketing=InMemoryTicketing(),
    )


def proposal() -> dict[str, object]:
    return {
        "title": "Printer toner jammed",
        "description": "The employee's printer toner cartridge is jammed.",
        "category": "IT",
        "category_uncertain": False,
        "needs_detail": False,
    }


def test_a_knowledge_base_question_reports_understanding_then_searching(
    retriever: Retriever,
) -> None:
    svc = service(retriever, intent("knowledge_base_question"))
    sid = svc.start_session()
    seen: list[str] = []

    with svc.reporting_progress(seen.append):
        svc.send_message(sid, GAP)

    assert seen == [stages.UNDERSTANDING, stages.SEARCHING]


def test_each_button_reports_the_operation_it_starts(retriever: Retriever) -> None:
    svc = service(retriever, intent("knowledge_base_question"), proposal())
    sid = svc.start_session()
    svc.send_message(sid, GAP)
    seen: list[str] = []

    with svc.reporting_progress(seen.append):
        svc.accept_offer(sid)  # no email yet: SmartDesk only asks for it, so no stage
        svc.send_message(sid, JANE)  # the direct reply to the email question: no classifier
        draft = svc.session_view(sid).draft
        assert draft is not None
        svc.confirm_draft(sid, draft.draft_id, draft.version)  # reported by the gate itself
        svc.check_my_tickets(sid)

    assert seen == [stages.DRAFTING, stages.CREATING, stages.LOOKING_UP]


def test_a_refused_confirm_or_a_cancel_never_claims_work_that_did_not_run(
    retriever: Retriever,
) -> None:
    svc = service(retriever, intent("knowledge_base_question"), proposal())
    sid = svc.start_session()
    svc.send_message(sid, GAP)
    svc.accept_offer(sid)
    svc.send_message(sid, JANE)
    draft = svc.session_view(sid).draft
    assert draft is not None
    svc.edit_draft(sid, draft.draft_id, draft.version, priority="High")  # now version 2
    seen: list[str] = []

    with svc.reporting_progress(seen.append):
        svc.confirm_draft(sid, draft.draft_id, draft.version)  # version 1: stale, refused
        svc.cancel_draft(sid, draft.draft_id, draft.version + 1)

    assert stages.CREATING not in seen and stages.DRAFTING not in seen
    assert seen == []


def test_without_a_callback_nothing_changes_and_a_failing_callback_never_breaks_a_turn(
    retriever: Retriever,
) -> None:
    svc = service(retriever, intent("knowledge_base_question"), intent("knowledge_base_question"))
    sid = svc.start_session()
    assert svc.send_message(sid, GAP).text  # no callback at all

    def broken(stage: str) -> None:
        raise RuntimeError("the UI widget went away")

    with svc.reporting_progress(broken):
        reply = svc.send_message(sid, GAP)

    assert "knowledge base" in reply.text


def test_callbacks_are_kept_apart_between_concurrent_sessions(retriever: Retriever) -> None:
    class Greeter:  # answers any order of calls: the two Sessions run at the same time
        def reply(self, conversation: object) -> str:
            return "Hi!"

        def structured(
            self,
            conversation: object,
            schema: type,
            instructions: str,
            *,
            temperature: float | None = None,
        ) -> object:
            return schema.model_validate(intent("small_talk"))  # type: ignore[attr-defined]

    llm = Greeter()
    svc = ApplicationService(llm=llm, answers=AnswerEngine(llm, retriever, min_score=0.2))  # type: ignore[arg-type]
    seen: dict[str, list[str]] = {"a": [], "b": []}

    def chat(name: str) -> None:
        sid = svc.start_session()
        with svc.reporting_progress(seen[name].append):
            svc.send_message(sid, "hello")

    threads = [threading.Thread(target=chat, args=(n,)) for n in seen]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert seen["a"] == seen["b"] == [stages.UNDERSTANDING, stages.REPLYING]


def test_stage_wording_is_fixed_and_never_names_internals() -> None:
    wording = [
        stages.UNDERSTANDING,
        stages.SEARCHING,
        stages.DRAFTING,
        stages.UPDATING,
        stages.CREATING,
        stages.CHECKING,
        stages.LOOKING_UP,
        stages.REPLYING,
    ]
    for stage in wording:
        assert "_" not in stage and "intent" not in stage.lower()
        assert "Jira" not in stage  # the same wording in mock mode: never silently mock
