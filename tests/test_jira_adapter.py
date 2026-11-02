"""Jira client and adapter behaviour, deterministic (ticket 04).

No real Jira calls: HTTP is served by `httpx2.MockTransport`, either directly or through
`FakeJira`, a small simulation of the endpoints the adapter uses. Jira's loose text search is
simulated by returning every candidate, including look-alike addresses, so the adapter's exact
filter is what the tests check.
"""

import json
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from smartdesk.config import ConfigurationError, JiraSettings, load_settings
from smartdesk.ticketing.jira import (
    MAX_SEARCH_PAGES,
    JiraFields,
    JiraTicketing,
    adf,
    adf_text,
    jql_phrase,
)
from smartdesk.ticketing.jira_client import JiraClient, JiraError
from smartdesk.ticketing.models import NewTicket, TicketingError, employee_update_text

SETTINGS = JiraSettings(
    base_url="https://example.atlassian.net",
    email="owner@novatech.example",
    api_token=SecretStr("token-value-123"),
    project_key="SD",
    timeout_seconds=5,
)
FIELDS = [
    {"name": "Employee Email", "fieldId": "customfield_1"},
    {
        "name": "Support Category",
        "fieldId": "customfield_2",
        "allowedValues": [{"value": "IT"}, {"value": "HR"}],
    },
    {"name": "SmartDesk Reference", "fieldId": "customfield_3"},
]
FIELD_IDS = JiraFields("customfield_1", "customfield_2", "customfield_3")
JANE = "jane.doe@novatech.example"
NEW = NewTicket(JANE, "VPN drops", "It drops every few minutes.", "IT", "High", "SDR-1")


def client(handler: Any) -> JiraClient:
    return JiraClient(SETTINGS, transport=httpx2.MockTransport(handler))


def issue(key: str, email: str) -> dict[str, Any]:
    return {
        "key": key,
        "fields": {
            "summary": f"Ticket {key}",
            "status": {"name": "To Do", "statusCategory": {"key": "new"}},
            "created": "2026-11-01T10:00:00.000+0530",
            "updated": "2026-11-02T10:00:00.000+0530",
            "priority": {"name": "Highest"},
            "customfield_1": email,
            "customfield_2": {"value": "IT"},
            "customfield_3": f"SDR-{key}",
        },
    }


def comment(body: str, *, restricted: bool = False, minute: int = 0) -> dict[str, Any]:
    item: dict[str, Any] = {
        "body": adf(body),
        "created": f"2026-11-02T10:{minute:02d}:00.000+0530",
        "author": {"displayName": "A Support Agent"},
    }
    if restricted:
        item["visibility"] = {"type": "role", "value": "Administrators"}
    return item


class FakeJira:
    """A simulated Jira site for the adapter's endpoints."""

    def __init__(self) -> None:
        self.logged_in = True
        self.issues: list[dict[str, Any]] = []  # every search returns all of them (loose match)
        self.comments: dict[str, list[dict[str, Any]]] = {}
        self.comment_totals = True
        self.endless_search = False
        self.anonymous_search_is_empty = False
        self.create: Any = lambda body: httpx2.Response(201, json={"id": "1", "key": "SD-9"})
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        path = request.url.path
        if path.endswith("/myself"):
            return httpx2.Response(200 if self.logged_in else 401, json={})
        if path == "/rest/api/3/search/jql":
            if not self.logged_in and self.anonymous_search_is_empty:
                return httpx2.Response(200, json={"issues": [], "isLast": True})
            return self._search(json.loads(request.content))
        if not self.logged_in:
            return httpx2.Response(404, json={})  # how real Jira answers a failed login
        if path.endswith("/createmeta/SD/issuetypes"):
            return httpx2.Response(200, json={"issueTypes": [{"id": "10014", "name": "Task"}]})
        if "/createmeta/SD/issuetypes/" in path:
            return httpx2.Response(200, json={"fields": FIELDS, "total": len(FIELDS)})
        if path == "/rest/api/3/issue" and request.method == "POST":
            return self.create(json.loads(request.content))
        if path.endswith("/comment"):
            return self._comments(path.split("/")[-2], request.url.params)
        if path.startswith("/rest/api/3/issue/"):
            key = path.rsplit("/", 1)[-1]
            found = next((i for i in self.issues if i["key"] == key), None)
            return httpx2.Response(200, json=found) if found else httpx2.Response(404, json={})
        return httpx2.Response(404, json={})

    def _search(self, body: dict[str, Any]) -> httpx2.Response:
        start = int(body.get("nextPageToken") or 0)
        size = int(body["maxResults"])
        last = start + size >= len(self.issues) and not self.endless_search
        result: dict[str, Any] = {"issues": self.issues[start : start + size], "isLast": last}
        if not last:
            result["nextPageToken"] = str(start + size)
        return httpx2.Response(200, json=result)

    def _comments(self, key: str, params: Any) -> httpx2.Response:
        items = self.comments.get(key, [])
        start, size = int(params["startAt"]), 2  # small pages, to exercise paging
        body: dict[str, Any] = {"comments": items[start : start + size], "startAt": start}
        if self.comment_totals:
            body["total"] = len(items)
        return httpx2.Response(200, json=body)

    def count(self, method: str, path: str) -> int:
        return sum(1 for r in self.requests if r.method == method and r.url.path == path)


