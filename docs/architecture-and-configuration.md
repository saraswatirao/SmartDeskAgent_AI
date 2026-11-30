<p align="center">
  <a href="../README.md">Overview</a> &nbsp; | &nbsp;
  <strong>Architecture &amp; Configuration</strong> &nbsp; | &nbsp;
  <a href="setup-and-deployment.md">Setup &amp; Deployment</a> &nbsp; | &nbsp;
  <a href="evaluation.md">Evaluation</a>
</p>

---

<a id="architecture-and-configuration"></a>

<p><strong>Architecture &amp; Configuration</strong></p>

<a id="high-level-design"></a>

<details>
<summary><strong>High-Level Design</strong></summary>

![SmartDesk high-level design](architecture/smartdesk-hld.png)

The mixed-domain box represents calling both specialists and combining their results, without implying parallel execution.

</details>

<a id="hybrid-rag"></a>

<details>
<summary><strong>Hybrid RAG</strong></summary>

With the hybrid/BGE configuration enabled, SmartDesk combines semantic search and keyword matching before generating an answer:

![SmartDesk hybrid retrieval pipeline](architecture/smartdesk-hybrid-rag.png)

Dense search finds semantically related passages. BM25 helps match exact policy terms and identifiers. Weighted reciprocal rank fusion combines their rankings; the local `BAAI/bge-reranker-base` cross-encoder then scores query–passage pairs and orders the shortlisted evidence for answer generation.

Reranker scores determine relevance order, while the original dense cosine scores remain the basis for the confidence gate. Citation and coverage checks provide additional grounding safeguards. The retrieval evaluation compares the individual stages; answer-quality evaluation checks the resulting answers.

</details>

<a id="knowledge-base-and-chunking"></a>

<details>
<summary><strong>Knowledge Base and Chunking</strong></summary>

SmartDesk uses **34 company documents** covering IT support, HR policies, onboarding, and payroll. The source documents are available in [knowledge-base/documents](../knowledge-base/documents).

The documents are split into **318 searchable chunks** using headings and paragraph boundaries. Each section is processed separately so unrelated topics stay apart. Longer sections are divided into chunks targeting **1,500 characters**, with **one paragraph of overlap** to preserve context.

FAQ questions remain together with their answers. Individual paragraphs and FAQ entries are kept intact even when they exceed the target size. Each chunk retains its document title, section path, and source metadata so retrieved guidance can be traced to the original document.

Each chunk is stored as a **Qdrant point with a dense embedding vector**, producing **318 points in the dense collection**. Hybrid search also stores a BM25 sparse representation of the same chunks in a separate collection for keyword matching.

This approach helps preserve policy conditions, exceptions, and troubleshooting steps while allowing SmartDesk to retrieve relevant passages instead of entire documents.

</details>

<a id="configuration"></a>

<details>
<summary><strong>Configuration</strong></summary>

SmartDesk reads configuration from your local `.env` file. Use [.env.example](../.env.example) as the template and keep credentials out of Git.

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

The `.env.example` template selects the hybrid search and local reranking configuration used by the AWS deployment. Both local and Docker setup use these values:

```dotenv
SMARTDESK_RETRIEVAL_MODE=hybrid
SMARTDESK_SPARSE_BACKEND=qdrant
SMARTDESK_RERANK=true
SMARTDESK_RERANK_PROVIDER=bge
SMARTDESK_RETRIEVAL_PASSAGE_ORDER=rank
SMARTDESK_MODEL_CACHE_DIR=var/models
```

BM25 and BGE model files download on first use and are cached locally. Restart the application after configuration changes. Changing the embedding model or chunking settings also requires rebuilding the index.

See [config.py](../src/smartdesk/config.py) for all supported settings.

</details>

<a id="switching-models"></a>

<details>
<summary><strong>Switching Models</strong></summary>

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

</details>

<a id="session-and-feedback"></a>

<details>
<summary><strong>Session and Feedback</strong></summary>

Conversations are saved to the signed-in employee's account and remain available after sign-out or a server restart. Select **Previous conversations > Resume** to continue a saved chat. Resuming does not automatically submit a ticket; confirmation is still required.

Employees can rate individual answers and leave a conversation comment. Feedback is stored locally for review.

</details>

<a id="project-documents"></a>

<details>
<summary><strong>Project documents</strong></summary>

- [Architecture](architecture/smartdesk-architecture.md)
- [Decision log](decision-log.md): decisions, assumptions, and validation tasks
- [Architecture decision records](adr)
- [Glossary](../GLOSSARY.md): domain vocabulary

</details>
