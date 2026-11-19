# SmartDesk architecture

SmartDesk is NovaTech's IT and HR help desk. It answers questions only from an approved Knowledge Base, with citations, and escalates what it can't answer into a Jira ticket that the employee must confirm.

Rendered copies: [`smartdesk-architecture.png`](smartdesk-architecture.png) (16:9 slide), [`smartdesk-rag-pipeline.png`](smartdesk-rag-pipeline.png), [`smartdesk-ticket-workflow.png`](smartdesk-ticket-workflow.png).

## 1. System architecture

```mermaid
%%{init: {"theme": "base", "flowchart": {"htmlLabels": true, "wrappingWidth": 300, "nodeSpacing": 22, "rankSpacing": 58, "curve": "basis", "padding": 14, "subGraphTitleMargin": {"top": 6, "bottom": 8}}, "themeVariables": {"fontFamily": "Segoe UI, Arial, sans-serif", "fontSize": "17px", "primaryTextColor": "#111827", "lineColor": "#475569", "edgeLabelBackground": "#FFFFFF"}}}%%
flowchart LR
  subgraph C["Cross-cutting"]
    direction LR
    GR["<b>Guardrails</b><br/>Safety · Privacy · Escalation"]:::guard
    LS["<b>LangSmith Observability</b><br/>Metadata by default; optional content"]:::observe
  end

  subgraph P["Presentation"]
    UI["<b>Streamlit UI</b>"]:::online
    SVC["<b>Application Service</b>"]:::online
  end

  subgraph O["LangGraph Orchestrator"]
    CLS["<b>Intent Classifier</b>"]:::online
  end

  subgraph A["Specialist Agents"]
    direction LR
    IT["<b>IT Agent</b>"]:::online
    HR["<b>HR Agent</b>"]:::online
  end

  TK["<b>Ticket Service</b><br/>Draft · Confirm · Status"]:::online

  subgraph R["RAG Engine"]
    direction LR
    RET["<b>Retrieval</b>"]:::online
    GRD["<b>Grounding</b>"]:::online
    CIT["<b>Citations</b>"]:::online
  end

  subgraph X["Data and External Services"]
    direction LR
    JIRA["<b>Jira Cloud</b> or Mock Adapter"]:::external
    LED[("<b>SQLite</b> Idempotency Ledger")]:::store
    OAI["<b>OpenAI</b> LLM · Embeddings"]:::external
    QD[("<b>Qdrant</b> Knowledge Base Index")]:::store
  end

  subgraph F["Offline KB Ingestion"]
    KB["<b>Raw document base</b>"]:::offline
    CH["<b>Parse and Chunk</b>"]:::offline
    EM["<b>Embed</b>"]:::offline
    IX["<b>Build Index</b>"]:::offline
  end

  subgraph W["Workflows"]
    direction LR
    W1["<b>Knowledge Q&A</b><br/>Classify → Agent → Retrieve<br/>→ Grounded answer + citations"]:::flow
    W2["<b>Ticket Creation</b><br/>Unanswered → Draft → Confirm<br/>→ Ledger claim → Ticket"]:::flow
    W3["<b>Status Tracking</b><br/>Request → Ticket lookup<br/>→ Current status"]:::flow
  end

  UI -- "User request" --> SVC
  SVC -- "IT / HR / Ticket /<br/>Status request" --> CLS
  CLS -- "Ticket creation /<br/>Status lookup" --> TK
  CLS -- "Route query" --> A
  TK -- "Create ticket /<br/>Fetch status" --> JIRA
  TK -- "Track ticket<br/>creation" --> LED
  A -- "Knowledge<br/>query" --> R
  R -- "Generate grounded<br/>answer" --> OAI
  R -- "Retrieve relevant<br/>chunks" --> QD
  KB --> CH --> EM --> IX
  IX -- "Indexed documents" --> QD
  LS -.-|"Execution traces"| O
  linkStyle 13 marker-end:none

  classDef online fill:#E8EDFD,stroke:#3B4CC0,color:#111827
  classDef guard fill:#FDECEC,stroke:#B42318,color:#111827
  classDef store fill:#FFF6DD,stroke:#A16207,color:#111827
  classDef external fill:#FFEDD5,stroke:#C2410C,color:#111827
  classDef offline fill:#E7F6EC,stroke:#15803D,color:#111827
  classDef observe fill:#F3E8FF,stroke:#7E22CE,color:#111827
  classDef flow fill:#F8FAFC,stroke:#64748B,color:#111827
  style C fill:#FAFAFA,stroke:#334155
  style P fill:#F8FAFC,stroke:#334155
  style O fill:#F8FAFC,stroke:#334155
  style A fill:#F8FAFC,stroke:#334155
  style R fill:#F8FAFC,stroke:#334155
  style X fill:#FFFAF5,stroke:#C2410C
  style F fill:#F3FBF5,stroke:#15803D
  style W fill:#FFFFFF,stroke:#94A3B8
```

