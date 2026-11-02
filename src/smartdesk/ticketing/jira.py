"""Jira Cloud adapter for the ticketing interface (ADR-0001, ADR-0002, ADR-0004).

Tickets are Jira "Task" work items in one project. The project needs three custom fields on the
Task form, found by name so any site works (README, Jira setup guide):

- "Employee Email" (single-line text): the Employee's email, stored lower-case;
- "Support Category" (dropdown with IT and HR);
- "SmartDesk Reference" (single-line text): the reference used to reconcile uncertain
  creations (ADR-0004).

Exact email matching (OQ-14): Jira's text search matches words loosely, so it only narrows the
candidates; the adapter keeps a Ticket only when its stored email equals the requested one after
`normalise_email`. SmartDesk References are compared exactly after trimming.

Failed logins: with a wrong or revoked token Jira can answer lookups with 404 or an empty
search, as if nothing existed. So before reporting "not found" or "no Tickets", the adapter
re-checks the login and raises `authentication` if it fails.

Creating a Ticket never retries. A create whose outcome is unknown (sent but no usable reply,
or a Jira server error) raises `uncertain`; callers reconcile by SmartDesk Reference (ADR-0004).

Searches use `POST /rest/api/3/search/jql` with token pagination. Priority uses Jira's names,
with D-13 "Critical" stored as "Highest".
"""

import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from smartdesk.observability.logging import log_event
from smartdesk.ticketing.jira_client import JiraClient, JiraError, page_values
from smartdesk.ticketing.models import (
    Category,
    CreatedTicket,
    EmployeeUpdate,
    NewTicket,
    Priority,
    StatusCategory,
    TicketDetails,
    TicketingError,
    TicketingErrorKind,
    TicketPage,
    TicketSummary,
    employee_update_text,
    is_ticket_key,
    normalise_email,
)

ISSUE_TYPE = "Task"
EMAIL_FIELD = "Employee Email"
CATEGORY_FIELD = "Support Category"
REFERENCE_FIELD = "SmartDesk Reference"

TO_JIRA_PRIORITY: dict[Priority, str] = {
    "Low": "Low",
    "Medium": "Medium",
    "High": "High",
    "Critical": "Highest",
}
FROM_JIRA_PRIORITY: dict[str, Priority] = {
    "Lowest": "Low",
    "Low": "Low",
    "Medium": "Medium",
    "High": "High",
    "Highest": "Critical",
}
_KNOWN_STATUS_CATEGORIES: frozenset[str] = frozenset({"new", "indeterminate", "done"})
_PROJECT_KEY = re.compile(r"[A-Z][A-Z0-9]+")

# Upper bounds on Jira pages read in one call, so a bad response can't loop forever. A search
# that reaches its bound returns what it has with a continuation token, so nothing is lost.
MAX_SEARCH_PAGES = 20
MAX_COMMENT_PAGES = 50
MAX_FIELD_PAGES = 10

# How a Jira failure on a read maps to the interface. Reads are safe to retry.
_READ_KINDS: dict[str, TicketingErrorKind] = {
    "authentication": "authentication",
    "permission": "permission",
    "rate_limited": "rate_limited",
    "bad_request": "rejected",
    "not_found": "rejected",
    "server_error": "unavailable",
    "not_sent": "unavailable",
    "no_response": "unavailable",
}
# For a create, only a failure before sending is certain; anything after it is uncertain.
_CREATE_KINDS: dict[str, TicketingErrorKind] = {
    **_READ_KINDS,
    "server_error": "uncertain",
    "no_response": "uncertain",
}


class _Malformed(ValueError):
    """A Jira response didn't have the expected shape."""


@dataclass(frozen=True)
class JiraFields:
    """The custom field IDs on this site, such as "customfield_10045"."""

    email: str
    category: str
    reference: str


def _cf_number(field_id: str) -> str:
    """The number JQL's `cf[...]` syntax needs for a custom field ID."""
    return field_id.removeprefix("customfield_")


def _converted(exc: JiraError, kinds: dict[str, TicketingErrorKind]) -> TicketingError:
    return TicketingError(kinds[exc.kind], str(exc), retry_after=exc.retry_after)


