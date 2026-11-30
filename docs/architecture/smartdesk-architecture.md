# SmartDesk Architecture

SmartDesk is the employee help desk assistant for NovaTech Solutions. It answers IT, HR, onboarding, and payroll questions from company documents, prepares employee-reviewed Jira tickets, and retrieves ticket status and support updates.

This document describes the current repository implementation, reviewed on **23 November 2026**. The deployment profile below reflects the configuration verified during the November manual review; this documentation update did not inspect the running EC2 instance.

## 1. System overview

The **Streamlit interface** calls an **application service** that owns conversation state and enforces account ownership. A **LangGraph StateGraph** classifies each message and routes it to IT or HR answering, ticket drafting, ticket lookup, a direct response, or safety/confidential handling.

- **IT agent:** triages technical problems and retrieves guidance about devices, accounts, software, connectivity, and access.
- **HR agent:** handles HR policy, onboarding, benefits, payroll, and compensation questions; screens potentially sensitive messages.
- **Mixed-domain handling:** splits an IT/HR question into domain-specific questions, calls the specialists sequentially, and merges their text, citations, and coverage in code. There is no independent synthesizer agent or parallel agent dispatch.
- **Knowledge-answering engine:** retrieves passages, generates structured answers, validates citations, checks unsupported negative claims, and computes overall answer coverage from component statuses.
- **Ticket workflows:** build editable drafts, require explicit confirmation, submit through Jira, and look up tickets by employee email.

![SmartDesk high-level design](smartdesk-hld.png)

The diagram summarizes the main paths. Greetings, clarification, safety handling, confidential reporting, authentication, and persistence are described below rather than fully drawn.

### Models and configured deployment profile

| Component | Verified profile |
| --- | --- |
| Chat model | OpenAI `gpt-4o-mini` |
| Embeddings | OpenAI `text-embedding-3-small`; 1,536 dimensions in the recorded index |
| Semantic search | Local Qdrant dense vectors with cosine similarity |
| Keyword search | FastEmbed `Qdrant/bm25`, using Qdrant sparse vectors and IDF scoring |
| Fusion | Weighted reciprocal rank fusion |
| Reranking | Local CPU `BAAI/bge-reranker-base` |
| Passage ordering | Fused/reranked relevance order |
| Retrieval gate | Original dense cosine scores; configured minimum 0.35 |
| Specialists | IT and HR agents enabled |
| Ticketing | Live Jira Cloud |
| Hosting | One Docker Compose service on AWS EC2 |
| Observability | LangSmith workflow tracing; content capture is separately configurable |

The hybrid deployment settings are:

```dotenv
SMARTDESK_RETRIEVAL_MODE=hybrid
SMARTDESK_SPARSE_BACKEND=qdrant
SMARTDESK_RERANK=true
SMARTDESK_RERANK_PROVIDER=bge
SMARTDESK_RETRIEVAL_PASSAGE_ORDER=rank
SMARTDESK_MODEL_CACHE_DIR=var/models
```

The [.env.example](../../.env.example) template now selects this hybrid/BGE profile for local and Docker setup. These explicit template settings override the bare Python defaults: [config.py](../../src/smartdesk/config.py) retains dense retrieval, reranking disabled, local sparse backend, LLM reranker provider, and cosine passage order when the respective settings are absent. Model IDs, fallback, Jira credentials, and tracing settings are loaded from the environment. No configuration values containing credentials are included here.

## 2. Knowledge base and indexing

The source knowledge base contains **34 Markdown documents**: IT support 10, HR policies 11, onboarding 6, and payroll/compensation 7.

Heading-aware chunking produces **318 passages** with the recorded configuration:

- Main sections are processed independently.
- Long sections are split at paragraph boundaries with a 1,500-character body-text target.
- One paragraph overlaps between parts of a split section.
- FAQ questions and answers remain together; individual paragraphs and FAQ entries may exceed the target rather than being truncated.
- Each chunk carries its title, section path, source, domain/category, identity, and version metadata.

The dense Qdrant collection contains one point and dense vector per chunk. The Qdrant BM25 backend builds a **separate content-addressed sparse collection for the same chunks** within the same local database. The collections represent the same passages, not additional source content.

Ingestion validates the documents, creates chunks, requests OpenAI embeddings, and builds the dense index. The manifest checks document content, embedding model, and chunking compatibility at startup. The sparse collection is created or reused when the configured hybrid index opens; local BM25 encoding does not call OpenAI. BGE model assets download and cache separately.

Stop processes using the local index before rebuilding it. Changing documents, the embedding model, or chunking settings requires ingestion; changing only the chat model does not.

Sources: [documents](../../knowledge-base/documents/), [chunking](../../src/smartdesk/kb/chunking.py), [indexing](../../src/smartdesk/retrieval/index.py).

## 3. Retrieval and answer generation

![SmartDesk hybrid retrieval pipeline](smartdesk-hybrid-rag.png)

