# SmartDesk AI

SmartDesk AI is an employee help desk assistant for **NovaTech Solutions**. It gives employees one place to get help with IT issues, HR policies, onboarding, and payroll questions.

Employees can:

- **Get clear answers:** find company guidance with links to the supporting policies and instructions.
- **Request support:** turn an unresolved issue into a Jira ticket, then review, edit, and confirm submission to the support team for resolution.
- **Follow progress:** check ticket status and read updates from the support team.
- **Continue later:** return to a saved conversation without starting over.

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

| Area | Technology |
| --- | --- |
| Language and environment | Python 3.12, uv, and uv.lock |
| Interface | Streamlit and custom CSS |
| Workflow | LangGraph with IT and HR specialist agents |
| Models and embeddings | OpenAI API, configurable model IDs, retries, and an optional fallback chat model |
| Retrieval | Local Qdrant dense vectors, optional FastEmbed BM25 sparse vectors, weighted reciprocal rank fusion, and optional local BGE cross-encoder reranking |
| Configuration and validation | Pydantic, pydantic-settings, and YAML |
| Ticketing | Jira Cloud REST API and an in-memory development adapter |
| Persistence | SQLite for accounts, login sessions, conversations, ticket-creation requests, feedback, and evaluation results |
| Observability and evaluation | Structured logging, optional LangSmith traces, and saved synthetic evaluation experiments |
| Quality checks | pytest, Streamlit AppTest, Ruff, and Pyright |

## Architecture

The Streamlit UI calls an application service that manages each conversation. A LangGraph workflow identifies the request and routes it to knowledge answering, ticket drafting, ticket lookup, or a direct response.

For knowledge questions, SmartDesk retrieves relevant passages from the local index and generates an evidence-grounded answer. Coverage and citation validation distinguish complete, partial, and unsupported answers. Ticket creation follows a separate draft-and-confirm flow through a confirmation gate and creation ledger before contacting Jira. Ticket lookup uses the signed-in email.

See the [architecture documentation](docs/architecture/smartdesk-architecture.md) and [architecture decisions](docs/adr/).

![SmartDesk components and data flow](docs/architecture/smartdesk-architecture.png)

## High-Level Design

| Layer | Responsibility |
| --- | --- |
| Presentation | Streamlit provides sign-in, chat, source viewing, ticket lookup, and evaluation screens. |
| Application service | Owns conversation state and connects the UI to the workflow and integrations. |
| Orchestration | LangGraph detects intent, maintains multi-turn context, and selects IT/HR specialists or ticket actions. |
| Knowledge answering | Retrieves company passages, generates cited answers, and checks coverage and supporting evidence. |
| Ticket operations | Builds editable drafts, requires explicit confirmation before Jira creation, and fetches current ticket status. |
| Storage and observability | Qdrant stores search indexes; SQLite stores local application state; LangSmith records configured traces and evaluation experiments. |

The three main paths are:

1. **Knowledge question:** employee question → routing → specialist retrieval → grounded answer with sources. Insufficient evidence leads to an honest response and, where appropriate, a support offer.
2. **Ticket creation:** support request → editable draft → employee confirmation → confirmation gate and creation ledger → Jira → ticket ID/link.
3. **Ticket status:** employee request → signed-in email lookup → Jira ticket list → selected ticket status and latest update.

## Hybrid RAG

With the hybrid/BGE configuration enabled, SmartDesk combines semantic search and keyword matching before generating an answer:

```text
Company documents → Heading-aware chunks → Dense embeddings + BM25 sparse vectors
                                                      ↓
Employee question → Dense search + BM25 search → Weighted rank fusion
                                                      ↓
                                            BGE cross-encoder reranking
                                                      ↓
                                    Confidence gate → Answer with citations
                                                      ↓
                                  Coverage checks → Support offer when needed
```

Dense search finds semantically related passages. BM25 helps match exact policy terms and identifiers. Weighted reciprocal rank fusion combines their rankings; the local `BAAI/bge-reranker-base` cross-encoder then scores query–passage pairs and orders the shortlisted evidence for answer generation.

Reranker scores determine relevance order, while the original dense cosine scores remain the basis for the confidence gate. Citation and coverage checks provide additional grounding safeguards. The retrieval evaluation compares the individual stages; answer-quality evaluation checks the resulting answers.