def jql_phrase(value: str) -> str:
    """A JQL string literal holding a quoted phrase, for a text-field `~` search."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"\\"{escaped}\\""'


def _timestamp(value: Any) -> datetime:
    """A Jira timestamp such as "2026-11-02T19:10:45.123+0530"; always timezone-aware."""
    if not isinstance(value, str):
        raise _Malformed("timestamp")
    for layout in ("%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(value, layout)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise _Malformed("timestamp") from None
    if parsed.tzinfo is None:
        raise _Malformed("timestamp without a timezone")
    return parsed


def _fields(issue: Any) -> dict[str, Any]:
    if not isinstance(issue, dict) or not isinstance(issue.get("fields"), dict):
        raise _Malformed("issue")
    return issue["fields"]


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def adf(text: str) -> dict[str, Any]:
    """Plain text as an Atlassian Document Format document, one paragraph per text block."""
    content = []
    for paragraph in (p.strip() for p in text.split("\n\n")):
        if not paragraph:
            continue
        nodes: list[dict[str, Any]] = []
        for i, line in enumerate(paragraph.split("\n")):
            if i:
                nodes.append({"type": "hardBreak"})
            if line:
                nodes.append({"type": "text", "text": line})
        content.append({"type": "paragraph", "content": nodes})
    return {"type": "doc", "version": 1, "content": content}


def adf_text(node: Any) -> str:
    """The plain text of an Atlassian Document Format node."""
    if not isinstance(node, dict):
        return ""
    if node.get("type") == "text":
        return str(node.get("text", ""))
    if node.get("type") == "hardBreak":
        return "\n"
    children = node.get("content")
    text = "".join(adf_text(c) for c in children) if isinstance(children, list) else ""
    block = node.get("type") in {"paragraph", "heading", "listItem", "codeBlock", "blockquote"}
    return text + "\n" if block else text


class JiraTicketing:
    """The Jira adapter. Build it with `connect`; `close` closes the client it was given."""

    def __init__(
        self, client: JiraClient, project_key: str, issue_type_id: str, fields: JiraFields
    ) -> None:
        self._client = client
        self._project_key = project_key
        self._issue_type_id = issue_type_id
        self._fields = fields
        self._browse_url = f"{client.base_url}/browse/"

    @classmethod
    def connect(cls, client: JiraClient, project_key: str) -> "JiraTicketing":
        """Check the login, then find the Task work type and the custom fields by name, or fail
        naming what's missing. The login comes first: with a wrong token, Jira answers project
        lookups with 404, which would otherwise look like a configuration problem."""
        if not _PROJECT_KEY.fullmatch(project_key):
            raise TicketingError("misconfigured", "invalid Jira project key")
        _confirm_login(client)
        try:
            types = _logged(
                "connect",
                lambda: client.get(f"/rest/api/3/issue/createmeta/{project_key}/issuetypes"),
            )
            task = next(
                (t for t in page_values(types, "issueTypes") if _is_task(t)),
                None,
            )
            if task is None:
                raise TicketingError("misconfigured", f'no "{ISSUE_TYPE}" work type')
            fields = _create_fields(client, project_key, str(task["id"]))
        except JiraError as exc:
            if exc.kind == "not_found":
                raise TicketingError("misconfigured", "unknown Jira project") from None
            raise _converted(exc, _READ_KINDS) from None
        by_name = {f.get("name"): f for f in fields if isinstance(f, dict)}
        missing = [
            name
            for name in (EMAIL_FIELD, CATEGORY_FIELD, REFERENCE_FIELD)
            if not isinstance(by_name.get(name, {}).get("fieldId"), str)
        ]
        if missing:
            raise TicketingError("misconfigured", "missing Task fields: " + ", ".join(missing))
        allowed = by_name[CATEGORY_FIELD].get("allowedValues") or []
        if not {"IT", "HR"} <= {v.get("value") for v in allowed if isinstance(v, dict)}:
            raise TicketingError("misconfigured", f'"{CATEGORY_FIELD}" needs the values IT and HR')
        ids = JiraFields(
            email=by_name[EMAIL_FIELD]["fieldId"],
            category=by_name[CATEGORY_FIELD]["fieldId"],
            reference=by_name[REFERENCE_FIELD]["fieldId"],
        )
        return cls(client, project_key, str(task["id"]), ids)

    @property
    def project_key(self) -> str:
        return self._project_key

    def close(self) -> None:
        self._client.close()

    # --- the Ticketing interface ----------------------------------------------------------

    def create_ticket(self, ticket: NewTicket) -> CreatedTicket:
        """Create the Ticket once. Never retried: an unknown outcome raises `uncertain`."""
        body = {
            "fields": {
                "project": {"key": self._project_key},
                "issuetype": {"id": self._issue_type_id},
                "summary": ticket.summary,
                "description": adf(ticket.description),
                "priority": {"name": TO_JIRA_PRIORITY[ticket.priority]},
                self._fields.email: normalise_email(ticket.email),
                self._fields.category: {"value": ticket.category},
                self._fields.reference: ticket.reference,
            }
        }
        try:
            created = _logged("create", lambda: self._client.post("/rest/api/3/issue", body))
        except JiraError as exc:
            raise _converted(exc, _CREATE_KINDS) from None
        key = created.get("key") if isinstance(created, dict) else None
        if not isinstance(key, str) or not is_ticket_key(key, self._project_key):
            # Jira accepted the request, so the Ticket may exist: reconcile, never resubmit.
            raise TicketingError("uncertain", "create response had no valid Ticket key")
        return CreatedTicket(key, self._browse_url + key)

    def find_by_email(
        self, email: str, *, page: str | None = None, page_size: int = 20
    ) -> TicketPage:
        wanted = normalise_email(email)
        field = self._fields.email
        jql = (
            f"project = {self._project_key} AND cf[{_cf_number(field)}] ~ "
            f"{jql_phrase(wanted)} ORDER BY updated DESC, key DESC"
        )
        matches: list[TicketSummary] = []
        next_page: str | None = None
        for issues, after in self._search(jql, [field], page_size, page):
            next_page = after
            for issue in issues:
                if normalise_email(_text(_fields(issue).get(field))) == wanted:
                    matches.append(self._summary(issue))
            if len(matches) >= page_size:
                break
        if not matches:
            _confirm_login(self._client)  # an empty search may really be a failed login
        return TicketPage(tuple(matches), next_page)

    def find_by_reference(self, reference: str) -> TicketSummary | None:
        wanted = reference.strip()
        field = self._fields.reference
        jql = f"project = {self._project_key} AND cf[{_cf_number(field)}] ~ {jql_phrase(wanted)}"
        for issues, _ in self._search(jql, [field], 50, None):
            for issue in issues:
                if _text(_fields(issue).get(field)) == wanted:
                    return self._summary(issue)
        _confirm_login(self._client)  # "not found" must never hide a failed login (ADR-0004)
        return None

    def get_ticket(self, key: str, email: str) -> TicketDetails | None:
        issue = self._owned_issue(key, email)
        if issue is None:
            return None
        try:
            fields = _fields(issue)
            status = fields.get("status") or {}
            status_key = (status.get("statusCategory") or {}).get("key", "unknown")
            status_category: StatusCategory = (
                status_key if status_key in _KNOWN_STATUS_CATEGORIES else "unknown"
            )
            category_value = (fields.get(self._fields.category) or {}).get("value")
            category: Category | None = category_value if category_value in ("IT", "HR") else None
            priority_name = (fields.get("priority") or {}).get("name", "")
            return TicketDetails(
                key=key,
                title=_text(fields.get("summary")),
                status=_text(status.get("name")) or "Unknown",
                status_category=status_category,
                category=category,
                priority=FROM_JIRA_PRIORITY.get(priority_name),
                created=_timestamp(fields.get("created")),
                updated=_timestamp(fields.get("updated")),
                url=self._browse_url + key,
            )
        except (_Malformed, AttributeError):
            raise TicketingError("unavailable", "unexpected Jira response") from None

    def get_employee_updates(self, key: str, email: str) -> tuple[EmployeeUpdate, ...] | None:
        if self._owned_issue(key, email) is None:
            return None
        updates: list[EmployeeUpdate] = []
        start = 0
        for _ in range(MAX_COMMENT_PAGES):
            page = self._read(
                "get_updates",
                lambda start=start: self._client.get(
                    f"/rest/api/3/issue/{key}/comment",
                    {"startAt": start, "maxResults": 100, "orderBy": "created"},
                ),
            )
            comments = page_values(page, "comments")
            try:
                for comment in comments:
                    if comment.get("visibility"):  # restricted to a role or group: internal
                        continue
                    text = employee_update_text(adf_text(comment.get("body")))
                    if text is not None:
                        updates.append(EmployeeUpdate(_timestamp(comment.get("created")), text))
            except (_Malformed, AttributeError):
                raise TicketingError("unavailable", "unexpected Jira response") from None
            start += len(comments)
            total = page.get("total") if isinstance(page, dict) else None
            done = not comments or (isinstance(total, int) and start >= total)
            if done or (isinstance(page, dict) and page.get("isLast") is True):
                return tuple(sorted(updates, key=lambda u: u.created))
        raise TicketingError("unavailable", "too many comment pages")

    # --- helpers ---------------------------------------------------------------------------

    def _summary(self, issue: dict[str, Any]) -> TicketSummary:
        try:
            fields = _fields(issue)
            key = issue.get("key")
            if not isinstance(key, str) or not is_ticket_key(key, self._project_key):
                raise _Malformed("key")
            return TicketSummary(
                key,
                _text(fields.get("summary")),
                _text((fields.get("status") or {}).get("name")) or "Unknown",
                _timestamp(fields.get("updated")),
                self._browse_url + key,
            )
        except (_Malformed, AttributeError):
            raise TicketingError("unavailable", "unexpected Jira response") from None

    def _owned_issue(self, key: str, email: str) -> dict[str, Any] | None:
        if not is_ticket_key(key, self._project_key):
            return None  # never put a malformed key into a URL
        f = self._fields
        wanted = normalise_email(email)
        try:
            issue = _logged(
                "get_ticket",
                lambda: self._client.get(
                    f"/rest/api/3/issue/{key}",
                    {"fields": f"summary,status,created,updated,priority,{f.email},{f.category}"},
                ),
            )
        except JiraError as exc:
            if exc.kind == "not_found":
                _confirm_login(self._client)  # a failed login also gives 404
                return None
            raise _converted(exc, _READ_KINDS) from None
        try:
            stored = normalise_email(_text(_fields(issue).get(f.email)))
        except _Malformed:
            raise TicketingError("unavailable", "unexpected Jira response") from None
        return issue if wanted and stored == wanted else None

    def _search(
        self, jql: str, extra_fields: list[str], page_size: int, token: str | None
    ) -> Iterator[tuple[list[dict[str, Any]], str | None]]:
        """Pages of a JQL search as (issues, next-page token), at most `MAX_SEARCH_PAGES`."""
        for _ in range(MAX_SEARCH_PAGES):
            body: dict[str, Any] = {
                "jql": jql,
                "fields": ["summary", "status", "updated", *extra_fields],
                "maxResults": page_size,
            }
            if token:
                body["nextPageToken"] = token
            result = self._read(
                "search", lambda body=body: self._client.post("/rest/api/3/search/jql", body)
            )
            if not isinstance(result, dict):
                raise TicketingError("unavailable", "unexpected Jira response")
            after = result.get("nextPageToken")
            token = after if result.get("isLast") is False and isinstance(after, str) else None
            yield page_values(result, "issues"), token
            if token is None:
                return

    def _read(self, action: str, request: Callable[[], Any]) -> Any:
        try:
            return _logged(action, request)
        except JiraError as exc:
            raise _converted(exc, _READ_KINDS) from None


def _is_task(issue_type: Any) -> bool:
    return isinstance(issue_type, dict) and issue_type.get("name") == ISSUE_TYPE


def _create_fields(client: JiraClient, project_key: str, issue_type_id: str) -> list[Any]:
    fields: list[Any] = []
    path = f"/rest/api/3/issue/createmeta/{project_key}/issuetypes/{issue_type_id}"
    for _ in range(MAX_FIELD_PAGES):
        start = len(fields)
        page = _logged(
            "connect", lambda start=start: client.get(path, {"startAt": start, "maxResults": 100})
        )
        batch = page_values(page, "fields")
        fields += batch
        total = page.get("total") if isinstance(page, dict) else None
        if not batch or not isinstance(total, int) or len(fields) >= total:
            break
    return fields


def _confirm_login(client: JiraClient) -> None:
    """Raise `authentication` if the login fails; other failures are reported as on a read."""
    try:
        _logged("check_login", lambda: client.get("/rest/api/3/myself"))
    except JiraError as exc:
        raise _converted(exc, _READ_KINDS) from None


def _logged(action: str, request: Callable[[], Any]) -> Any:
    """Run one Jira call and log its outcome (no content, D-11)."""
    started = time.perf_counter()
    outcome, error_type = "ok", None
    try:
        return request()
    except JiraError as exc:
        outcome, error_type = "error", exc.kind
        raise
    finally:
        log_event(
            "ticketing_call",
            component="jira",
            ticket_action=action,
            outcome=outcome,
            error_type=error_type,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
        )
