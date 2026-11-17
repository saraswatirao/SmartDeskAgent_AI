"""Optional LangSmith tracing of each turn's workflow (D-16), off unless configured.

A trace shows what ran and how it went: the graph's nodes, classification, retrieval, the agents,
answer generation, each model call and each ticketing call. Conversation content is off by
default. Explicit opt-in adds the root question and answer after sensitive-content screening.
Traces leave this machine, so they follow the same rule as the logs (`observability.logging`):

- `redact` is the client's anonymizer, which LangSmith applies to inputs, outputs, metadata and
  errors: only allow-listed fields with simple values are uploaded. Everything else in a run is
  dropped, including LangGraph's state (messages, the email, the Ticket Draft, Sensitive
  Disclosures) and error text, which keeps only the error's type.
- Sensitive routing labels are replaced by "restricted".
- Ticket keys aren't uploaded, so a trace can't be linked to the Employee who owns a Ticket.

With `SMARTDESK_LANGSMITH_CAPTURE_CONTENT`, root questions/answers are uploaded (up to
12,000 characters each), with emails and configured API secrets masked. Internal prompts and
graph state remain excluded; sensitive disclosures and safety requests are not attached.

Configured through `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` and
`LANGSMITH_ENDPOINT` (see `.env.example`). Without them, tracing is explicitly disabled around each
turn, so a stray environment variable can't start an unredacted trace. Uploads happen on a
background thread, and a tracing failure never affects a turn.
"""

import functools
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal

from langsmith import Client, trace, tracing_context
from langsmith.run_helpers import get_current_run_tree

from smartdesk.observability.logging import log_event

RunType = Literal["chain", "llm", "embedding", "retriever", "tool"]

SAFE_FIELDS = frozenset(
    {
        "agent",
        "answer_coverage",
        "answer_path",
        "best_cosine",
        "cited_passage_ids",
        "count",
        "domain",
        "escalation_offer",
        "found",
        "input_tokens",
        "intent",
        "model",
        "needs_clarification",
        "operation",
        "outcome",
        "output_tokens",
        "part_statuses",
        "passage_ids",
        "phrasings",
        "provider",
        "retry_count",
        "status",
        "temperature",
        "ticket_action",
        "ticket_topic",
        "total_tokens",
        "usage_metadata",
    }
)
# Metadata LangSmith uses to show the model, price the call and group a conversation. `thread_id`
# is a random Session ID.
SAFE_METADATA = frozenset(
    {
        "langgraph_node",
        "langgraph_step",
        "ls_model_name",
        "ls_model_type",
        "ls_provider",
        "ls_run_depth",
        "thread_id",
    }
)
# These would say that an Employee disclosed something, or that someone may be in danger.
_RESTRICTED_VALUES = frozenset(
    {"sensitive_disclosure", "safety_emergency", "confidential_route", "safety_response"}
)
_NESTED_FIELDS = frozenset({"usage_metadata"})
_MAX_TEXT = 200
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_ERROR_TYPE = re.compile(r"[A-Za-z_][\w.]*")
_REDACTED = {"content": "redacted"}