@pytest.fixture
def jira() -> Iterator[FakeJira]:
    yield FakeJira()


def connect(fake: FakeJira) -> JiraTicketing:
    return JiraTicketing.connect(client(fake), "SD")


def all_pages(ticketing: JiraTicketing, email: str, page_size: int) -> list[str]:
    keys: list[str] = []
    page: str | None = None
    for _ in range(100):
        result = ticketing.find_by_email(email, page=page, page_size=page_size)
        keys += [t.key for t in result.tickets]
        page = result.next_page
        if page is None:
            return keys
    raise AssertionError("pagination did not end")


CREATE = "/rest/api/3/issue"


def failing(exc: Exception) -> Any:
    def create(body: dict[str, Any]) -> httpx2.Response:
        raise exc

    return create


# --- creating: never retried, uncertain outcomes are explicit ---------------------------------


def test_a_successful_create_sends_every_field_once(jira: FakeJira) -> None:
    sent: list[dict[str, Any]] = []

    def create(body: dict[str, Any]) -> httpx2.Response:
        sent.append(body)
        return httpx2.Response(201, json={"key": "SD-9"})

    jira.create = create

    created = connect(jira).create_ticket(NEW)

    assert (created.key, created.url) == ("SD-9", "https://example.atlassian.net/browse/SD-9")
    fields = sent[0]["fields"]
    assert fields["customfield_1"] == JANE and fields["customfield_3"] == "SDR-1"
    assert fields["customfield_2"] == {"value": "IT"} and fields["priority"] == {"name": "High"}
    assert jira.count("POST", CREATE) == 1


@pytest.mark.parametrize(
    "failure", [httpx2.ConnectError("refused"), httpx2.ConnectTimeout("no connection")]
)
def test_a_create_that_never_reached_jira_is_unavailable(
    jira: FakeJira, failure: Exception
) -> None:
    jira.create = failing(failure)

    with pytest.raises(TicketingError) as error:
        connect(jira).create_ticket(NEW)

    assert error.value.kind == "unavailable"  # certainly not created
    assert jira.count("POST", CREATE) == 1  # and not retried automatically


@pytest.mark.parametrize(
    "failure",
    [
        httpx2.ReadTimeout("no reply"),
        httpx2.WriteTimeout("partly sent"),
        httpx2.RemoteProtocolError("connection dropped"),
        httpx2.ReadError("reset"),
    ],
)
def test_a_create_sent_without_a_reply_is_uncertain_and_never_retried(
    jira: FakeJira, failure: Exception
) -> None:
    jira.create = failing(failure)

    with pytest.raises(TicketingError) as error:
        connect(jira).create_ticket(NEW)

    assert error.value.kind == "uncertain"
    assert jira.count("POST", CREATE) == 1


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(500, json={}),
        httpx2.Response(503, json={}),
        httpx2.Response(201, json={}),  # no key
        httpx2.Response(201, json={"key": 42}),
        httpx2.Response(201, json={"key": "OTHER-1"}),
        httpx2.Response(201, content=b"<html>not json</html>"),
        httpx2.Response(201, json=["not", "an", "object"]),
    ],
)
def test_a_server_error_or_malformed_create_response_is_uncertain(
    jira: FakeJira, response: httpx2.Response
) -> None:
    jira.create = lambda body: response

    with pytest.raises(TicketingError) as error:
        connect(jira).create_ticket(NEW)

    assert error.value.kind == "uncertain"
    assert jira.count("POST", CREATE) == 1


