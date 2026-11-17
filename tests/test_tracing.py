"""LangSmith tracing (offline): what a trace contains, and above all what it never contains.

The real LangSmith client and the real graph run here; only the HTTP session is fake, so these
tests see the exact bytes that would leave the machine.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from langsmith import Client

from smartdesk.answering.engine import AnswerEngine
from smartdesk.app.service import ApplicationService
from smartdesk.config import load_settings
from smartdesk.kb.chunking import ChunkingConfig
from smartdesk.llm.errors import TokenUsage
from smartdesk.llm.fake import HashingEmbedder, OfflineLLM, ScriptedLLM
from smartdesk.llm.provider import ModelCall
from smartdesk.llm.resilient import ResilientLLM
from smartdesk.observability import tracing
from smartdesk.observability.tracing import redact
from smartdesk.retrieval.index import Retriever, build_index, expectations_for, open_index
from smartdesk.ticketing.mock import InMemoryTicketing
from smartdesk.ticketing.traced import TracedTicketing

FIXTURES = Path(__file__).parent / "fixtures" / "kb-agents"
SECRET = "zebra-quartz-sentinel"
EMAIL = "jane.secret@novatech.example"
API_KEY = "lsv2_test_do_not_upload_0123456789"


class Response:
    status_code = 200
    ok = True
    headers: dict[str, str] = {}  # noqa: RUF012
    content = b"{}"
    text = "{}"

    def json(self) -> dict[str, Any]:
        return {}

    def raise_for_status(self) -> None:
        pass


class FakeSession:
    """Records every request the LangSmith client would send."""

    def __init__(self, fail: bool = False) -> None:
        self.bodies: list[str] = []
        self.fail = fail

    def request(self, method: str, url: str, **kwargs: Any) -> Response:
        if self.fail:
            raise ConnectionError("LangSmith is unreachable")
        data = kwargs.get("data") or kwargs.get("json") or b""
        self.bodies.append(
            data.decode("utf-8", "replace") if isinstance(data, bytes) else str(data)
        )
        return Response()

    def mount(self, prefix: str, adapter: Any) -> None:
        pass

    def close(self) -> None:
        pass


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeSession]:
    fake = FakeSession()

    def client(**kwargs: Any) -> Client:
        return Client(
            session=fake,  # type: ignore[arg-type]
            auto_batch_tracing=False,
            api_url="http://langsmith.test",
            info={},  # type: ignore[arg-type]
            **{k: v for k, v in kwargs.items() if k != "api_url"},
        )

    monkeypatch.setattr(tracing, "Client", client)
    tracing.configure(api_key=API_KEY, project="test-project")
    yield fake
    tracing.configure(api_key=None, project="")


@pytest.fixture
def retriever(tmp_path: Path) -> Iterator[Retriever]:
    build_index(FIXTURES, tmp_path / "index", HashingEmbedder(), "hashing", ChunkingConfig())
    expected = expectations_for(FIXTURES, "hashing", ChunkingConfig())
    opened = open_index(tmp_path / "index", HashingEmbedder(), expected, top_k=5)
    yield opened
    opened.close()


def intent(name: str, domain: str = "none", **fields: Any) -> dict[str, Any]:
    return {
        "intent": name,
        "search_query": fields.get("search_query", ""),
        "ticket_topic": fields.get("ticket_topic", "none"),
        "domain": domain,
        "sub_questions": [],
        "sensitive": fields.get("sensitive", False),
    }


def triage() -> dict[str, Any]:
    return {
        "kind": "how_to",
        "explicit_ticket_request": False,
        "search_query": SECRET,
        "alternative_query": SECRET,
        "device": SECRET,
        "error_message": "",
        "started": "",
        "steps_tried": "",
        "impact": "",
        "priority_signal": "none",
        "priority_reason": "",
    }


def generated(*parts: tuple[str, str, str, list[str]]) -> dict[str, Any]:
    return {
        "needs_clarification": False,
        "clarification_labels": [],
        "components": [
            {"question_part": q, "status": s, "answer": a, "passage_labels": labels}
            for q, s, a, labels in parts
        ],
    }


def service_with(retriever: Retriever, script: list[Any]) -> ApplicationService:
    llm = ScriptedLLM(script)
    return ApplicationService(
        llm=llm,
        answers=AnswerEngine(llm, retriever, min_score=0.0),
        ticketing=cast(Any, TracedTicketing(InMemoryTicketing(), "mock")),
        ticketing_mode="mock",
        agents=True,
    )


def uploaded(session: FakeSession) -> str:
    tracing.flush()
    return "\n".join(session.bodies)


def run_names(session: FakeSession) -> set[str]:
    names: set[str] = set()
    for body in session.bodies:
        try:
            parsed = json.loads(body)
        except ValueError:
            continue
        for run in parsed if isinstance(parsed, list) else [parsed]:
            if isinstance(run, dict) and run.get("name"):
                names.add(run["name"])
    return names


# --- what a trace contains ----------------------------------------------------------------------


def test_a_turn_traces_the_graph_classifier_agent_retrieval_and_answer(
    session: FakeSession, retriever: Retriever
) -> None:
    question = f"How do I connect to the VPN {SECRET}?"
    service = service_with(
        retriever,
        [
            intent("knowledge_base_question", domain="it", search_query=SECRET),
            triage(),
            generated((question, "answered", f"Use the client {SECRET}.", ["P1"])),
        ],
    )

    sid = service.start_session()
    service.send_message(sid, question)

    tracing.flush()
    names = run_names(session)
    assert {
        "smartdesk_turn",
        "classify",  # the LangGraph node
        "classify_intent",
        "agents",
        "it_agent",
        "answer_engine",
        "retrieve",
        "generate_answer",
    } <= names
    runs = [json.loads(body) for body in session.bodies]
    recorded = [run for run in runs if isinstance(run, dict) and run.get("name")]
    assert recorded
    assert all(run.get("extra", {}).get("metadata", {}).get("thread_id") == sid for run in recorded)


def test_thread_metadata_does_not_leak_to_the_next_conversation(session: FakeSession) -> None:
    from langsmith.run_helpers import get_current_run_tree, get_tracing_context

    for sid in ("conversation-a", "conversation-b"):
        with tracing.turn(thread_id=sid), tracing.span("child"):
            current = get_current_run_tree()
            assert current is not None
            assert current.metadata["thread_id"] == sid
        assert "thread_id" not in (get_tracing_context().get("metadata") or {})
    tracing.flush()
    roots = [json.loads(body) for body in session.bodies]
    assert {
        run["extra"]["metadata"]["thread_id"]
        for run in roots
        if isinstance(run, dict) and run.get("name") == "smartdesk_turn"
    } == {"conversation-a", "conversation-b"}


def test_model_calls_are_traced_with_model_and_tokens_only(session: FakeSession) -> None:
    class Model:
        def complete_structured(self, model: str, *args: Any, **kwargs: Any) -> Any:
            return ModelCall(args[2].model_validate(intent("small_talk")), TokenUsage(11, 7))

    llm = ResilientLLM(
        Model(),  # type: ignore[arg-type]
        chat_models=["gpt-test"],
        embedding_model="e",
        reply_instructions="",
    )
    from smartdesk.conversation import Turn
    from smartdesk.routing.intents import classify

    with tracing.turn():
        classify(llm, [Turn(role="employee", content=SECRET)])

    body = uploaded(session)
    assert "llm.structured" in run_names(session)
    assert '"input_tokens":11' in body.replace(" ", "")
    assert "gpt-test" in body
    assert SECRET not in body
    # LangSmith needs these to show the model and price the call (found on a real trace).
    compact = body.replace(" ", "")
    assert '"ls_model_name":"gpt-test"' in compact
    assert '"ls_provider":"openai"' in compact


def test_ticketing_calls_are_traced_without_email_title_or_key(
    session: FakeSession, retriever: Retriever
) -> None:
    """The whole escalation: offer, email, draft, confirmation through the gate, status lookup."""
    question = f"Is there parking {SECRET}?"
    inner = InMemoryTicketing()
    llm = ScriptedLLM(
        [
            intent("knowledge_base_question"),
            generated((question, "unanswered", "", [])),
            {
                "title": f"Title {SECRET}",
                "description": f"Description {SECRET}",
                "category": "HR",
                "category_uncertain": False,
                "needs_detail": False,
            },
            intent("draft_confirm"),
            intent("status_check"),
        ]
    )
    service = ApplicationService(
        llm=llm,
        answers=AnswerEngine(llm, retriever, min_score=0.0),
        ticketing=cast(Any, TracedTicketing(inner, "mock")),
        ticketing_mode="mock",
        agents=False,
    )
    sid = service.start_session()

    service.send_message(sid, question)
    service.accept_offer(sid)
    service.send_message(sid, EMAIL)
    assert inner.created == []  # nothing exists before the confirmation
    created = service.send_message(sid, "yes, submit it")
    status = service.send_message(sid, "What's the status of my ticket?")

    assert len(inner.created) == 1  # behaviour unchanged, through the confirmation gate
    assert "SD-1" in created.text and "SD-1" in status.text
    body = uploaded(session)
    assert {"ticketing.create_ticket", "ticketing.find_by_email"} <= run_names(session)
    assert SECRET not in body
    assert EMAIL not in body
    assert "SD-1" not in body


# --- what a trace must never contain ------------------------------------------------------------


def test_the_message_rewrite_answer_and_passages_never_leave_the_machine(
    session: FakeSession, retriever: Retriever
) -> None:
    question = f"How do I connect to the VPN {SECRET}? I am {EMAIL}"
    service = service_with(
        retriever,
        [
            intent("knowledge_base_question", domain="it", search_query=SECRET),
            triage(),
            generated((question, "answered", f"Use the client {SECRET}.", ["P1"])),
        ],
    )

    reply = service.send_message(service.start_session(), question)

    assert SECRET in reply.text  # the Employee still sees the answer
    body = uploaded(session)
    assert session.bodies
    assert SECRET not in body
    assert EMAIL not in body
    assert "<passage" not in body
    assert API_KEY not in body


def test_a_sensitive_disclosure_leaves_no_content_or_label_in_the_trace(
    session: FakeSession, retriever: Retriever
) -> None:
    message = f"My manager harassed me: {SECRET}"
    service = service_with(
        retriever,
        [
            intent("sensitive_disclosure", domain="hr", sensitive=True, search_query=SECRET),
            {"kind": "sensitive_disclosure", "search_query": SECRET, "alternative_query": SECRET},
            generated(("channels", "answered", f"Contact {SECRET}.", ["P1"])),
        ],
    )

    service.send_message(service.start_session(), message)

    body = uploaded(session)
    assert SECRET not in body
    assert "harassed" not in body
    assert "sensitive_disclosure" not in body
    assert "confidential_route" not in body
    assert '"intent":"restricted"' in body.replace(" ", "")


def test_an_emergency_message_leaves_no_content_in_the_trace(
    session: FakeSession, retriever: Retriever
) -> None:
    service = service_with(retriever, [])

    service.send_message(service.start_session(), f"I want to hurt myself {SECRET}")

    body = uploaded(session)
    assert SECRET not in body
    assert "hurt myself" not in body
    assert "safety_emergency" not in body


def test_error_text_is_reduced_to_its_type(session: FakeSession) -> None:
    with pytest.raises(ValueError), tracing.turn(), tracing.span("failing"):
        raise ValueError(f"something about {SECRET} and {EMAIL}")

    body = uploaded(session)
    assert SECRET not in body
    assert EMAIL not in body
    assert "ValueError" in body


@pytest.mark.parametrize(
    "payload",
    [
        {"turns": [{"content": SECRET}]},
        {"input": SECRET},
        {"messages": [SECRET]},
        {"email": EMAIL},
        {"draft": {"title": SECRET}},
        {"outcome": {"turn": {"content": SECRET}}},  # an allowed name with a non-simple value
    ],
)
def test_redact_drops_everything_not_on_the_allow_list(payload: dict[str, Any]) -> None:
    assert redact(payload) == {"content": "redacted"}


def test_redact_keeps_allow_listed_simple_values_and_scrubs_emails() -> None:
    kept = redact(
        {
            "intent": "knowledge_base_question",
            "passage_ids": ["IT-01#a"],
            "status": f"sent to {EMAIL}",
            "usage_metadata": {"input_tokens": 3, "secret": SECRET},
            "other": SECRET,
        }
    )

    assert kept == {
        "intent": "knowledge_base_question",
        "passage_ids": ["IT-01#a"],
        "status": "sent to [email]",
        "usage_metadata": {"input_tokens": 3},
    }


@pytest.mark.parametrize(
    "value", ["sensitive_disclosure", "safety_emergency", "confidential_route", "safety_response"]
)
def test_sensitive_routing_labels_become_restricted(value: str) -> None:
    assert redact({"intent": value}) == {"intent": "restricted"}


def test_metadata_is_allow_listed() -> None:
    kept = redact({"thread_id": "t", "ls_provider": "openai", "search_query": SECRET})

    assert kept == {"thread_id": "t", "ls_provider": "openai"}


def test_opt_in_root_content_masks_emails_and_configured_secrets(session: FakeSession) -> None:
    tracing.configure(
        api_key=API_KEY, project="test-project", capture_content=True, secrets=(API_KEY,)
    )
    service = ApplicationService(llm=OfflineLLM())
    sid = service.start_session()
    service.send_message(sid, f"Hello {SECRET}, contact {EMAIL}, token {API_KEY}")
    body = uploaded(session)
    assert SECRET in body
    assert EMAIL not in body
    assert API_KEY not in body
    assert "[secret]" in body
    runs = [json.loads(item) for item in session.bodies]
    assert any("question" in run.get("inputs", {}) for run in runs if isinstance(run, dict))
    assert any("answer" in run.get("outputs", {}) for run in runs if isinstance(run, dict))


def test_opt_in_keeps_internal_prompts_and_state_redacted() -> None:
    kept = redact(
        {
            "question": "Hello",
            "answer": "Hi",
            "turns": [SECRET],
            "system_prompt": SECRET,
            "draft": {"description": SECRET},
        },
        capture_content=True,
    )
    assert kept == {"question": "Hello", "answer": "Hi"}


def test_opt_in_still_excludes_sensitive_disclosures(
    session: FakeSession, retriever: Retriever
) -> None:
    tracing.configure(api_key=API_KEY, project="test-project", capture_content=True)
    service = service_with(
        retriever,
        [
            intent("sensitive_disclosure", domain="hr", sensitive=True, search_query=SECRET),
            {"kind": "sensitive_disclosure", "search_query": SECRET, "alternative_query": SECRET},
            generated(("channels", "answered", f"Contact {SECRET}.", ["P1"])),
        ],
    )
    service.send_message(service.start_session(), f"My manager harassed me: {SECRET}")
    body = uploaded(session)
    assert SECRET not in body
    assert "harassed" not in body


# --- configuration and safety of the switch -------------------------------------------------------


def test_tracing_is_off_by_default_and_uploads_nothing(
    retriever: Retriever, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGSMITH_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    tracing.configure(api_key=None, project="")
    service = service_with(retriever, [intent("out_of_scope")])

    service.send_message(service.start_session(), "cricket")

    assert not tracing.enabled()


def test_a_stray_environment_variable_cannot_start_an_unredacted_trace(
    retriever: Retriever, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langsmith.run_helpers import get_current_run_tree, get_tracing_context

    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", API_KEY)
    tracing.configure(api_key=None, project="")

    with tracing.turn():
        assert get_tracing_context()["enabled"] is False
        assert get_current_run_tree() is None


def test_a_langsmith_outage_never_affects_a_turn(
    session: FakeSession, retriever: Retriever
) -> None:
    session.fail = True
    service = service_with(retriever, [intent("out_of_scope")])

    reply = service.send_message(service.start_session(), "What's the cricket score?")

    assert "outside what I can help with" in reply.text


def test_settings_read_the_standard_variables_and_keep_the_key_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", API_KEY)
    monkeypatch.setenv("LANGSMITH_PROJECT", "demo")

    settings = load_settings(None)

    assert settings.langsmith_tracing is True
    assert settings.langsmith_project == "demo"
    assert API_KEY not in repr(settings)


def test_tracing_without_a_key_runs_untraced_and_says_why(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tracing.disable_after_missing_key()

    assert not tracing.enabled()


def test_evaluation_can_disable_tracing_without_changing_live_configuration(session: FakeSession):
    with tracing.turn(thread_id="evaluation", enabled=False), tracing.span("evaluation-step"):
        pass
    assert tracing.enabled()
    assert uploaded(session) == ""


def test_the_example_configuration_documents_tracing_with_safe_placeholders() -> None:
    text = (Path(__file__).parent.parent / ".env.example").read_text("utf-8")

    assert "LANGSMITH_TRACING=false" in text
    assert "LANGSMITH_API_KEY=\n" in text
    assert "lsv2_" not in text


def test_the_trace_steps_nest_under_one_turn(session: FakeSession, retriever: Retriever) -> None:
    question = "How do I connect to the VPN?"
    service = service_with(
        retriever,
        [
            intent("knowledge_base_question", domain="it"),
            triage(),
            generated((question, "answered", "Use the client.", ["P1"])),
        ],
    )

    service.send_message(service.start_session(), question)

    tracing.flush()
    runs: dict[str, dict[str, Any]] = {}
    for body in session.bodies:
        try:
            run = json.loads(body)
        except ValueError:
            continue
        if isinstance(run, dict) and run.get("id") and run.get("name"):
            runs[run["id"]] = run

    def ancestors(run: dict[str, Any]) -> list[str]:
        names = []
        while (parent := runs.get(str(run.get("parent_run_id")))) is not None:
            names.append(parent["name"])
            run = parent
        return names

    by_name = {run["name"]: run for run in runs.values()}
    assert ancestors(by_name["retrieve"])[-1] == "smartdesk_turn"
    assert "answer_engine" in ancestors(by_name["retrieve"])
    assert "it_agent" in ancestors(by_name["answer_engine"])
    assert ancestors(by_name["classify_intent"])[-1] == "smartdesk_turn"


def test_the_trace_check_refuses_to_run_without_credentials(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from smartdesk.tools import trace_check

    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)

    assert trace_check.main([], env_file=None) == 2

    assert "LANGSMITH_API_KEY" in capsys.readouterr().out