**How to read it:** components are grouped by layer, online requests run left to right, and each arrow is labelled with what flows along it. Offline ingestion runs separately and meets the online system only at the Qdrant index.

| Colour | Meaning |
|---|---|
| Blue | Online application components |
| Yellow | Local data stores |
| Orange | External services |
| Green | Offline ingestion |
| Red and purple | Cross-cutting guardrails and observability |

### The three workflows

| Workflow | Path through the architecture | Key safeguard |
|---|---|---|
| **Knowledge Q&A** | Streamlit UI → Application Service → LangGraph and Intent Classifier → IT Agent, HR Agent or both → RAG Engine (Qdrant retrieval, OpenAI answer) → grounded answer with citations | Answers use only retrieved passages, and citations are validated in code |
| **Ticket Creation** | A question RAG can't fully answer gets an offer → LangGraph → Ticket Service drafts from the conversation → the employee confirms → SQLite ledger claim → Jira Cloud or the mock adapter | Only an explicit confirmation creates a ticket, at most once per draft version |
| **Status Tracking** | Status request → LangGraph → Ticket Service looks up the employee's tickets by exact email → Jira Cloud or the mock adapter → current status | Reads the live status, and invents nothing |

### Verified deployment configuration

The EC2 deployment was verified with the following configuration during the November 2026 manual review. These are deployment settings, not application defaults; the defaults are listed in section 6. The slide leaves retrieval modes out, so this table is the reference for them.

| Capability | Setting | State |
|---|---|---|
| Dense retrieval | Dense vector search within hybrid retrieval | **Active** |
| Hybrid retrieval (Dense + BM25) | `SMARTDESK_RETRIEVAL_MODE=hybrid`, `SMARTDESK_SPARSE_BACKEND=qdrant` | **Active** |
| Reranker | `SMARTDESK_RERANK=true`, `SMARTDESK_RERANK_PROVIDER=bge`, `SMARTDESK_RETRIEVAL_PASSAGE_ORDER=rank` | **Active**, local BGE cross-encoder |
| IT and HR agents | `SMARTDESK_AGENTS=true` (default) | **Active** |
| LangSmith tracing | `LANGSMITH_TRACING=true` | **Active**, IT/HR execution verified in a trace |
| Ticketing | `SMARTDESK_TICKETING_PROVIDER=jira` | **Active**, live creation and status lookup verified |

### What the slide simplifies

- **Ticket Service** groups three modules: `drafting/flow.py`, the confirmation gate in `drafting/gate.py`, and `status/flow.py`.
- **Guardrails** groups the safety pre-screen and response (`agents/safety.py`), the HR sensitive screen and confidential route (`agents/hr_agent.py`), log and trace redaction, and escalation from code-computed coverage.
- **OpenAI** also serves the Intent Classifier, the agents' triage, ticket drafting and offline embedding. To keep the slide readable, only the RAG arrow is drawn.
- **Retrieval, Grounding and Citations** are stages of one engine, in `answering/` and `retrieval/`. They aren't separate services.
- **LangSmith** workflow tracing covers online turns; ingestion isn't traced. Metadata is captured by default. With `SMARTDESK_LANGSMITH_CAPTURE_CONTENT=true`, root traces can also include questions and answers, up to 12,000 characters each. Emails and configured API secrets are masked, and sensitive disclosures and safety requests are excluded. Other personal details can still be uploaded. Evaluation publishing is separate from workflow tracing.
- **The rendered architecture slide** uses the older label "metadata only"; interpret it as the default. The Mermaid source above and this text describe the optional content capture.
- **The Knowledge Base** contains 34 approved Markdown documents, producing 318 chunks with the default chunking settings. At runtime, answers read the Qdrant index built from them.
- **Routing, the safety response, polite replies and the confidential route** are in the code but deliberately not drawn. Sections 2 to 7 give the detail.

