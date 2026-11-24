<p align="center">
  <a href="../README.md">Overview</a> &nbsp; | &nbsp;
  <a href="architecture-and-configuration.md">Architecture &amp; Configuration</a> &nbsp; | &nbsp;
  <a href="setup-and-deployment.md">Setup &amp; Deployment</a> &nbsp; | &nbsp;
  <strong>Evaluation</strong>
</p>

---

<a id="evaluation"></a>

<p><strong>Evaluation</strong></p>

<a id="tests"></a>

<details>
<summary><strong>Tests</strong></summary>

Run these commands from the repository root after installing dependencies with `uv sync --locked`:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
```

The tests use offline models and mocked integrations, so they do not require API credentials or create real Jira tickets. They cover routing, answer validation, ticket confirmation, account access, saved conversations, and UI behavior.

Live retrieval and answer-quality evaluations are separate. See [Evaluation and Results](#evaluation-and-results) for running them with your own API credentials.

</details>

<a id="evaluation-and-results"></a>

<details>
<summary><strong>Evaluation and Results</strong></summary>

SmartDesk evaluates three parts of the application:

- **Routing:** whether requests reach the correct workflow and specialist.
- **Retrieval:** whether search returns the relevant knowledge-base passages.
- **Answer quality:** whether responses are correct, grounded, relevant, cited, and appropriately escalated.

Open **Discover SmartDesk > Quality Checks** to run evaluations or review saved results. Results can be published to **LangSmith** for comparison. Live evaluations require API credentials and may incur charges; evaluation ticket operations use mock ticketing.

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

See the [evaluation guide](../evaluation/README.md) and [results review](../evaluation/reports/november-2026-export-review.md) for datasets, scoring details, and known issues.

</details>
