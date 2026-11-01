# 01: Walking skeleton

**Priority:** P0 · **Spec:** AC-J2, AC-K1, AC-K2 (privacy rules), AC-G10 (configuration part), AC-L2, AC-L4 · **Decisions:** D-16, D-17, D-19, D-20, D-23

**What to build:** An Employee opens the Streamlit chat, types a message, and gets a reply produced by the Application Service through a minimal LangGraph graph using a scripted fake model. The project installs and runs from a clean clone with uv on Python 3.12, validates its configuration at startup, and runs CI checks on every push.

**Blocked by:** None (can start immediately)

**Status:** done (2026-10-31; approved by Owner after working-tree review. The CI checkbox completes on the first push.)

- [x] Project installs from a clean clone with uv on Python 3.12, with a committed lock file; pinned versions of LangGraph, Streamlit, the Qdrant client and Pydantic install together (VT-04; Ragas is checked later, in ticket 25)
- [x] Typed settings load from environment variables; a safe example configuration lists every variable with placeholders; missing required settings are reported by name, never by value
- [x] The Streamlit UI calls only the Application Service; the Application Service drives a minimal LangGraph graph with an in-memory checkpointer keyed by Session
- [x] An LLM Provider interface exists, with a scripted fake model used by all automated tests
- [x] Structured logging baseline that never writes secrets, raw Employee emails, conversation content or Ticket descriptions
- [x] A scripted-conversation test at the Application Service seam passes without a browser and without real credentials
- [ ] GitHub Actions runs Ruff, Pyright (standard mode) and pytest on pushes and pull requests, with no real credentials. _Workflow written, and the same commands pass locally; not yet run on GitHub because nothing has been pushed._

## Comments

**2026-10-31, implementation notes.** Resolved versions (VT-04, Python 3.12.16): LangGraph 1.2.19, langchain-core 1.7.3, Streamlit 1.66.1, qdrant-client 1.20.0, Pydantic 2.14.2, pydantic-settings 2.16.2. Only the `offline` provider exists for now; `openai` arrives in ticket 05. Awaiting Owner review.
