<p align="center">
  <strong>Overview</strong> &nbsp; | &nbsp;
  <a href="docs/architecture-and-configuration.md">Architecture &amp; Configuration</a> &nbsp; | &nbsp;
  <a href="docs/setup-and-deployment.md">Setup &amp; Deployment</a> &nbsp; | &nbsp;
  <a href="docs/evaluation.md">Evaluation</a>
</p>

---

<a id="overview"></a>

<p><strong>SmartDesk AI</strong></p>

SmartDesk AI is an employee help desk assistant for **NovaTech Solutions**. It gives employees one place to get help with IT issues, HR policies, onboarding, and payroll questions.

Employees can:

- **Get clear answers:** find company guidance with links to the supporting policies and instructions.
- **Request support:** turn an unresolved issue into a Jira ticket, then review, edit, and confirm submission to the support team for resolution.
- **Follow progress:** check ticket status and read updates from the support team.
- **Continue later:** return to a saved conversation without starting over.

<a id="features"></a>

<details open>
<summary><strong>Features</strong></summary>

| Feature | What it does |
| --- | --- |
| Answers with sources | Answers IT, HR, onboarding, and payroll questions using company documents, with links to supporting guidance. |
| In-app source viewer | Opens supporting policies and instructions alongside the conversation. |
| Follow-up questions | Uses conversation context so employees can ask follow-up questions without repeating the background. |
| Support ticket preparation | Prepares a Jira ticket from the employee’s issue, including the contact email, summary, description, category, and priority. |
| Review before submission | Lets employees review, edit, or cancel a draft. Creates the ticket only after explicit confirmation. |
| Ticket tracking | Lists the employee’s tickets and shows each ticket’s current status and support updates. |
| Saved conversations | Lets employees return to previous conversations and continue where they left off. |
| Employee sign-in | Provides individual accounts and restricts saved conversations and ticket lookup to the signed-in employee. |
| Answer feedback | Lets employees rate answers and leave feedback about their experience. |
| Quality evaluation | Measures routing, retrieval, and answer quality, with saved results available for review. |

</details>

<a id="technology-stack"></a>

<details open>
<summary><strong>Technology stack</strong></summary>

| Component | Technology and purpose |
| --- | --- |
| Language | **Python** — application logic and integrations |
| UI | **Streamlit and CSS** — employee sign-in, chat, source viewing, ticket management, and evaluation screens |
| Workflow | **LangGraph with IT and HR specialist agents** — request routing and multi-turn conversation workflows |
| Language model | **OpenAI `gpt-4o-mini`** — intent classification, answering questions, and preparing ticket drafts |
| Embeddings | **OpenAI `text-embedding-3-small`** — semantic representations of questions and knowledge-base passages |
| Vector store | **Qdrant** — storage and search for dense and sparse knowledge-base vectors |
| Keyword search | **FastEmbed `Qdrant/bm25`** — keyword matching, combined with semantic search through weighted reciprocal rank fusion |
| Reranking | **`BAAI/bge-reranker-base`** — local CPU reranking of retrieved passages before answer generation |
| Configuration | **pydantic-settings and YAML** — environment settings and structured configuration |
| Validation | **Pydantic** — validation of structured model responses, routing decisions, and ticket data |
| Ticketing | **Jira Cloud REST API** — confirmed ticket creation, employee ticket lookup, status tracking, and support updates |
| Storage | **SQLite** — persistent accounts, sessions, conversations, ticket-creation records, feedback, and evaluation results |
| Authentication | **Python `hashlib.scrypt`** — password hashing for locally managed employee accounts |
| Observability and evaluation | **LangSmith** — workflow tracing and evaluation of routing, retrieval, and answer quality |
| Packaging | **uv and `uv.lock`** — dependency management and reproducible installation |
| Deployment | **Docker Compose on AWS EC2** — application hosting, persistent storage, and container health checks |
| Code checks | **pytest, Streamlit AppTest, Ruff, and Pyright** — testing, UI checks, linting, formatting, and type checking |

