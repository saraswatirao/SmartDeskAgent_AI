"""On-demand, read-only Jira connection check (ticket 04, ADR-0001 V1 and V2).

Usage:
    uv run python -m smartdesk.tools.check_jira

Reads the SMARTDESK_JIRA_* settings from the environment or `.env`. Never prints the token, the
account email or the account's name. It only reads: nothing is created or changed in Jira.

- V1: an authenticated "current user" call succeeds, and a deliberately wrong token fails with
  a clear authentication error.
- V2: lists the project's work types, the fields on each create form (with their types and
  allowed values), the priorities and the workflow statuses, so the email, Category and
  SmartDesk Reference mechanisms can be chosen.
"""

import sys
from dataclasses import replace
from typing import Any

from pydantic import SecretStr

from smartdesk.config import ConfigurationError, JiraSettings, load_settings
from smartdesk.ticketing.jira_client import JiraClient, JiraError, page_values


def _v1(jira: JiraSettings) -> bool:
    print("V1 Authentication")
    client = JiraClient(jira)
    try:
        me = client.get("/rest/api/3/myself")
        print(f"  current user call: OK (account type: {me.get('accountType', 'unknown')})")
    except JiraError as exc:
        print(f"  current user call: FAILED ({exc})")
        return False
    finally:
        client.close()
    wrong = JiraClient(replace(jira, api_token=SecretStr("deliberately-wrong-token")))
    try:
        wrong.get("/rest/api/3/myself")
        print("  wrong token: UNEXPECTEDLY ACCEPTED")
        return False
    except JiraError as exc:
        ok = exc.kind == "authentication"
        print(f"  wrong token: {'rejected as authentication error' if ok else exc}")
        return ok
    finally:
        wrong.close()


def _field_line(field: dict[str, Any]) -> str:
    schema = field.get("schema", {})
    kind = schema.get("type", "?")
    if schema.get("items"):
        kind += f"[{schema['items']}]"
    custom = schema.get("custom")
    allowed = [v.get("value") or v.get("name") for v in field.get("allowedValues", [])]
    parts = [
        f"{field.get('name')!s:<24}",
        f"id={field.get('fieldId') or field.get('key')}",
        f"type={kind}",
    ]
    if custom:
        parts.append(f"custom={custom.rsplit(':', 1)[-1]}")
    if field.get("required"):
        parts.append("REQUIRED")
    if allowed:
        parts.append(f"values={allowed}")
    return "    " + "  ".join(parts)


def _v2(jira: JiraSettings) -> bool:
    print(f"\nV2 Project setup ({jira.project_key})")
    client = JiraClient(jira)
    key = jira.project_key
    try:
        project = client.get(f"/rest/api/3/project/{key}")
        style = project.get("style", "unknown")
        managed = {"next-gen": "team-managed", "classic": "company-managed"}.get(style, style)
        print(f"  project: {project.get('name')} (key {project.get('key')}, {managed})")

        types = page_values(
            client.get(f"/rest/api/3/issue/createmeta/{key}/issuetypes"), "issueTypes", "values"
        )
        for issue_type in types:
            print(f"\n  Work type: {issue_type.get('name')} (id {issue_type.get('id')})")
            fields = page_values(
                client.get(
                    f"/rest/api/3/issue/createmeta/{key}/issuetypes/{issue_type.get('id')}",
                    {"maxResults": 100},
                ),
                "fields",
                "values",
            )
            for field in fields:
                print(_field_line(field))

        priorities = page_values(client.get("/rest/api/3/priority/search"), "values")
        print(f"\n  Priorities: {[p.get('name') for p in priorities]}")

        print("  Statuses by work type:")
        for entry in page_values(client.get(f"/rest/api/3/project/{key}/statuses"), "values"):
            names = [
                f"{s.get('name')} ({s.get('statusCategory', {}).get('key', '?')})"
                for s in entry.get("statuses", [])
            ]
            print(f"    {entry.get('name')}: {names}")
        return True
    except JiraError as exc:
        print(f"  FAILED ({exc})")
        return False
    finally:
        client.close()


def main() -> int:
    try:
        jira = load_settings(check_provider=False).jira()
    except ConfigurationError as exc:
        print(exc)
        return 2
    print(f"Jira site: {jira.base_url}\n")
    v1 = _v1(jira)
    v2 = _v2(jira) if v1 else False
    print(f"\nResult: V1 {'PASS' if v1 else 'FAIL'}, V2 {'listed' if v2 else 'FAIL'}")
    return 0 if v1 and v2 else 1


if __name__ == "__main__":
    sys.exit(main())
