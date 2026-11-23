# SmartDesk AI

SmartDesk AI is an employee help desk assistant for **NovaTech Solutions**. It gives employees one place to get help with IT issues, HR policies, onboarding, and payroll questions.

Employees can:

- **Get clear answers:** find company guidance with links to the supporting policies and instructions.
- **Request support:** turn an unresolved issue into a Jira ticket, then review, edit, and confirm submission to the support team for resolution.
- **Follow progress:** check ticket status and read updates from the support team.
- **Continue later:** return to a saved conversation without starting over.

## Navigation

- [Setup](#run-locally) · [Sign-in](#4-create-an-employee-account) · [Run](#5-start-smartdesk)
- [Architecture](#architecture) · [Hybrid RAG](#hybrid-rag) · [Knowledge base](#knowledge-base-and-chunking)
- [Deployment](#deploy-to-aws-ec2) · [Evaluation results](#evaluation-and-results)
- [Demo walkthrough](#submission-demo-the-three-core-flows) · [Limitations](#limitations) · [Troubleshooting](#troubleshooting)

## Features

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

## Technology stack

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

## Architecture

<details open>
<summary><strong>4.a Architecture Overview</strong></summary>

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

The three main paths are:

| Employee need | Path |
| --- | --- |
| Ask a question | Interface → workflow coordinator → specialist agent → knowledge search → answer with sources |
| Create a ticket | Interface → draft → employee review and confirmation → Jira → ticket ID and link |
| Check progress | Interface → employee email lookup → Jira → ticket list, status, and updates |

See the [architecture documentation](docs/architecture/smartdesk-architecture.md) and [architecture decisions](docs/adr/).

![SmartDesk components and data flow](docs/architecture/smartdesk-architecture.png)

</details>

<details>
<summary><strong>4.b High-Level Design</strong></summary>

```mermaid
flowchart TB
    Input(["Employee input · Streamlit"])

    subgraph Graph["LangGraph StateGraph"]
        Router["Orchestrator<br/>classify() · route()<br/>Intent, domain and conversation context"]

        HR["HR agent<br/>screen() · handle()<br/>answer_question() · confidential()"]
        IT["IT agent<br/>triage() · handle()<br/>answer_question()"]
        Mixed["Mixed-domain handling<br/>answer_mixed()<br/>Calls both specialists"]
        Reply["Response assembly<br/>Combine answers and citations"]

        Router -->|HR| HR
        Router -->|IT| IT
        Router -->|IT + HR| Mixed
        HR --> Reply
        IT --> Reply
        Mixed --> Reply
    end

    Input --> Router

    subgraph Services["Knowledge and ticket services"]
        KB["Knowledge-answering engine<br/>answer()<br/>Hybrid search · BGE reranking<br/>Coverage and citation checks"]

        Draft["Ticket drafting<br/>ticket_request()<br/>Review · Edit · Cancel"]

        Gate["Confirmation gate<br/>confirm() · reconcile()<br/>Create only after employee approval"]

        Status["Ticket lookup<br/>find_by_email()<br/>get_ticket()<br/>get_employee_updates()"]
    end

    HR -.-> KB
    IT -.-> KB
    Mixed -.-> KB
    KB <--> Qdrant[("Qdrant<br/>IT and HR knowledge index")]

    Router -->|Ticket request| Draft
    Draft -->|Employee confirms| Gate
    Router -->|Status request| Status
    Gate --> Jira[("Jira Cloud")]
    Status <--> Jira
    Gate <--> Ledger[("SQLite<br/>Creation ledger")]

    Reply --> Output(["Employee response"])
    Draft --> Output
    Gate --> Output
    Status --> Output
```

Solid arrows show the main flow; dotted arrows show knowledge-service calls. The mixed-domain box represents calling both specialists and combining their results, without implying parallel execution.

</details>

<a id="hybrid-rag"></a>

<details>
<summary><strong>4.c Hybrid RAG</strong></summary>

With the hybrid/BGE configuration enabled, SmartDesk combines semantic search and keyword matching before generating an answer:

```mermaid
flowchart LR
    Query["Employee question"]

    Dense["Dense search<br/>OpenAI text-embedding-3-small<br/>Cosine similarity"]
    Sparse["Keyword search<br/>FastEmbed Qdrant/bm25<br/>BM25 with IDF"]

    Fusion["Weighted Reciprocal Rank Fusion<br/>Combine dense and keyword rankings"]

    Rerank["Cross-encoder reranking<br/>BAAI/bge-reranker-base<br/>Runs locally on CPU"]

    Gate{"Retrieval confidence gate<br/>Original dense cosine scores<br/>Minimum score: 0.35"}

    Generate["Answer generation<br/>OpenAI gpt-4o-mini<br/>Selected passages as evidence"]

    Validate["Citation and coverage checks"]

    Answer["Answer with sources"]
    Partial["Partial answer with sources<br/>Offer support for missing guidance"]
    Missing["No supported answer<br/>Offer support"]

    Query --> Dense
    Query --> Sparse
    Dense --> Fusion
    Sparse --> Fusion
    Fusion --> Rerank
    Rerank --> Gate

    Gate -->|Pass| Generate
    Gate -->|Fail or no passages| Missing

    Generate --> Validate
    Validate -->|Fully supported| Answer
    Validate -->|Partly supported| Partial
    Validate -->|Unsupported| Missing
```

Dense search finds semantically related passages. BM25 helps match exact policy terms and identifiers. Weighted reciprocal rank fusion combines their rankings; the local `BAAI/bge-reranker-base` cross-encoder then scores query–passage pairs and orders the shortlisted evidence for answer generation.

Reranker scores determine relevance order, while the original dense cosine scores remain the basis for the confidence gate. Citation and coverage checks provide additional grounding safeguards. The retrieval evaluation compares the individual stages; answer-quality evaluation checks the resulting answers.

Dense-only retrieval remains available. See [hybrid RAG configuration](#hybrid-retrieval) to enable Qdrant BM25 and local BGE reranking.

</details>

## Knowledge Base and Chunking

SmartDesk uses **34 company documents** covering IT support, HR policies, onboarding, and payroll. The source documents are available in [knowledge-base/documents](knowledge-base/documents/).

The documents are split into **318 searchable chunks** using headings and paragraph boundaries. Each section is processed separately so unrelated topics stay apart. Longer sections are divided into chunks targeting **1,500 characters**, with **one paragraph of overlap** to preserve context.

FAQ questions remain together with their answers. Individual paragraphs and FAQ entries are kept intact even when they exceed the target size. Each chunk retains its document title, section path, and source metadata so retrieved guidance can be traced to the original document.

Each chunk is stored as a **Qdrant point with a dense embedding vector**, producing **318 points in the dense collection**. Hybrid search also stores a BM25 sparse representation of the same chunks in a separate collection for keyword matching.

This approach helps preserve policy conditions, exceptions, and troubleshooting steps while allowing SmartDesk to retrieve relevant passages instead of entire documents.

## Run Locally

Run SmartDesk directly on your computer using Python and uv.

### Prerequisites

- **Git**
- **Python 3.12** and **uv**
- An **OpenAI API key**
- **Jira Cloud credentials** for live ticketing, or mock mode to try the workflows without Jira
- Internet access for dependency installation and API calls

### 1. Clone and install

```bash
git clone https://github.com/saraswatirao/SmartDeskAgent_AI.git
cd SmartDeskAgent_AI
uv sync --locked
```

### 2. Configure the environment

Copy the configuration template:

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
```

**macOS/Linux:**

```bash
cp .env.example .env
```

Edit `.env` and set:

```dotenv
SMARTDESK_LLM_PROVIDER=openai
OPENAI_API_KEY=<your-openai-api-key>
SMARTDESK_CHAT_MODEL=gpt-4o-mini
SMARTDESK_EMBEDDING_MODEL=text-embedding-3-small
```

Choose one ticketing mode:

**Live Jira ? creates and retrieves real tickets:**

```dotenv
SMARTDESK_TICKETING_PROVIDER=jira
SMARTDESK_JIRA_BASE_URL=https://your-site.atlassian.net
SMARTDESK_JIRA_EMAIL=<jira-service-account-email>
SMARTDESK_JIRA_API_TOKEN=<jira-api-token>
SMARTDESK_JIRA_PROJECT_KEY=<project-key>
```

**Mock ? try ticket workflows without Jira credentials:**

```dotenv
SMARTDESK_TICKETING_PROVIDER=mock
```

Mock tickets remain in memory and are cleared when the application restarts.

The default retrieval mode is dense search. To use the deployed hybrid-search and BGE-reranking configuration, follow [Hybrid RAG configuration](#hybrid-retrieval) before starting the app. The first hybrid startup downloads local model files and may take additional time.

### 3. Build the knowledge-base index

```bash
uv run python -m smartdesk.tools.ingest
```

This processes the included documents, generates embeddings, and builds the local Qdrant index. Embedding calls incur OpenAI charges. Rebuild the index after changing documents, the embedding model, or chunking settings.

### 4. Create an employee account

```bash
uv run python -m smartdesk.tools.create_user --email demo@novatech.example
```

Enter a **10?16-character password** when prompted. This employee account is separate from the Jira service account.

### 5. Start SmartDesk

```bash
uv run streamlit run src/smartdesk/ui/streamlit_app.py --server.address localhost
```

Open **http://localhost:8501** and sign in with the employee account you created. Knowledge-base answers use your OpenAI account; confirmed ticket creation uses the ticketing mode selected above.

## Run with Docker Compose

Run SmartDesk in a container without installing Python or uv on your computer.

### Prerequisites

- **Git**
- **Docker Desktop**, or Docker Engine with the Compose plugin
- An `.env` file configured with your own credentials, as described in [Run Locally](#2-configure-the-environment)

### 1. Clone the repository

Skip this step if you already cloned it.

```bash
git clone https://github.com/saraswatirao/SmartDeskAgent_AI.git
cd SmartDeskAgent_AI
```

### 2. Prepare persistent folders

**Windows PowerShell:**

```powershell
New-Item -ItemType Directory -Force var, eval-runs
```

**macOS/Linux:**

```bash
mkdir -p var eval-runs
```

These folders preserve application data and evaluation reports when the container is replaced. On Linux, ensure they are writable by the container user; see the [deployment guide](docs/docker-deployment.md) for permissions.

### 3. Build the image

```bash
docker compose build smartdesk
```

### 4. Build the knowledge-base index

```bash
docker compose run --rm smartdesk python -m smartdesk.tools.ingest
```

This makes paid OpenAI embedding calls. Skip ingestion if you already have a compatible index in `var/index`.

Stop any locally running SmartDesk instance before using the same index through Docker.

### 5. Create an employee account

```bash
docker compose run --rm smartdesk python -m smartdesk.tools.create_user --email demo@novatech.example
```

Enter a **10?16-character password** when prompted. Skip this step if the account already exists in the mounted database.

### 6. Start SmartDesk

```bash
docker compose up -d smartdesk
docker compose ps
```

Open **http://localhost:8501** and sign in.

To view logs:

```bash
docker compose logs --tail=100 smartdesk
```

To stop the application:

```bash
docker compose down
```

Your index, accounts, saved conversations, and other persistent data remain in the mounted folders.

## Tests

Run these commands from the repository root after installing dependencies with `uv sync --locked`:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
```

The tests use offline models and mocked integrations, so they do not require API credentials or create real Jira tickets. They cover routing, answer validation, ticket confirmation, account access, saved conversations, and UI behavior.

Live retrieval and answer-quality evaluations are separate. See [Evaluation and Results](#evaluation-and-results) for running them with your own API credentials.

## Switching Models

Configure the models in `.env`:

```dotenv
SMARTDESK_CHAT_MODEL=gpt-4o-mini
SMARTDESK_FALLBACK_MODEL=gpt-4o
SMARTDESK_EMBEDDING_MODEL=text-embedding-3-small
```

- **Chat model:** used for classification, answering, and ticket drafting.
- **Fallback model:** optional alternative when the primary chat model encounters a recoverable failure.
- **Embedding model:** converts questions and document passages into vectors for search.

Use model IDs supported by your OpenAI account. Restart the application after changing settings.

**Changing the embedding model requires rebuilding the knowledge-base index.** Stop the app before ingestion, rebuild the index, then restart. Changing only the chat or fallback model does not require reindexing.

## Deploy to AWS EC2

SmartDesk can be deployed on **AWS EC2 using Docker Compose**, with persistent storage for the knowledge-base index, employee accounts, saved conversations, and application records.

See the [AWS Deployment Guide](docs/docker-deployment.md) for server setup, configuration, building and running the container, SSH access, health checks, updates, and rollback.

The current deployment uses an SSH tunnel for access. A public HTTPS endpoint requires additional configuration.

## Usage

- **Ask a question:** enter an IT, HR, onboarding, or payroll question. Open a source to read the supporting company guidance.
- **Request support:** describe the issue, review and edit the ticket draft, then confirm submission. Nothing is sent before confirmation.
- **Track a ticket:** open **My tickets** and select **View** to see its status and support updates.
- **Continue a conversation:** open **Previous conversations** and select **Resume**.
- **Start fresh:** select **New conversation** to begin a separate chat.
- **Give feedback:** rate an answer using the thumbs buttons or select **Leave feedback** to add a comment.
- **Sign out:** end your login session. Saved conversations remain available for your next visit.

## Session and Feedback

Conversations are saved to the signed-in employee?s account and remain available after sign-out or a server restart. Select **Previous conversations ? Resume** to continue a saved chat. Resuming does not automatically submit a ticket; confirmation is still required.

Employees can rate individual answers and leave a conversation comment. Feedback is stored locally for review.

## Configuration

SmartDesk reads configuration from your local `.env` file. Use [.env.example](.env.example) as the template and keep credentials out of Git.

| Setting | Purpose |
| --- | --- |
| `SMARTDESK_LLM_PROVIDER` | Select `openai` for live answers or `offline` for development |
| `OPENAI_API_KEY` | Authenticate OpenAI requests |
| `SMARTDESK_CHAT_MODEL` | Model used for classification, answering, and ticket drafting |
| `SMARTDESK_FALLBACK_MODEL` | Optional alternative chat model |
| `SMARTDESK_EMBEDDING_MODEL` | Model used to embed documents and questions |
| `SMARTDESK_TICKETING_PROVIDER` | Select `jira` for live integration or `mock` for development |
| `SMARTDESK_JIRA_*` | Jira site, service-account credentials, and project settings |
| `SMARTDESK_RETRIEVAL_MODE` | Select `dense` or `hybrid` search |
| `SMARTDESK_RERANK` | Enable or disable reranking |
| `LANGSMITH_TRACING` | Enable workflow tracing |
| `LANGSMITH_API_KEY` | Authenticate tracing and evaluation publishing |

### Hybrid Retrieval

To use the hybrid search and local reranking configuration deployed on AWS:

```dotenv
SMARTDESK_RETRIEVAL_MODE=hybrid
SMARTDESK_SPARSE_BACKEND=qdrant
SMARTDESK_RERANK=true
SMARTDESK_RERANK_PROVIDER=bge
SMARTDESK_RETRIEVAL_PASSAGE_ORDER=rank
SMARTDESK_MODEL_CACHE_DIR=var/models
```

BM25 and BGE model files download on first use and are cached locally. Restart the application after configuration changes. Changing the embedding model or chunking settings also requires rebuilding the index.

See [config.py](src/smartdesk/config.py) for all supported settings.

## Evaluation and Results

SmartDesk evaluates three parts of the application:

- **Routing:** whether requests reach the correct workflow and specialist.
- **Retrieval:** whether search returns the relevant knowledge-base passages.
- **Answer quality:** whether responses are correct, grounded, relevant, cited, and appropriately escalated.

Open **Discover SmartDesk ? Quality Checks** to run evaluations or review saved results. Results can be published to **LangSmith** for comparison. Live evaluations require API credentials and may incur charges; evaluation ticket operations use mock ticketing.

### Retrieval Comparison

A saved 10-question experiment compared retrieval stages on **9 answerable questions** and included **1 unsupported question**.

| Metric | Dense search | Hybrid fusion | After reranking |
| --- | ---: | ---: | ---: |
| Relevant passage ranked first | 77.8% | 88.9% | 100% |
| Mean reciprocal rank | 0.889 | 0.944 | 1.000 |
| Recall@3 | 100% | 94.4% | 100% |

**Mean reciprocal rank** measures how highly the first relevant passage appears. **Recall@3** measures how much of the labelled evidence appears in the first three results.

The final pipeline improved first-result ranking on this sample. Recall@3 remained unchanged from dense search. The unsupported question passed the retrieval gate, so unknown-question rejection remains a limitation.

### Answer Quality

A separate saved experiment evaluated **25 questions**:

| Measure | Result |
| --- | --- |
| Factual correctness | 20 passed, 1 partial, 4 failed |
| Groundedness | 21/21 scored answers passed |
| Correct escalation | 20/25 |
| Correct intent routing | 22/25 |
| Valid citation IDs | 22/22 scored |
| Runtime errors | 0/25 |

Scores have different denominators because some measures do not apply to every response. Missing scores are not counted as passes. A valid citation ID does not establish that an answer is complete or correct.

These are development results with uncalibrated model judges. They precede subsequent fixes and manual checks and do not represent a fresh evaluation of the latest deployment.

See the [evaluation guide](evaluation/README.md) and [results review](evaluation/reports/november-2026-export-review.md) for datasets, scoring details, and known issues.

## Submission demo: the three core flows

Record a 3–5-minute video or annotated screenshots using OpenAI-backed answering and **live Jira**. Before recording, finish the setup, create a login account, and verify the Jira connection. The signed-in employee email supplies the ticket contact; the Jira service-account email authenticates the integration.

1. **Grounded answer:** ask "How do I reset my password?" Show the answer, citation, and supporting document. Ask a follow-up to demonstrate retained context.
2. **Confirmed ticket creation:** describe a specific unresolved issue such as "My external monitor keeps flickering." Show the response or support offer, review/edit the draft, explicitly confirm, and show the returned Jira ID/link and the issue in Jira. Do not assume the model will use identical wording on every run.
3. **Ticket status:** open **My tickets** or ask for ticket status. Show a fresh lookup and one ticket's status/update. Use an account with multiple tickets to demonstrate selection; use a separate administrator-created account with no tickets to demonstrate the empty state.

Use test accounts and a project where creating demo issues is authorized. Keep credentials out of the recording. Mock ticketing is useful for rehearsals, but it does not demonstrate live external API integration. The older [mock rehearsal guide](docs/demo-guide.md) describes a previous UI and is not the current submission script.

The required repository artifacts are source code, the KB documents, `.env.example`, `uv.lock`, setup instructions, and the architecture diagram. Add the video link or annotated screenshots to the submission when recorded. This README does not claim that a full live rubric audit or submission recording has been completed.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Qdrant storage folder is already accessed | Stop other SmartDesk/ingestion processes using that index. The live Retrieval tab shares the app's open index; a separate CLI evaluator may need exclusive access. |
| Missing, outdated, or incompatible index | Stop the app, rerun ingestion with the intended embedding/chunking settings, then restart. |
| First hybrid/BGE startup is slow | Allow the initial model download and BM25 encoding to complete. Cached model assets are reused on later runs. |
| Cannot sign in | Create an account with `smartdesk.tools.create_user`; check the configured auth database. No default credentials are shipped. |
| Jira startup or lookup fails | Check the base URL, API token, project key, and service-account permissions; run `smartdesk.tools.check_jira`. Jira mode does not fall back to mock. |
| LangSmith experiment link is missing | Configure the key and correct regional endpoint, then use the upload retry if shown. Application tracing and evaluation publishing are separate. |



## Project Structure

```text
SmartDeskAgent_AI/
??? src/smartdesk/
?   ??? ui/                 # Streamlit screens and components
?   ??? app/                # Application service and dependency setup
?   ??? orchestrator/       # LangGraph workflow and conversation routing
?   ??? agents/             # IT and HR specialist agents
?   ??? answering/          # Answer generation, coverage, and citation checks
?   ??? kb/                 # Document loading and chunking
?   ??? retrieval/          # Qdrant indexing, hybrid search, and reranking
?   ??? drafting/           # Ticket drafts, confirmation, and creation ledger
?   ??? ticketing/          # Jira integration and mock adapter
?   ??? status/             # Ticket lookup and status responses
?   ??? llm/                # Model clients, retries, and fallback
?   ??? observability/      # Logging and LangSmith tracing
?   ??? evaluation/         # Evaluation execution and scoring
?   ??? tools/              # Indexing, account, and evaluation commands
??? knowledge-base/
?   ??? documents/          # Company policy and support documents
??? evaluation/             # Evaluation datasets and reports
??? tests/                  # Automated tests
??? docs/                   # Architecture, deployment, and design decisions
??? .env.example            # Environment configuration template
??? Dockerfile              # Container image definition
??? compose.yaml            # Docker Compose configuration
??? pyproject.toml          # Project metadata and dependencies
??? uv.lock                 # Locked dependency versions
```

## Limitations

- Answers depend on the curated KB and retrieved evidence. Model outputs can still require review; citations and automated checks do not guarantee correctness.
- NovaTech and its policies are fictional. SmartDesk does not access personal HR records or verify employee-specific eligibility or fulfilment status.
- Authentication uses local administrator-provisioned accounts, without SSO, self-service password reset, or email verification.
- Saved conversations, accounts, feedback, and creation-ledger records use local SQLite files. Mock tickets remain in memory and do not survive a server restart. Snapshots save completed turns; an interrupted in-flight turn is not a resumable execution checkpoint.
- Multiple workers or instances require additional deployment design for the local Qdrant index and in-memory session ownership. The Docker Compose deployment targets one EC2 instance and one app process. Core live workflows were manually checked; public HTTPS access has not been configured.
- Manual follow-up checks still found unnecessary partial-answer wording and escalation for late expense claims and third-child insurance questions, missing access-related guidance in a first-week check-in answer, and an incomplete distinction between anonymous reporting channels. These remain unresolved; see the [evaluation review](evaluation/reports/november-2026-export-review.md).
- Model retries, optional fallback, and friendly API-error handling exist in code, but live outage and fallback behavior were not demonstrated in the deployment review.
- Similarity-based confidence is imperfect: an unsupported query can retrieve a related passage above the threshold. Answer coverage and grounding checks provide additional safeguards, but unknown-query rejection still needs broader end-to-end validation.
- Activity Monitor shows tracing configuration and a conversation filter; it does not verify application trace delivery. Quality Checks publishes separate synthetic experiments. Your Session shows current or resumed conversation data; offline development responses do not have recorded routing metadata.

## Project documents

- [Architecture](docs/architecture/smartdesk-architecture.md)
- [Decision log](docs/decision-log.md): decisions, assumptions, and validation tasks
- [Architecture decision records](docs/adr/)
- [Glossary](GLOSSARY.md): domain vocabulary