</details>

<a id="architecture"></a>

<details open>
<summary><strong>Architecture Overview</strong></summary>

SmartDesk's architecture has six main parts:

1. **Employee interface — Streamlit**
   Employees sign in, ask questions, review ticket drafts, and check support updates.

2. **Application service**
   Connects the interface to the rest of the system. It manages the employee's conversation, account context, and saved history.

3. **Workflow coordinator — LangGraph**
   Identifies what the employee needs: a knowledge-base answer, ticket creation, ticket status, or a clarification. It routes IT and HR questions to the appropriate specialist agents.

4. **Knowledge answering**
   Searches company documents using semantic and keyword search, combines the results, and reranks the passages. The model uses that evidence to prepare an answer with citations. Coverage checks determine whether to answer fully, give a partial answer, or offer support.

5. **Ticket operations — Jira**
   Prepares an editable draft from the conversation. A confirmation gate requires employee approval before creating the ticket. A persistent creation ledger helps prevent duplicate submissions. Ticket lookup uses the signed-in employee's email to retrieve their tickets and updates.

6. **Storage and monitoring**
   Qdrant stores searchable knowledge-base vectors. SQLite stores accounts, conversations, feedback, and ticket-creation records. LangSmith provides workflow traces and evaluation results.

Before employees ask questions, a separate **ingestion process** reads the company documents, splits them into meaningful passages, generates embeddings, and builds the search index.

![SmartDesk components and data flow](docs/architecture/smartdesk-architecture.png)

</details>

<a id="project-structure"></a>

<details open>
<summary><strong>Project Structure</strong></summary>

```text
SmartDeskAgent_AI/
|-- src/smartdesk/
|   |-- ui/                 # Streamlit screens and components
|   |-- app/                # Application service and dependency setup
|   |-- orchestrator/       # LangGraph workflow and conversation routing
|   |-- agents/             # IT and HR specialist agents
|   |-- answering/          # Answer generation, coverage, and citation checks
|   |-- kb/                 # Document loading and chunking
|   |-- retrieval/          # Qdrant indexing, hybrid search, and reranking
|   |-- drafting/           # Ticket drafts, confirmation, and creation ledger
|   |-- ticketing/          # Jira integration and mock adapter
|   |-- status/             # Ticket lookup and status responses
|   |-- llm/                # Model clients, retries, and fallback
|   |-- observability/      # Logging and LangSmith tracing
|   |-- evaluation/         # Evaluation execution and scoring
|   |-- tools/              # Indexing, account, and evaluation commands
|-- knowledge-base/
|   |-- documents/          # Company policy and support documents
|-- evaluation/             # Evaluation datasets and reports
|-- tests/                  # Automated tests
|-- docs/                   # Architecture, deployment, and design decisions
|-- .env.example            # Environment configuration template
|-- Dockerfile              # Container image definition
|-- compose.yaml            # Docker Compose configuration
|-- pyproject.toml          # Project metadata and dependencies
|-- uv.lock                 # Locked dependency versions
```

</details>

<a id="submission-demo-the-three-core-flows"></a>

<details open>
<summary><strong>Demo</strong></summary>

[**Watch the SmartDesk AI demo**](https://drive.google.com/file/d/1v93po0VHoQNlTaHnyC5Fw7Pi2DZC7Scs/view?usp=sharing)

The walkthrough demonstrates:

1. **Answers with sources:** company-policy guidance, the supporting document, and a follow-up using conversation context.
2. **Confirmed ticket creation:** a support offer, draft review, employee confirmation, and the created issue in live Jira.
3. **Ticket tracking:** a Jira status change and the updated status in SmartDesk.

It also introduces saved conversations, Discover SmartDesk, LangSmith traces, and saved evaluation results.

</details>
