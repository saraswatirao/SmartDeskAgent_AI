# SmartDesk AI

An IT & HR help desk agent for **NovaTech Solutions**, a fictional company. SmartDesk answers employee questions from a curated knowledge base, escalates questions it can't answer as Jira tickets (only after the employee confirms), and reports ticket status.

> **Status:** early development (walking skeleton). The full README, covering setup, environment variables, populating the knowledge base, the architecture diagram, evaluation and known limitations, arrives with ticket 23.

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/). uv installs the pinned Python 3.12 automatically.

```bash
uv sync                      # install Python 3.12 and all dependencies from uv.lock
cp .env.example .env         # then edit .env; never commit it
uv run python -m smartdesk.tools.check_models   # check which models your OpenAI key can use
uv run python -m smartdesk.tools.ingest         # build the retrieval index from the approved KB
uv run streamlit run src/smartdesk/ui/streamlit_app.py
```

## Development

```bash
uv run ruff check .          # lint
uv run ruff format --check . # formatting
uv run pyright               # type check
uv run pytest                # unit and mock-integration tests (no real credentials needed)
```

## Project documents

- `docs/decision-log.md`: approved decisions, assumptions and validation tasks
- `docs/adr/`: architecture decision records
- `GLOSSARY.md`: domain vocabulary
- `.scratch/smartdesk-ai/`: specification and implementation tickets
