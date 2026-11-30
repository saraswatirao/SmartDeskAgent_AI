# Jira Setup for Local Evaluation

Use your own Jira Cloud site and a project where you are authorized to create test tickets. SmartDesk uses the Jira REST API directly; no MCP server is required. Mock mode can demonstrate the UI, but live Jira mode is needed to demonstrate external ticket creation and status retrieval.

## 1. Prepare the project

Enable a work/issue type named exactly **Task** in the selected project. The adapter discovers this type by name.

Create the following fields and make them available on the **Task create form/screen** for that project. Field names and dropdown values must match exactly; field IDs are discovered automatically.

| Field name | Field type | Purpose |
| --- | --- | --- |
| `Employee Email` | Single-line text | Associates a ticket with the signed-in employee |
| `Support Category` | Single-select dropdown with `IT` and `HR` options | Categorizes the request |
| `SmartDesk Reference` | Single-line text | Reconciles creation attempts and helps prevent duplicate submissions |

Also make Summary, Description, and Priority available for Task creation. The adapter submits Jira priority names `Low`, `Medium`, `High`, and `Highest` (SmartDesk's Critical maps to Highest). Ensure these names are available in the project's priority scheme.

Avoid additional required creation fields unless Jira supplies their defaults: SmartDesk does not collect arbitrary project-specific required fields. Do not create duplicate custom fields with the same names in the Task metadata.

Jira's field-management screens vary by project type. The requirement is that the configured account can see these fields in the Task creation metadata, not merely that the fields exist somewhere on the site. See Atlassian's [field API documentation](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-fields/) and [issue creation documentation](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/).

## 2. Configure account access and credentials

The integration account needs access to browse the project, create Task issues, search and read tickets, and read the unrestricted comments intended for display. Issue-security rules must allow the account to view the relevant tickets. Atlassian documents Browse Projects and Create Issues as requirements for issue creation in its [REST API reference](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issues/).

Use a Jira Cloud API token compatible with direct site REST requests and HTTP Basic authentication using the account email. An Atlassian account password is not an API token. The current client sends requests to `https://your-site.atlassian.net/rest/api/3/...`; it does not implement an OAuth redirect flow or an `api.atlassian.com/ex/jira/...` gateway configuration. See [Atlassian's authentication guidance](https://developer.atlassian.com/cloud/jira/platform/basic-auth-for-rest-apis/).

Set these values in your private `.env`:

```dotenv
SMARTDESK_TICKETING_PROVIDER=jira
SMARTDESK_JIRA_BASE_URL=https://your-site.atlassian.net
SMARTDESK_JIRA_EMAIL=<integration-account-email>
SMARTDESK_JIRA_API_TOKEN=<api-token>
SMARTDESK_JIRA_PROJECT_KEY=<project-key>
```

The integration account authenticates API calls. The employee account created with `smartdesk.tools.create_user` supplies the ticket's `Employee Email`; these are separate identities. The Jira reporter alone is not SmartDesk's employee lookup field.

## 3. Inspect the connection and project metadata

For local Python setup:

```bash
uv run python -m smartdesk.tools.check_jira
```

For Docker after building the image:

```bash
docker compose run --rm smartdesk python -m smartdesk.tools.check_jira
```

This command reads authentication, project work types, creation fields, priorities, and statuses. It also deliberately checks that an invalid token is rejected. It does not create or modify tickets.

Confirm authentication passes, then inspect the listed **Task** fields for all three custom names and both category options. `V2 listed` means metadata was listed successfully; it is not a guarantee that every required field and priority has been configured. Starting SmartDesk in Jira mode separately validates the Task type and required custom fields/options. A successful connection check does not prove that an actual ticket can be created.

## 4. Manually verify the live workflows

1. Sign in with the employee account you created locally.
2. Describe a test issue and ask for a ticket. Review the draft's email, summary, description, category, and priority.
3. Confirm creation explicitly. Verify the returned Jira ID/link opens the created ticket and that its Employee Email field matches the signed-in account.
4. Open **My tickets** and select the ticket. Change its status in Jira using an authorized support account, then request a fresh lookup in SmartDesk.
5. With multiple tickets for that employee, verify listing and selection. With a separate employee account that has no matching tickets, verify the empty state.

These steps create real test issues only when you confirm them. SmartDesk does not change Jira status or add support comments itself.

## 5. Display a support update

Post an unrestricted Jira comment beginning with this marker:

```text
[Employee update] We are reviewing the issue and will share the next steps shortly.
```

Refresh the ticket lookup in SmartDesk. The marker is stripped from the displayed comment. Unmarked comments and comments with Jira visibility restrictions are not returned by the adapter.

The marker is a **demo visibility convention**, not a Jira security boundary. Do not use it to publish confidential information. The person posting this example needs Jira comment permissions; the SmartDesk integration itself only needs to read the allowed updates.

## Common setup errors

- **Authentication failure:** check token validity, account email, site URL, and account access. Do not paste tokens into screenshots or logs.
- **No Task work type:** enable a type named `Task` for the project.
- **Missing Task fields:** expose the three named fields on the selected Task creation screen/context.
- **Category options missing:** configure exact `IT` and `HR` options for Support Category.
- **Creation rejected:** inspect required creation fields, priority names, and create permissions. A successful metadata listing is not a write-permission test.
- **No matching tickets:** check the ticket's Employee Email field, not only its reporter or assignee.
- **No support updates:** confirm the comment starts with `[Employee update]`, is unrestricted, and that the lookup was refreshed.

Implementation: [Jira adapter](../src/smartdesk/ticketing/jira.py), [REST client](../src/smartdesk/ticketing/jira_client.py), and [connection checker](../src/smartdesk/tools/check_jira.py).