## 2. RAG pipeline in detail

```mermaid
%%{init: {"theme": "base", "flowchart": {"htmlLabels": true, "wrappingWidth": 420, "nodeSpacing": 45, "rankSpacing": 55, "curve": "basis", "useMaxWidth": true, "subGraphTitleMargin": {"top": 6, "bottom": 10}}, "themeVariables": {"fontFamily": "Segoe UI, Arial, sans-serif", "fontSize": "16px", "primaryTextColor": "#111827", "lineColor": "#4B5563", "edgeLabelBackground": "#FFFFFF"}}}%%
flowchart TB
  Q["<b>Question</b><br/>employee's words + classifier's rewrite"]:::online
  S["<b>Embed and search Qdrant</b><br/>text-embedding-3-small, cosine, top 5<br/>agent's category first, up to 2 others"]:::online
  R["<b>Passage ranking</b><br/>best cosine per chunk"]:::online
  G{{"<b>Retrieval gate</b><br/>best cosine at least 0.35?"}}:::guard
  A["<b>Grounded generation</b><br/>passages are untrusted data, structured answer per part"]:::online
  V{{"<b>Citation validation</b><br/>was every cited label retrieved?"}}:::guard
  OV["<b>One overview retry</b><br/>options within one document"]:::online
  C{{"<b>Answer Coverage</b><br/>computed by code from the parts"}}:::guard
  U(["<b>One clarifying question</b><br/>only if the subject is unclear, no offer"]):::neutral
  OK(["<b>Answer + citations</b>"]):::done
  P(["<b>Partial answer + citations + offer</b>"]):::escalate
  N(["<b>Fixed 'no information' wording + offer</b>"]):::escalate

  Q --> S --> R --> G
  G -- yes --> A --> V
  G -- no, even after one retry<br/>with the agent's wording --> N
  V -- invalid --> N
  V -- asks to clarify,<br/>several documents --> U
  V -- asks to clarify,<br/>one document --> OV
  V -- valid --> C
  OV -- cited answer --> C
  OV -- no answer --> N
  C -- answered --> OK
  C -- partially answered --> P
  C -- unanswered --> N

  classDef person fill:#111827,stroke:#111827,color:#ffffff
  classDef online fill:#E8EDFD,stroke:#3B4CC0,color:#111827
  classDef guard fill:#FDECEC,stroke:#B42318,color:#111827
  classDef store fill:#FFF6DD,stroke:#A16207,color:#111827
  classDef offline fill:#E7F6EC,stroke:#15803D,color:#111827
  classDef external fill:#FFEDD5,stroke:#C2410C,color:#111827
  classDef optionalExternal fill:#FFF7ED,stroke:#C2410C,color:#111827,stroke-dasharray:6 4
  classDef done fill:#E7F6EC,stroke:#15803D,color:#111827
  classDef escalate fill:#FFEDD5,stroke:#C2410C,color:#111827
  classDef neutral fill:#F3F4F6,stroke:#6B7280,color:#111827
```

## 3. Ticket workflow in detail