def test_rejected_and_rate_limited_creates_are_reported_with_the_wait_time(
    jira: FakeJira,
) -> None:
    jira.create = lambda body: httpx2.Response(429, headers={"Retry-After": "30"})
    with pytest.raises(TicketingError) as limited:
        connect(jira).create_ticket(NEW)
    assert (limited.value.kind, limited.value.retry_after) == ("rate_limited", 30.0)

    jira.create = lambda body: httpx2.Response(400, json={"errors": {"customfield_1": JANE}})
    with pytest.raises(TicketingError) as rejected:
        connect(jira).create_ticket(NEW)
    assert rejected.value.kind == "rejected" and JANE not in str(rejected.value)


# --- exact email matching and pagination -----------------------------------------------------


def test_paging_filters_look_alikes_and_returns_each_match_exactly_once(jira: FakeJira) -> None:
    emails = [
        JANE,
        "ajane.doe@novatech.example",
        "  JANE.DOE@NovaTech.Example ",  # typed by hand in Jira (AC-D1)
        "jane.doe@other.example",
        "jane.doe@novatech.example.evil",
        JANE,
        "",
    ]
    jira.issues = [issue(f"SD-{n}", e) for n, e in enumerate(emails, start=1)]
    ticketing = connect(jira)

    for page_size in (1, 2, 3, 20):
        assert all_pages(ticketing, JANE, page_size) == ["SD-1", "SD-3", "SD-6"]

    searches = [r for r in jira.requests if r.url.path == "/rest/api/3/search/jql"]
    tokens = {json.loads(r.content).get("nextPageToken") for r in searches}
    assert "2" in tokens  # Jira's page token is handed back on the next call


def test_a_hand_made_ticket_with_odd_email_formatting_can_be_read(jira: FakeJira) -> None:
    jira.issues = [issue("SD-3", "  JANE.DOE@NovaTech.Example ")]

    details = connect(jira).get_ticket("SD-3", JANE)

    assert details is not None and details.priority == "Critical"  # Jira "Highest"


def test_a_search_that_never_ends_stops_with_a_continuation_token(jira: FakeJira) -> None:
    jira.issues = [issue("SD-1", "someone.else@novatech.example")]
    jira.endless_search = True

    page = connect(jira).find_by_email(JANE, page_size=1)

    assert jira.count("POST", "/rest/api/3/search/jql") == MAX_SEARCH_PAGES
    assert page.tickets == () and page.next_page is not None


def test_a_search_read_timeout_is_unavailable_not_empty(jira: FakeJira) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/rest/api/3/search/jql":
            raise httpx2.ReadTimeout("slow")
        return jira(request)

    with pytest.raises(TicketingError) as error:
        JiraTicketing.connect(client(handler), "SD").find_by_email(JANE)
    assert error.value.kind == "unavailable"


# --- a failed login is never "not found" ---------------------------------------------------


def test_a_failed_login_is_reported_as_authentication_everywhere(jira: FakeJira) -> None:
    jira.issues = [issue("SD-1", JANE)]
    ticketing = connect(jira)
    jira.logged_in = False  # the token was revoked after connecting
    jira.anonymous_search_is_empty = True

    calls = [
        lambda: ticketing.get_ticket("SD-1", JANE),
        lambda: ticketing.get_employee_updates("SD-1", JANE),
        lambda: ticketing.find_by_reference("SDR-SD-1"),
        lambda: ticketing.find_by_email(JANE),
    ]
    for call in calls:
        with pytest.raises(TicketingError) as error:
            call()
        assert error.value.kind == "authentication"