def _safe_value(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        if value in _RESTRICTED_VALUES:
            return "restricted"
        return _EMAIL.sub("[email]", value)[:_MAX_TEXT]
    if isinstance(value, list | tuple):
        return [v for v in (_safe_value(item) for item in value) if not isinstance(v, dict | list)]
    return {}


def redact(payload: dict[str, Any], *, capture_content: bool = False) -> dict[str, Any]:
    """Only the allow-listed fields of a run's inputs or outputs. An error, which LangSmith passes
    as {"error": text}, keeps only its type."""
    if set(payload) == {"error"} and isinstance(payload["error"], str):
        kind = _ERROR_TYPE.match(payload["error"])
        return {"error": kind.group(0) if kind else "error"}
    kept: dict[str, Any] = {}
    for key, value in payload.items():
        if capture_content and key in {"question", "answer"} and isinstance(value, str):
            kept[key] = _EMAIL.sub("[email]", value)[:12000]
            continue
        if key not in SAFE_FIELDS and key not in SAFE_METADATA:
            continue
        if isinstance(value, dict):
            if key in _NESTED_FIELDS:
                kept[key] = redact(value)
            continue
        safe = _safe_value(value)
        if safe != {}:
            kept[key] = safe
    return kept or dict(_REDACTED)


@dataclass(frozen=True)
class _Tracer:
    client: Client
    project: str
    capture_content: bool = False


_tracer: _Tracer | None = None
_in_turn: ContextVar[bool] = ContextVar("smartdesk_in_traced_turn", default=False)


def configure(
    *,
    api_key: str | None,
    project: str,
    endpoint: str | None = None,
    capture_content: bool = False,
    secrets: tuple[str, ...] = (),
) -> bool:
    """Turn tracing on with these settings, or off without a key. Returns whether it's on."""
    global _tracer
    if api_key is None:
        _tracer = None
        return False

    def anonymize(payload: dict[str, Any]) -> dict[str, Any]:
        safe = redact(payload, capture_content=capture_content)
        for key in ("question", "answer"):
            if key in safe:
                for secret in secrets:
                    if secret:
                        safe[key] = safe[key].replace(secret, "[secret]")
        return safe

    client = Client(
        api_key=api_key,
        api_url=endpoint,
        anonymizer=anonymize,
    )
    _tracer = _Tracer(client, project, capture_content)
    return True


def disable_after_missing_key() -> None:
    """Tracing was requested without a key: the app still runs, untraced, and the log says why."""
    configure(api_key=None, project="")
    log_event("tracing_disabled", component="langsmith", error_type="missing_api_key")


def enabled() -> bool:
    return _tracer is not None


def content_enabled() -> bool:
    return bool(_tracer and _tracer.capture_content)


def client() -> Client | None:
    return _tracer.client if _tracer else None


def project() -> str | None:
    return _tracer.project if _tracer else None


def flush() -> None:
    """Send everything queued, for short-lived processes."""
    if _tracer:
        _tracer.client.flush()


class Span:
    """An open span, or nothing at all when tracing is off."""

    def __init__(self, run: Any = None) -> None:
        self._run = run

    def set(self, **outputs: Any) -> None:
        if self._run is not None:
            self._run.add_outputs(outputs)

    def tag(self, **metadata: Any) -> None:
        if self._run is not None:
            self._run.add_metadata(metadata)

    def conversation(self, question: str, answer: str) -> None:
        if self._run is not None and content_enabled():
            self._run.add_inputs({"question": question})
            self._run.add_outputs({"answer": answer})
            # Content is attached only after safety classification. LangSmith's default
            # completion patch omits inputs, so explicitly persist the late-added question.
            try:
                self._run.patch(exclude_inputs=False)
            except Exception as exc:
                log_event("tracing_error", component="langsmith", error_type=type(exc).__name__)


_NO_SPAN = Span()


@contextmanager
def turn(thread_id: str | None = None, *, enabled: bool = True) -> Iterator[Span]:
    """The root of one turn's trace. When tracing is off, it also holds LangSmith's automatic
    LangGraph tracing off, whatever the environment says."""
    if _tracer is None or not enabled:
        with tracing_context(enabled=False):
            yield _NO_SPAN
        return
    with tracing_context(
        enabled=True,
        client=_tracer.client,
        project_name=_tracer.project,
        metadata={"thread_id": thread_id} if thread_id is not None else {},
    ):
        token = _in_turn.set(True)
        try:
            with span("smartdesk_turn") as root:
                yield root
        finally:
            _in_turn.reset(token)


@contextmanager
def span(
    name: str, run_type: RunType = "chain", inputs: dict[str, Any] | None = None
) -> Iterator[Span]:
    """A child of the current run. Callers pass only safe fields; `redact` enforces it anyway."""
    if _tracer is None or not _in_turn.get():
        yield _NO_SPAN
        return
    manager = trace(
        name,
        run_type=run_type,
        inputs=inputs or {},
        client=_tracer.client,
        project_name=_tracer.project,
    )
    try:
        run = manager.__enter__()
    except Exception as exc:  # tracing must never affect a turn
        log_event("tracing_error", component="langsmith", error_type=type(exc).__name__)
        yield _NO_SPAN
        return
    try:
        yield Span(run)
    except BaseException as exc:
        _exit_quietly(manager, type(exc), exc, exc.__traceback__)
        raise
    else:
        _exit_quietly(manager, None, None, None)


def _exit_quietly(manager: Any, *exception: Any) -> None:
    try:
        manager.__exit__(*exception)
    except Exception as exc:  # tracing must never affect a turn
        log_event("tracing_error", component="langsmith", error_type=type(exc).__name__)


def traced[**P, R](name: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Trace a function as a span, without its arguments or result."""

    def decorate(function: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(function)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            with span(name):
                return function(*args, **kwargs)

        return wrapper

    return decorate


def annotate(**outputs: Any) -> None:
    """Add safe fields to the current span's outputs, if a turn is being traced."""
    if _tracer is None or not _in_turn.get():
        return
    run = get_current_run_tree()
    if run is not None:
        run.add_outputs(outputs)


def record_model_call(
    model: str, input_tokens: int, output_tokens: int, retry_count: int, kind: str
) -> None:
    """The current model span's model and tokens, in the form LangSmith shows and prices."""
    if _tracer is None or not _in_turn.get():
        return
    run = get_current_run_tree()
    if run is None:
        return
    run.add_metadata({"ls_provider": "openai", "ls_model_name": model, "ls_model_type": kind})
    run.add_outputs(
        {
            "model": model,
            "retry_count": retry_count,
            "usage_metadata": {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
            },
        }
    )