1. **Understand the question.** The classifier supplies a standalone search rewrite for follow-ups. The answer engine also searches the employee's own words. Specialists prefer their domain while allowing relevant evidence from other categories.
2. **Retrieve candidates.** Dense search finds semantically related passages. The Qdrant BM25 backend searches full query terms. Weighted reciprocal rank fusion combines their rankings. Keyword candidates remain subject to dense-score floor and margin safeguards.
3. **Rerank passages.** BGE scores query-passage relevance locally on CPU. Its scores order candidates; they do not replace the dense cosine scores used for confidence. Search/reranking failures have logged fallback paths.
4. **Apply the retrieval gate.** If there is no usable evidence above the configured minimum, generation is skipped. A specialist can make one bounded retry with alternative wording when no usable answer was found.
5. **Generate from evidence.** Retrieved passages are supplied as untrusted reference data. The model returns a structured answer with a status and passage labels for each question part.
6. **Validate and present.** Code validates citation labels, checks unsupported negative claims, and computes coverage from the remaining components. Complete answers carry sources; partial or unsupported answers can offer support. Genuinely ambiguous questions can receive a clarifying question; a bounded overview retry handles certain broad questions.

The configured top-k is 5. Domain-aware retrieval and merging multiple query results mean this value should not be read as a guarantee that every answer always sees exactly five passages.

A documented process can answer a policy question without promising an individual approval. The current generation instructions explicitly cover conditional policies and documented exception-handling guidance. These instructions and citation checks are safeguards, not proof that every generated answer is complete or correct.

## 4. Ticket drafting, confirmation, and status

### Draft and confirm

An explicit support request or acceptance of an escalation offer enters the draft workflow. Describing an unresolved problem with a request for guidance should first use the knowledge-base route; failure of SmartDesk's prior troubleshooting steps can lead to escalation.

The signed-in employee's email supplies the contact identity and cannot be changed through chat or draft edits. A draft contains summary/title, description, category, and priority. The employee can review, edit, cancel, or explicitly confirm it.

`ConfirmationGate.confirm()` is the only application path that submits ticket creation through the ticketing interface. The UI confirmation is handled as a later action/turn; this implementation does not rely on LangGraph `interrupt()`.

Before dispatch, a persistent SQLite ledger atomically claims the creation attempt for the draft version. It records a SmartDesk reference and outcome. Repeated confirmation is reconciled against recorded state to reduce duplicate creation.

- **Created:** show the Jira key, link, and SmartDesk reference.
- **Known failure:** retain a useful error state and draft for correction or retry where supported.
- **Uncertain outcome:** look up the SmartDesk reference; do not automatically resend a create that may already have succeeded.
- **Restart:** recover in-flight ledger records as uncertain and attempt reconciliation.

### Ticket lookup

`find_by_email()`, `get_ticket()`, and `get_employee_updates()` search and read tickets associated with the signed-in employee's email. The UI supports multiple-ticket selection, additional results, details, status explanations, and an empty state. Missing or unavailable tickets do not reveal another employee's details.

Support comments are returned only when unrestricted and marked `[Employee update]`; the marker is removed from displayed text. **This marker is a demo visibility convention, not a Jira security control.** Anyone permitted to post an unrestricted Jira comment can use it.

The Jira adapter performs authenticated REST requests. The mock adapter supports development and evaluation but stores tickets only in memory. Configured Jira failures do not silently switch to mock mode.

Sources: [drafting flow](../../src/smartdesk/drafting/flow.py), [confirmation gate](../../src/smartdesk/drafting/gate.py), [ledger](../../src/smartdesk/drafting/ledger.py), [status flow](../../src/smartdesk/status/flow.py), [ticketing interface](../../src/smartdesk/ticketing/models.py).

## 5. Accounts, conversation state, and feedback

Employees use administrator-provisioned accounts. Passwords use salted `hashlib.scrypt` hashes; login sessions expire and can be invalidated by sign-out. The service checks ownership before accessing current or saved conversations and uses the account email for ticket lookup. There is no SSO or email ownership verification.

LangGraph uses an **in-memory checkpointer** for active session state. Separately, completed turns and workflow snapshots are saved to **SQLite**, scoped by account. Resume loads the selected snapshot into a session without replaying old actions or creating a ticket. This is saved-chat continuation, not persistent execution of interrupted in-flight work or automatic memory across unrelated chats.

Conversation cards use the latest meaningful question/request, excluding ticket confirmation/edit/navigation actions where tracked. Previous-conversation timestamps use Pacific time with 12-hour formatting. Sidebar ticket navigation does not create a saved chat by itself.

Answer ratings and conversation comments are stored locally. Updating existing feedback does not duplicate the rating/comment for the same target.

| Local store | Standard path |
| --- | --- |
| Accounts and login sessions | `var/auth/users.sqlite3` |
| Saved conversation snapshots | `var/conversations/history.sqlite3` |
| Ticket-creation ledger | `var/ledger/creation-requests.sqlite3` |
| Feedback | `var/feedback/feedback.sqlite3` |
| Evaluation databases | `var/evaluation/` |
| Qdrant index and manifest | `var/index/` |
| Downloaded model assets | `var/models/` |
| File-based evaluation reports | `eval-runs/` |