def test_with_a_valid_login_missing_tickets_are_simply_not_found(jira: FakeJira) -> None:
    ticketing = connect(jira)

    assert ticketing.get_ticket("SD-404", JANE) is None
    assert ticketing.find_by_reference("SDR-unknown") is None
    assert ticketing.find_by_email(JANE).tickets == ()


def test_a_wrong_token_is_reported_as_authentication_not_an_unknown_project() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(401 if request.url.path.endswith("/myself") else 404)

    with pytest.raises(TicketingError) as error:
        JiraTicketing.connect(client(handler), "SD")

    assert error.value.kind == "authentication"


# --- keys and ownership ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "key", ["SD-1/comment", "SD-1?x=y", "../myself", "OTHER-1", "SD-0", "sd-1", ""]
)
def test_a_malformed_key_is_not_found_and_never_reaches_jira(jira: FakeJira, key: str) -> None:
    jira.issues = [issue("SD-1", JANE)]
    ticketing = connect(jira)
    before = len(jira.requests)

    assert ticketing.get_ticket(key, JANE) is None
    assert ticketing.get_employee_updates(key, JANE) is None
    assert len(jira.requests) == before


def test_another_employees_ticket_is_not_found(jira: FakeJira) -> None:
    jira.issues = [issue("SD-1", JANE)]
    ticketing = connect(jira)

    assert ticketing.get_ticket("SD-1", "ajane.doe@novatech.example") is None
    assert ticketing.get_ticket("SD-1", "") is None


def test_a_malformed_issue_response_is_unavailable_not_a_crash(jira: FakeJira) -> None:
    broken = issue("SD-1", JANE)
    broken["fields"]["updated"] = "2026-11-02T10:00:00"  # no timezone
    jira.issues = [broken]

    with pytest.raises(TicketingError) as error:
        connect(jira).get_ticket("SD-1", JANE)
    assert error.value.kind == "unavailable"


# --- comment visibility ----------------------------------------------------------------------


@pytest.mark.parametrize("totals", [True, False])
def test_only_unrestricted_marked_comments_are_returned_across_pages(
    jira: FakeJira, totals: bool
) -> None:
    jira.issues = [issue("SD-1", JANE)]
    jira.comment_totals = totals  # without totals, paging continues until an empty page
    jira.comments["SD-1"] = [
        comment("Internal: check the warranty.", minute=1),
        comment("[Employee update] Restricted marker.", restricted=True, minute=2),
        comment("[Employee update] We've ordered a replacement.", minute=3),
        comment("employee update: no brackets", minute=4),
        comment("Note: [Employee update] not at the start", minute=5),
        comment("[employee UPDATE]  It ships tomorrow.", minute=6),
    ]

    updates = connect(jira).get_employee_updates("SD-1", JANE)

    assert updates is not None
    assert [u.text for u in updates] == ["We've ordered a replacement.", "It ships tomorrow."]
    assert "A Support Agent" not in repr(updates)


# --- the HTTP client ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (401, "authentication"),
        (403, "permission"),
        (404, "not_found"),
        (429, "rate_limited"),
        (400, "bad_request"),
        (503, "server_error"),
    ],
)
def test_http_errors_map_to_clear_kinds(status: int, kind: str) -> None:
    jira = client(lambda request: httpx2.Response(status, json={"errorMessages": ["x"]}))

    with pytest.raises(JiraError) as error:
        jira.get("/rest/api/3/myself")

    assert error.value.kind == kind and error.value.status == status


def test_error_messages_never_contain_bodies_queries_or_the_token() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(400, json={"errorMessages": [JANE]})

    with pytest.raises(JiraError) as error:
        client(handler).post("/rest/api/3/search/jql", {"jql": f"cf ~ {JANE}"})

    message = str(error.value)
    assert "jane.doe" not in message and "token-value-123" not in message
    assert message == "Jira request failed: bad_request (HTTP 400) for POST /rest/api/3/search/jql"


def test_requests_use_basic_auth_and_json() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.update(request.headers)
        return httpx2.Response(200, json={"ok": True})

    assert client(handler).get("/rest/api/3/myself") == {"ok": True}
    assert seen["authorization"].startswith("Basic ")
    assert seen["accept"] == "application/json"


