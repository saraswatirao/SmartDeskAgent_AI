"""A thin Jira Cloud REST client (ADR-0001, ADR-0004, D-12).

Direct REST calls with an account email and API token (basic auth), an explicit timeout and no
automatic retries: retrying a create could duplicate a Ticket, so retry decisions belong to the
callers (ADR-0004). Errors are mapped to a small set of kinds. Their messages never contain
response bodies or query strings, because searches carry Employee emails and bodies may echo
Ticket content (D-11, D-16).

Network failures are split by whether the request could have reached Jira:
- `not_sent`: the connection was never made (refused, DNS failure, connect or pool timeout,
  proxy error), so Jira certainly did nothing;
- `no_response`: the request may have been received (read or write timeout, dropped
  connection, unreadable reply), so the outcome is unknown.
"""

from typing import Any, Literal

import httpx2

from smartdesk.config import JiraSettings

JiraErrorKind = Literal[
    "authentication",  # 401: missing or invalid credentials
    "permission",  # 403: the account can't do this
    "not_found",  # 404: unknown project, issue or endpoint (or a failed login: see jira.py)
    "rate_limited",  # 429
    "bad_request",  # other 4xx: the request was rejected (for example an unknown field)
    "server_error",  # 5xx: Jira failed; it may or may not have processed the request
    "not_sent",  # no connection was made
    "no_response",  # sent, but no usable reply
]

# Failures that happen before any byte of the request can reach Jira.
_NOT_SENT = (
    httpx2.ConnectError,
    httpx2.ConnectTimeout,
    httpx2.PoolTimeout,
    httpx2.ProxyError,
    httpx2.UnsupportedProtocol,
    httpx2.LocalProtocolError,
)


class JiraError(Exception):
    def __init__(self, kind: JiraErrorKind, method: str, path: str, status: int | None) -> None:
        self.kind = kind
        self.status = status
        self.retry_after: float | None = None
        code = f"HTTP {status}" if status is not None else "no HTTP status"
        super().__init__(f"Jira request failed: {kind} ({code}) for {method} {path}")


def _kind(status: int) -> JiraErrorKind:
    match status:
        case 401:
            return "authentication"
        case 403:
            return "permission"
        case 404:
            return "not_found"
        case 429:
            return "rate_limited"
        case _ if status >= 500:
            return "server_error"
        case _:
            return "bad_request"


def page_values(payload: Any, *keys: str) -> list[Any]:
    """The list in a paged Jira response, whichever key this endpoint uses."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in (*keys, "values"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


class JiraClient:
    def __init__(
        self, settings: JiraSettings, *, transport: httpx2.BaseTransport | None = None
    ) -> None:
        self.base_url = settings.base_url
        self._http = httpx2.Client(
            base_url=settings.base_url,
            auth=(settings.email, settings.api_token.get_secret_value()),
            headers={"Accept": "application/json"},
            timeout=settings.timeout_seconds,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._request("GET", path, params=params)

    def post(self, path: str, body: dict[str, Any]) -> Any:
        return self._request("POST", path, json=body)

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._http.request(method, path, **kwargs)
        except _NOT_SENT:
            raise JiraError("not_sent", method, path, None) from None
        except httpx2.HTTPError:
            raise JiraError("no_response", method, path, None) from None
        if response.status_code >= 400:
            error = JiraError(_kind(response.status_code), method, path, response.status_code)
            retry_after = response.headers.get("Retry-After", "")
            if retry_after.isdigit():
                error.retry_after = float(retry_after)
            raise error
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            raise JiraError("no_response", method, path, response.status_code) from None