```mermaid
%%{init: {"theme": "base", "flowchart": {"htmlLabels": true, "wrappingWidth": 420, "nodeSpacing": 40, "rankSpacing": 55, "curve": "basis", "useMaxWidth": true, "subGraphTitleMargin": {"top": 6, "bottom": 10}}, "themeVariables": {"fontFamily": "Segoe UI, Arial, sans-serif", "fontSize": "16px", "primaryTextColor": "#111827", "lineColor": "#4B5563", "edgeLabelBackground": "#FFFFFF"}}}%%
flowchart TB
  O["<b>Escalation offer</b><br/>from coverage, or an explicit request"]:::online
  EM["<b>Email</b><br/>asked once per session"]:::online
  D["<b>Ticket Draft</b><br/>written from the conversation, versioned, editable"]:::online
  CF{{"<b>Employee confirms</b><br/>this exact version?"}}:::guard
  X(["<b>Cancelled</b><br/>nothing created"]):::neutral
  G["<b>Confirmation gate</b><br/>the only code that creates tickets"]:::guard
  L[("<b>SQLite ledger</b><br/>atomic claim before sending")]:::store
  AD["<b>Ticketing interface</b>"]:::online
  ST["<b>Status lookup</b><br/>exact email match, live read,<br/>employee-visible updates only"]:::online
  JI["<b>Jira Cloud</b><br/>default adapter"]:::external
  MO["<b>In-memory mock</b><br/>demos and tests"]:::optional
  K(["<b>Key and link shown</b>"]):::done
  UN(["<b>Uncertain</b><br/>looked up by reference, never resubmitted"]):::escalate
  SV(["<b>Real status + explanation</b>"]):::done

  O -- accepts --> EM --> D --> CF
  CF -- edits --> D
  CF -- cancels --> X
  CF -- confirms --> G
  G --> L
  G --> AD
  G -- confirmed key --> K
  G -- unknown outcome --> UN
  ST --> AD
  ST --> SV
  AD --> JI
  AD --> MO

  classDef person fill:#111827,stroke:#111827,color:#ffffff
  classDef online fill:#E8EDFD,stroke:#3B4CC0,color:#111827
  classDef guard fill:#FDECEC,stroke:#B42318,color:#111827
  classDef store fill:#FFF6DD,stroke:#A16207,color:#111827
  classDef offline fill:#E7F6EC,stroke:#15803D,color:#111827
  classDef external fill:#FFEDD5,stroke:#C2410C,color:#111827
  classDef optional fill:#FFFFFF,stroke:#6B7280,color:#374151,stroke-dasharray:6 4
  classDef optionalExternal fill:#FFF7ED,stroke:#C2410C,color:#111827,stroke-dasharray:6 4
  classDef done fill:#E7F6EC,stroke:#15803D,color:#111827
  classDef escalate fill:#FFEDD5,stroke:#C2410C,color:#111827
  classDef neutral fill:#F3F4F6,stroke:#6B7280,color:#111827
```

## 4. Components and their LangSmith steps

Offline ingestion isn't traced: tracing covers online turns only.

| Component | What it does | Code | LangSmith step |
|---|---|---|---|
| Streamlit UI | Chat, draft card and tickets. Holds only UI state, and shows the ticketing mode | `ui/streamlit_app.py` | None (browser side) |
| Application Service | The UI's only entry point. Runs one graph invocation per turn | `app/service.py` | `smartdesk_turn` (root: intent, agent, coverage, outcome) |
| LangGraph orchestrator | Sequences the turn, and routes by code in the order safety, confidential, screen, agents, respond | `orchestrator/graph.py` | `LangGraph`, `__start__`, `start`, `route`, and nodes `classify`, `safety`, `confidential`, `screen`, `agents`, `respond` |
| Safety pre-screen | Fixed phrases send an emergency to the safety response before any model call | `agents/safety.py` | `start` → `safety` |
| Intent classifier | One structured call: intent, domain, search rewrite, sensitive hint | `routing/intents.py` | `classify_intent` → `llm.structured` |
| Sensitive screen and confidential route | The HR Agent screens possibly sensitive messages; a disclosure gets confidential channels and never a ticket | `agents/hr_agent.py` | `hr_agent_screen`, `confidential` (labels show `restricted`) |
| IT Agent | Triage, then self-service from IT guides; notes for any ticket that follows | `agents/it_agent.py` | `it_agent` → `llm.structured`, `answer_engine` |
| HR Agent | HR, onboarding and payroll answers | `agents/hr_agent.py` | `hr_agent` → `answer_engine` |
| Mixed handler | Each agent answers its own part, then code merges them | `agents/mixed.py`, `agents/base.py` | `it_agent` and `hr_agent` in one turn |
| Answer engine | Gate, grounded generation, validation, coverage | `answering/` | `answer_engine` (coverage, answer path, retrieved and cited passage IDs) |
| Retrieval | Query embedding and Qdrant cosine search | `retrieval/index.py`, `retrieval/vector_store.py` | `retrieve` (passage IDs, best cosine) → `llm.embed` |
| Grounded generation | Answers only from passages, treated as untrusted data | `answering/engine.py` | `generate_answer` (part statuses) → `llm.structured` |
| Model client | Timeouts, bounded retries and a fallback model | `llm/resilient.py`, `llm/openai_client.py` | `llm.structured`, `llm.embed` (model, tokens, cost) |
| Drafting flow | Offer, email, draft and edits | `drafting/flow.py`, `drafting/generation.py` | `respond` → `llm.structured` |
| Confirmation gate | The only code that creates tickets, one attempt per draft version | `drafting/gate.py` | `ticketing.create_ticket` (`status: created`) |
| SQLite ledger | Durable record of creation attempts; stores no email or ticket text | `drafting/ledger.py` | None (local) |
| Status flow | Reads tickets live, by exact email match | `status/flow.py` | `ticketing.find_by_email`, `ticketing.get_ticket`, `ticketing.get_employee_updates` |
| Ticketing interface | Jira adapter or in-memory mock; defaults to Jira | `ticketing/` | `ticketing.*` (provider, counts only) |
| Ingestion | Validates, chunks, embeds, then safely replaces the index | `tools/ingest.py`, `kb/`, `retrieval/index.py` | Not traced |
| Hybrid search, reranker | Enabled in the verified deployment: Qdrant BM25, weighted rank fusion, and local BGE cross-encoder reranking | `retrieval/` | Local BM25/BGE inference makes no LLM calls; the optional LLM reranker uses `llm.structured` |