# --- helpers ----------------------------------------------------------------------------------


def test_jql_phrases_escape_quotes_and_backslashes() -> None:
    assert jql_phrase(JANE) == '"\\"jane.doe@novatech.example\\""'
    assert jql_phrase('a"b\\c') == '"\\"a\\"b\\\\c\\""'


def test_descriptions_round_trip_through_atlassian_document_format() -> None:
    assert adf_text(adf("First line\nsecond line\n\nSecond paragraph")) == (
        "First line\nsecond line\nSecond paragraph\n"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[Employee update] Fixed.", "Fixed."),
        ("  [employee UPDATE]   Fixed.  ", "Fixed."),
        ("[Employee update]", None),
        ("Internal: [Employee update] later in the text", None),
        ("Employee update: no brackets", None),
    ],
)
def test_only_comments_starting_with_the_marker_are_employee_updates(
    text: str, expected: str | None
) -> None:
    assert employee_update_text(text) == expected


# --- connecting --------------------------------------------------------------------------------


def test_connecting_finds_the_custom_fields_by_name(jira: FakeJira) -> None:
    connect(jira).create_ticket(NEW)

    create = next(r for r in jira.requests if r.method == "POST" and r.url.path == CREATE)
    assert {"customfield_1", "customfield_2", "customfield_3"} <= set(
        json.loads(create.content)["fields"]
    )


def test_missing_fields_and_bad_project_keys_are_configuration_errors() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/myself"):
            return httpx2.Response(200, json={})
        if request.url.path.endswith("/issuetypes"):
            return httpx2.Response(200, json={"issueTypes": [{"id": "1", "name": "Task"}]})
        return httpx2.Response(200, json={"fields": FIELDS[:1]})

    with pytest.raises(TicketingError) as missing:
        JiraTicketing.connect(client(handler), "SD")
    assert missing.value.kind == "misconfigured"
    assert "Support Category" in str(missing.value) and "SmartDesk Reference" in str(missing.value)

    for bad in ("sd", "S D", "SD/../x", ""):
        with pytest.raises(TicketingError) as invalid:
            JiraTicketing.connect(client(handler), bad)
        assert invalid.value.kind == "misconfigured"


# --- privacy of printed records -----------------------------------------------------------------


def test_printed_records_hide_emails_ticket_content_and_the_token() -> None:
    assert JANE not in repr(NEW) and "VPN drops" not in repr(NEW)
    printed = repr(SETTINGS)
    assert "owner@novatech.example" not in printed and "token-value-123" not in printed


# --- settings ---------------------------------------------------------------------------------


def test_jira_settings_report_missing_names_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")
    monkeypatch.setenv("SMARTDESK_JIRA_API_TOKEN", "secret-token-xyz")
    for name in ("SMARTDESK_JIRA_BASE_URL", "SMARTDESK_JIRA_EMAIL", "SMARTDESK_JIRA_PROJECT_KEY"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None).jira()

    assert error.value.missing == [
        "SMARTDESK_JIRA_BASE_URL",
        "SMARTDESK_JIRA_EMAIL",
        "SMARTDESK_JIRA_PROJECT_KEY",
    ]
    assert "secret-token-xyz" not in str(error.value)


def test_jira_settings_are_normalised_and_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "offline")
    monkeypatch.setenv("SMARTDESK_JIRA_BASE_URL", "https://example.atlassian.net/")
    monkeypatch.setenv("SMARTDESK_JIRA_EMAIL", "owner@novatech.example")
    monkeypatch.setenv("SMARTDESK_JIRA_API_TOKEN", "t")
    monkeypatch.setenv("SMARTDESK_JIRA_PROJECT_KEY", "sd")

    jira = load_settings(env_file=None).jira()
    assert (jira.base_url, jira.project_key) == ("https://example.atlassian.net", "SD")

    monkeypatch.setenv("SMARTDESK_JIRA_BASE_URL", "http://example.atlassian.net")
    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None).jira()
    assert error.value.invalid == ["SMARTDESK_JIRA_BASE_URL (must be an https:// address)"]