Sources: [authentication](../../src/smartdesk/auth.py), [application service](../../src/smartdesk/app/service.py), [conversation store](../../src/smartdesk/conversation_store.py), [feedback](../../src/smartdesk/feedback.py).

## 6. Safety, privacy, and model resilience

Safety pre-screening can route immediate-danger messages before a model call. The classifier and HR screen also identify potentially sensitive disclosures. The confidential route uses a fixed general reporting query rather than passing disclosure details into answer generation. It includes alternative reporting guidance when the concern involves the HR business partner, avoids ordinary ticket creation, and marks sensitive turns for withholding from later workflow context.

An ordinary policy question about reporting is distinct from a personal disclosure. Routing and generation remain fallible; the manual review found incomplete reporting guidance in some cases. See the [evaluation review](../../evaluation/reports/november-2026-export-review.md) for observed behavior.

| Boundary | Data and controls |
| --- | --- |
| SmartDesk to OpenAI | Classifier/screen requests can contain employee messages; answering uses conversation context and retrieved passages. Sensitive disclosures are screened and withheld from later context. Credentials come from environment settings. |
| SmartDesk to Jira | Confirmed ticket details and employee contact email; status reads are scoped by employee email. Confidential disclosures follow a separate no-ticket route. |
| SmartDesk to LangSmith | Metadata is allow-listed by default. Optional root question/answer capture is screened and redacted as described below. |
| Local persistence | Accounts, snapshots, feedback, and ledger records live in local stores. Snapshots can contain conversation text; Git exclusion is not encryption or access control. |

LangSmith content capture requires `SMARTDESK_LANGSMITH_CAPTURE_CONTENT=true` and configured tracing. Root questions and answers can include up to 12,000 characters each. Emails and configured API secrets are masked; sensitive disclosures and safety requests are excluded. Internal prompts and full graph state remain redacted. Other personal details in ordinary captured content can still be uploaded.

Model calls have explicit timeouts, bounded exponential-backoff retries for transient errors, and an optional chat-model fallback. Authentication and rejected requests do not retry or fall back. Malformed structured output has a bounded retry; embedding calls never switch models because the index depends on a consistent vector space. Jira create requests are not blindly retried after uncertain outcomes.

Sources: [HR agent](../../src/smartdesk/agents/hr_agent.py), [tracing](../../src/smartdesk/observability/tracing.py), [resilient model client](../../src/smartdesk/llm/resilient.py), [Jira REST client](../../src/smartdesk/ticketing/jira_client.py).

## 7. Observability and evaluation

LangSmith traces show the root `smartdesk_turn`, classification, graph nodes, specialist execution, retrieval, generation, model calls, and ticketing operations when tracing is configured. Structured logs record operational events and usage without deliberately copying conversation text. Tracing failures do not fail the employee's turn.

The UI exposes three evaluation paths under **Discover SmartDesk > Quality Checks**:

- **Routing:** intended intent/domain selection against synthetic labels.
- **Retrieval:** dense, BM25, fusion, reranking, and gate decisions.
- **Answer quality:** generated answers, citations, coverage/escalation, and model-judged quality.

Evaluation uses isolated workflow sessions and mock ticketing, without copying live account history or issuing real Jira writes. Results are saved locally; configured publishing sends synthetic examples, predictions, and scores to separate LangSmith experiments. Application tracing and evaluation publishing are independent settings/paths.

Completed development results and follow-up observations are documented in the [evaluation page](../evaluation.md) and [export review](../../evaluation/reports/november-2026-export-review.md). They are not a freshly rerun benchmark of the latest deployment. Live API outages and model retry/fallback behavior were not demonstrated during the manual deployment review.

## 8. Deployment and documentation

One Docker Compose service runs Streamlit, LangGraph, local Qdrant, SQLite, and CPU reranking. Host bind mounts preserve `var/` and `eval-runs/` across container replacement; `.env` is mounted read-only. The default container user is non-root. The published application port is bound to host loopback, with current EC2 access through an SSH tunnel.

This design targets **one application process on one server**. Local Qdrant requires exclusive ownership of its data directory; do not run host ingestion and the application against the same index simultaneously. Persistent files need separate backups. Public HTTPS, multiple replicas, and shared distributed storage are additional deployment work.

- [Overview](../../README.md)
- [Architecture and configuration](../architecture-and-configuration.md)
- [Local setup and Docker instructions](../setup-and-deployment.md)
- [AWS Docker deployment guide](../docker-deployment.md)
- [Architecture decision records](../adr/)
- [HLD Mermaid source](smartdesk-hld.mmd)
- [Hybrid RAG Mermaid source](smartdesk-hybrid-rag.mmd)

The static HLD and hybrid RAG images above are the current documentation views. Older system, RAG, and ticket-workflow renderings remain historical assets and are not maintained as exact representations of the current configuration.