## 5. Trust and security boundaries

| Boundary | What crosses it | Controls |
|---|---|---|
| Employee → SmartDesk | Untrusted messages | Safety pre-screen, classifier, sensitive screen; no model can create tickets or take actions |
| SmartDesk → OpenAI | Employee messages, conversation and retrieved passages; KB text for embedding. A disclosure reaches the classifier and screen, then is withheld from later turns. Pre-screened emergencies aren't sent | Explicit timeouts, bounded retries, key from environment |
| Knowledge Base → model | Passages | Wrapped as untrusted reference data; every citation is validated against what was retrieved |
| SmartDesk → Jira Cloud | Email, title, description, category and priority, only after confirmation; status reads by exact email | Confirmation gate, ledger; sensitive disclosures never go to Jira |
| SmartDesk → LangSmith (optional) | Step names, timings, models, tokens, intents, passage IDs and a random conversation ID; optional root question/answer capture | Metadata allow-list by default; content capture requires `SMARTDESK_LANGSMITH_CAPTURE_CONTENT=true`. Emails and configured secrets are masked; sensitive disclosures and safety requests are excluded. Internal prompts and full graph state remain redacted; other personal details in captured content may be uploaded |
| Local logs and ledger | Allow-listed event fields; references and hashes | No conversation text; emails scrubbed; both stored in the git-ignored `var/` or the log stream |

## 6. Enabled and optional features

| Feature | Default | Setting |
|---|---|---|
| Dense retrieval | **On** | `SMARTDESK_RETRIEVAL_MODE=dense` |
| IT and HR agents | **On** | `SMARTDESK_AGENTS=true` |
| Ticketing | **Real Jira** (`mock` for demos) | `SMARTDESK_TICKETING_PROVIDER` |
| Fallback chat model | Off unless set | `SMARTDESK_FALLBACK_MODEL` |
| Hybrid search (BM25 + RRF) | Off | `SMARTDESK_RETRIEVAL_MODE=hybrid` |
| Reranker | Off | `SMARTDESK_RERANK=true` |
| LangSmith tracing | Off | `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY` |
| Trace question/answer capture | Off | `SMARTDESK_LANGSMITH_CAPTURE_CONTENT=true` (requires workflow tracing) |

## 7. Verified facts

Read from the repository's code and data, not estimated.

| Fact | Value | Source |
|---|---|---|
| Approved documents | 34: IT 10, HR 11, Onboarding 6, Payroll 7 | `load_chunks` over `knowledge-base/documents/` |
| Chunks | 318: HR Policies 116, IT Support 88, Onboarding 51, Payroll & Compensation 63 | `load_chunks`, `var/index/manifest.json` |
| Embeddings | `text-embedding-3-small`, 1,536 dimensions | `var/index/manifest.json` |
| Chunking | 1,500-character target, 1 paragraph overlap | `ChunkingConfig`, manifest |
| Embedding batch | 64 chunks | `retrieval/index.py` |
| Top k, gate | 5, cosine 0.35 | `config.py` |
| Intents | 13 | `routing/intents.py` |
| Chat model | `gpt-4o-mini` | Local `.env` (model IDs are configuration) |
| Decisions | ADR-0001 to ADR-0008 | `docs/adr/` |