Dense-only retrieval remains available. See [hybrid RAG configuration](#hybrid-rag-configuration) to enable Qdrant BM25 and local BGE reranking.

## Knowledge-base format and chunking

The knowledge base contains **34 approved Markdown documents**, covering IT Support, HR Policies, Onboarding, and Payroll & Compensation. The default chunking settings produce **318 chunks**. Documents describe fictional NovaTech policies and include deliberate gaps for escalation testing. Source documents are included in [knowledge-base/documents](knowledge-base/documents/); the index is generated locally.

SmartDesk uses **heading-aware chunking with paragraph-based splitting, paragraph overlap, and intact FAQ pairs**, implemented in [chunking.py](src/smartdesk/kb/chunking.py).

| Content or setting | Chunking behaviour |
| --- | --- |
| Purpose and scope | The introductory purpose-and-scope content becomes a separate chunk. |
| Markdown sections | Each level-two (`##`) section is processed independently, preserving its topic boundary. |
| Long sections | Split at paragraph boundaries, targeting **1,500 characters** of body text per part by default. |
| Paragraph overlap | The last **one paragraph** is repeated at the beginning of the next part by default to preserve context. |
| FAQ entries | Each question and its answer stay together in one chunk. |
| Oversized content | The size is a target, not a hard limit. A single long paragraph or FAQ answer is kept intact; content is not truncated. Overlap and the added context header can also make a chunk longer than the target. |
| Context header | Each chunk starts with its document title and section path so it remains understandable when retrieved independently. |
| Metadata | Chunks retain document ID, title, section path, domain, IT/HR category, version, effective date, and source path. |
| Identity and validation | Chunk IDs derive from the document ID and heading slugs, with part numbers where needed. Identical builds reproduce the same IDs; content hashes detect text changes. Ingestion rejects duplicate or unusable IDs. |

For example, *Passwords, Account Access and MFA* is divided into topics such as **Password rules**, **Resetting your password yourself**, **Account lockout**, and **Setting up MFA**, rather than treating the whole document as one passage. Longer sections may produce multiple parts.

This strategy suits detailed policies and troubleshooting guides: it preserves related instructions and conditions, provides source context, and avoids cutting text at arbitrary character positions. Its effectiveness still needs retrieval and answer-quality evaluation; the strategy alone does not guarantee accurate answers. The rationale and recorded evaluation are documented in [ADR-0007](docs/adr/0007-retrieval-chunking-and-vector-store.md).

Configure the defaults with `SMARTDESK_CHUNK_MAX_CHARS=1500` and `SMARTDESK_CHUNK_OVERLAP_PARAGRAPHS=1`. Rebuild the index after changing either setting.

## Quick start

Prerequisites: Git, uv, and Python 3.12 (uv can install it). Live answering requires an OpenAI API key; real ticket creation and status checks require a Jira Cloud project and service account. Internet access is needed for API calls and first-time model downloads.

Clone this repository using its GitHub **Code** URL, open the cloned folder, and run these commands from the repository root:

```powershell
uv sync --locked
Copy-Item .env.example .env
```

On macOS or Linux, use `cp .env.example .env` for the second command. Edit `.env` locally and never commit credentials.

### Choose a mode

**Offline development:** set `SMARTDESK_LLM_PROVIDER=offline`. This uses a deterministic development model and in-memory ticketing. It does not retrieve KB answers, call OpenAI, or create real Jira tickets. Skip ingestion and external connection checks in this mode.

**Knowledge-base answers with Jira:** configure these values in `.env`:

```dotenv
SMARTDESK_LLM_PROVIDER=openai
OPENAI_API_KEY=<your-api-key>
SMARTDESK_CHAT_MODEL=gpt-4o-mini
SMARTDESK_EMBEDDING_MODEL=text-embedding-3-small
SMARTDESK_TICKETING_PROVIDER=jira
SMARTDESK_JIRA_BASE_URL=https://your-site.atlassian.net
SMARTDESK_JIRA_EMAIL=<jira-service-account-email>
SMARTDESK_JIRA_API_TOKEN=<jira-api-token>
SMARTDESK_JIRA_PROJECT_KEY=SD
```

The Jira service account needs access to the configured project. It is separate from employee accounts used to sign in to SmartDesk. To use real KB answers with development ticketing, set `SMARTDESK_TICKETING_PROVIDER=mock` instead.

The model IDs above are examples; use models available to your account. To enable the hybrid/BGE pipeline, add the settings in [Hybrid RAG configuration](#hybrid-rag-configuration). The example configuration defaults to dense retrieval without reranking.

Optional connection checks:

```powershell
uv run python -m smartdesk.tools.check_models
uv run python -m smartdesk.tools.check_jira
```

The Jira check reads authentication and project information without creating tickets. Configured Jira failures stop startup rather than silently switching to mock ticketing.

### Build the knowledge-base index

With OpenAI configured, run:

```powershell
uv run python -m smartdesk.tools.ingest
```

Ingestion validates the documents, chunks them, generates embeddings through the OpenAI API, and builds the local Qdrant index. Embedding calls incur provider charges. Stop the app before rebuilding: the local index can only be open in one process at a time.

Rebuild after changing KB documents, the embedding model, or chunking settings. Missing or incompatible indexes must be rebuilt before starting the OpenAI-backed app.

## Local sign-in

SmartDesk requires a local email/password account. Create one before opening the app:

```powershell
uv run python -m smartdesk.tools.create_user --email demo@novatech.example
```

The command prompts twice for a password (10-16 characters); no default account is shipped.
Sign in with that email and password. Passwords are stored as salted scrypt hashes in
`var/auth/users.sqlite3` (git-ignored); set `SMARTDESK_AUTH_DB_PATH` to change the location.
Login sessions expire after eight hours; five failed attempts temporarily block that email
for five minutes. Sign out invalidates the login token; saved conversations remain available.
Refreshing the browser may require signing in again. There is no self-registration or email
ownership verification: the administrator is responsible for assigning each account correctly.
Tickets use the signed-in email, which cannot be changed through draft edits or chat.

## Run the app

For the final single-server EC2 deployment, use the [Docker Compose deployment guide](docs/docker-deployment.md).
It preserves the existing index, databases, and model cache through host bind mounts.
The direct command below remains available for development and rollback.

After creating an account, launch SmartDesk:

```powershell
uv run streamlit run src/smartdesk/ui/streamlit_app.py --server.address localhost
```

Open the URL printed in the terminal, usually `http://localhost:8501`, and sign in.

## Usage

- **Ask a question:** try “When do I get my laptop?”, “What's the work-from-home policy?”, or “How do I reset my password?” Click a source to read its supporting document.
- **Create a ticket:** describe the issue, accept an offer of support when appropriate, review and edit the draft, then explicitly confirm creation. Jira mode creates a real ticket after confirmation.
- **My tickets:** browse the list and select **View** for one ticket's details and latest support update. Sidebar navigation does not add chat messages.
- **New conversation:** start a fresh chat while retaining saved conversations. Use **Sign out** to end the login session.
- **Previous conversations:** select **Resume** to restore a saved conversation and continue it. Only conversations owned by the signed-in account are listed.

## Saved conversations

Completed conversation turns and their workflow state are saved locally in
`var/conversations/history.sqlite3`, configurable with `SMARTDESK_CONVERSATION_DB_PATH`.
They survive sign-out and server restarts. Empty new conversations are not listed until a
turn has completed. Resume restores messages, context, and draft state without running old
actions or automatically creating a ticket. Draft submission still requires confirmation;
the existing ticket-creation ledger protects against duplicate submissions. Restored ticket
status is cached information; request a fresh lookup for current Jira data.

This provides saved history and continuation of a selected conversation, not automatic
recall across separate chats. Existing RAM-only conversations from before this feature
are not automatically migrated. Snapshots contain conversation text and workflow data;
keep the local database private. This version has no conversation deletion interface.

## Feedback

Use the thumbs below an assistant answer to save or change its rating immediately.
Use **Leave feedback** above **Sign out** for an optional comment on the current conversation.
Comments and ratings are stored locally in `var/feedback/feedback.sqlite3`, configurable with
`SMARTDESK_FEEDBACK_DB_PATH`. Records include the account email, conversation ID, timestamp,
and answer index/hash for ratings; they do not copy the conversation or send feedback to an
external service. Saved feedback remains after sign-out. Treat free-text comments as private.
Submitting again updates the existing rating or conversation comment, rather than duplicating it.
After a comment is saved, the dialog briefly displays a confirmation and closes automatically.

## Configuration

Use [.env.example](.env.example) as the configuration template; [config.py](src/smartdesk/config.py) defines the complete set of supported settings. Common settings include:

| Setting | Default or purpose |
| --- | --- |
| `SMARTDESK_KB_DIR` | `knowledge-base/documents` |
| `SMARTDESK_INDEX_DIR` | `var/index` |
| `SMARTDESK_RETRIEVAL_MODE` | `dense`; optionally `hybrid` |
| `SMARTDESK_RETRIEVAL_TOP_K` | `5` |
| `SMARTDESK_RETRIEVAL_MIN_SCORE` | `0.35`; retrieval-quality threshold |
| `SMARTDESK_RERANK` | `false`; enables reranking with the selected provider |
| `SMARTDESK_SPARSE_BACKEND` | `local`; select `qdrant` for FastEmbed BM25 sparse vectors |
| `SMARTDESK_RERANK_PROVIDER` | `llm`; select `bge` for local cross-encoder inference |
| `SMARTDESK_RETRIEVAL_PASSAGE_ORDER` | `cosine`; select `rank` to present passages in fused/reranked order |
| `SMARTDESK_MODEL_CACHE_DIR` | `var/models`; downloaded local model assets |
| `SMARTDESK_AGENTS` | `true`; routes knowledge questions through IT/HR specialists |
| `SMARTDESK_FALLBACK_MODEL` | Optional fallback chat model |
| `SMARTDESK_AUTH_DB_PATH` | `var/auth/users.sqlite3` |
| `SMARTDESK_CONVERSATION_DB_PATH` | `var/conversations/history.sqlite3` |
| `SMARTDESK_FEEDBACK_DB_PATH` | `var/feedback/feedback.sqlite3` |
| `SMARTDESK_LEDGER_PATH` | `var/ledger/creation-requests.sqlite3` |
| `LANGSMITH_TRACING` | `false`; optional tracing requires configuration |
| `LANGSMITH_API_KEY` | Enables evaluation publishing; also needed for enabled workflow tracing |
| `LANGSMITH_PROJECT` | `smartdesk`; application trace project, separate from evaluation datasets |
| `LANGSMITH_ENDPOINT` | Optional API endpoint for your LangSmith region |
| `SMARTDESK_LANGSMITH_CAPTURE_CONTENT` | `false`; opt in to root-trace questions and answers |

When content capture is enabled, root traces include the request and response (up to 12,000
characters each). Emails and configured API keys are masked; sensitive disclosures and safety
requests are excluded. Internal prompts and full graph state remain redacted. Other personal
details in ordinary questions or answers can still be uploaded. Restart Streamlit after changing
tracing configuration. Existing traces are not rewritten.

The `.env` file, local SQLite databases, and generated runtime data under `var/` are git-ignored. Keep them private. OpenAI-backed answering sends requests and retrieved evidence to the configured provider; confirmed ticket creation sends ticket details to Jira.

## Evaluation in the app

Open **Discover SmartDesk → Quality Checks**. Each tab stores results locally and can publish synthetic evaluation results to LangSmith when `LANGSMITH_API_KEY` is configured. Evaluation publishing does not require enabling application tracing. Restart the app after configuration changes.

| Tab | What is tested | Questions available | LangSmith dataset |
| --- | --- | --- | --- |
| Routing | Intent/domain selection, exact route match, and agent/request-type scores | 66 synthetic cases | `smartdesk-eval-routing-checks` |
| Answer Quality | Generated answers, correctness, groundedness, relevance, citations, and escalation | One 60-question set | `smartdesk-eval-answer-quality` |
| Retrieval | Dense, BM25, fusion, reranking, and confidence-gate decisions | 74 labeled development questions | `smartdesk-eval-retrieval` |

Choose the number of questions, approve the API calls, and start the evaluation. Answer Quality runs generation and model judging automatically after combined approval. Retrieval requires a live index but does not generate answers or run model judges. Evaluation ticket operations use isolated mock ticketing, not real Jira writes.

Saved results include an **Open experiment in LangSmith** button after publishing. Upload failures retain local results and provide a retry action without repeating model calls. Answer Quality and Retrieval verify uploaded predictions and per-question scores before marking publishing successful. Local BGE reranking uses CPU inference; embeddings, answer generation, and model judging use the configured APIs and may incur charges.

These are development evaluations, not independent held-out benchmarks. The answer set includes KB-derived references; model-judge scores are uncalibrated. The frozen held-out questions are excluded from routine evaluation. See [evaluation instructions and reports](evaluation/README.md) for datasets, scoring definitions, and command-line tools.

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

## Checks

```bash
uv run ruff check .          # lint
uv run ruff format --check . # formatting
uv run pyright               # type check
uv run pytest                # unit and mock-integration tests (no real credentials needed)
```

Routine tests use offline models and mocked integrations, including Streamlit UI tests. They cover routing, answer grounding and coverage, ticket confirmation, authentication, and feedback. Passing them does not establish live-model answer quality or connectivity to a particular Jira site.

Evaluation cases and reports are in [evaluation/](evaluation/). Evaluation tools are under `src/smartdesk/tools/eval_*.py`; inspect their `--help` before running. Live retrieval, answer generation, and model judging can incur API charges. Held-out validation is separately gated and is not enabled by routine test runs.

## Project structure

| Path | Contents |
| --- | --- |
| `src/smartdesk/ui/` | Screens, components, and styling |
| `src/smartdesk/app/` | Application service and dependency construction |
| `src/smartdesk/orchestrator/` | Conversation workflow |
| `src/smartdesk/agents/` | IT and HR specialists |
| `src/smartdesk/answering/` | Grounded answers and presentation |
| `src/smartdesk/kb/` and `retrieval/` | Document validation, chunking, indexing, and search |
| `src/smartdesk/drafting/` | Draft editing, confirmation, and request ledger |
| `src/smartdesk/ticketing/` and `status/` | Jira integration and ticket lookup |
| `src/smartdesk/tools/` | Account, indexing, connection, and evaluation commands |
| `knowledge-base/` | Company policy documents and KB planning |
| `tests/` | Automated tests |
| `evaluation/` | Evaluation cases and reports |
| `docs/` | Architecture and project decisions |

## Limitations

- Answers depend on the curated KB and retrieved evidence. Model outputs can still require review; citations and automated checks do not guarantee correctness.
- NovaTech and its policies are fictional. SmartDesk does not access personal HR records or verify employee-specific eligibility or fulfilment status.
- Authentication uses local administrator-provisioned accounts, without SSO, self-service password reset, or email verification.
- Saved conversations, accounts, feedback, and creation-ledger records use local SQLite files. Mock tickets remain in memory and do not survive a server restart. Snapshots save completed turns; an interrupted in-flight turn is not a resumable execution checkpoint.
- Multiple workers or instances require additional deployment design for the local Qdrant index and in-memory session ownership. The Docker Compose guide targets one EC2 instance and one app process; HTTPS and live workflow verification remain deployment tasks.
- Similarity-based confidence is imperfect: an unsupported query can retrieve a related passage above the threshold. Answer coverage and grounding checks provide additional safeguards, but unknown-query rejection still needs broader end-to-end validation.
- Activity Monitor shows tracing configuration and a conversation filter; it does not verify application trace delivery. Quality Checks publishes separate synthetic experiments. Your Session shows current or resumed conversation data; offline development responses do not have recorded routing metadata.

## Project documents

- [Architecture](docs/architecture/smartdesk-architecture.md)
- [Decision log](docs/decision-log.md): decisions, assumptions, and validation tasks
- [Architecture decision records](docs/adr/)
- [Glossary](GLOSSARY.md): domain vocabulary


## Hybrid RAG configuration

The application supports FastEmbed `Qdrant/bm25` sparse vectors and the local
`BAAI/bge-reranker-base` cross-encoder. Enable with:

```dotenv
SMARTDESK_RETRIEVAL_MODE=hybrid
SMARTDESK_SPARSE_BACKEND=qdrant
SMARTDESK_RERANK=true
SMARTDESK_RERANK_PROVIDER=bge
SMARTDESK_RETRIEVAL_PASSAGE_ORDER=rank
SMARTDESK_MODEL_CACHE_DIR=var/models
```

Restart the app after changing retrieval settings. On first open, source-matched BM25
vectors are stored in a content-addressed sparse collection beside the existing dense
collection in the same local Qdrant database. Existing dense vectors are reused; sparse
encoding makes no OpenAI calls. Qdrant local mode cannot add a new sparse vector field to
an existing dense collection, so the collections are queried separately and combined by
weighted reciprocal-rank fusion. BM25 uses full query terms with Qdrant IDF scoring.
Sparse candidates retain the existing dense similarity floor and margin safeguards.

BGE reranks the fused candidate shortlist locally on CPU. Passage selection and ordering
use reranker scores; confidence gating still uses the original dense cosine scores.
If search or reranking fails, the existing logged dense/fused fallback remains available.
The default compatibility settings remain `local` BM25 and `llm` reranking; the options
above select the new pipeline. Model assets download once (BGE approximately 1 GB) and
are cached under `var/models`; this directory is ignored by git. Old sparse collections
are retained when KB content changes and can consume disk space.

Offline regression tests do not prove improved answer quality. Use the Answer Quality
page for an approved live run, and compare dense vs hybrid+BGE on the same pinned set.
Paid embedding, generation and judging calls are not performed by local model setup.
