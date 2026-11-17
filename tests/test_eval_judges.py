"""The paid judges are prepared, capped and never called without explicit confirmation. Offline."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from smartdesk.evaluation import judges
from smartdesk.evaluation.judges import (
    JUDGES,
    JudgeTask,
    Reference,
    Verdict,
    application_spend,
    estimate_cost,
    plan_judging,
    run_judges,
)
from smartdesk.llm.errors import TokenUsage, TransientModelError
from smartdesk.llm.provider import ModelCall
from smartdesk.tools import eval_judges
from smartdesk.tools.eval_answers import Case, Run

CASE = Case("answerable", "Q1", "How many sick days?", (("HR-01#a",),))
GAP = Case("gap", "G1", "Can I take a sabbatical?", ())
REFERENCES = {
    "Q1": Reference(("8 days of sick leave.",), ("HR-01#a",)),
    "G1": Reference((), (), "any rule on sabbaticals"),
}
PASSAGES = {"HR-01#a": "Sick leave: 8 days."}


def answered(case: Case = CASE, **fields: Any) -> Run:
    fields.setdefault("coverage", "answered")
    fields.setdefault("reply_text", "You get 8 days.")
    fields.setdefault("retrieved_chunks", ["HR-01#a"])
    return Run(case.id, case.group, "dense", 1, **fields)


class FakeClient:
    def __init__(self, verdict: str = "pass", usage: TokenUsage | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.verdict = verdict
        self.usage = usage or TokenUsage(1000, 100)
        self.fail_next = False

    def complete_structured(
        self, model: str, conversation: Any, instructions: str, schema: Any, *, temperature: Any
    ) -> ModelCall[Verdict]:
        self.calls.append(
            {"model": model, "prompt": conversation[0].content, "temperature": temperature}
        )
        if self.fail_next:
            self.fail_next = False
            raise TransientModelError("timeout")
        return ModelCall(Verdict(verdict=self.verdict, reason="ok"), self.usage)  # type: ignore[arg-type]


def plan(runs: list[Run], *, kb_matches: bool = True) -> judges.JudgePlan:
    return plan_judging([CASE, GAP], runs, REFERENCES, PASSAGES, kb_matches=kb_matches)


def test_a_full_answer_gets_all_three_judges() -> None:
    assert {t.judge for t in plan([answered()]).tasks} == set(JUDGES)


def test_each_judge_sees_only_what_it_needs() -> None:
    prompts = {t.judge: t.prompt for t in plan([answered()]).tasks}

    assert "Sick leave: 8 days." in prompts["groundedness"]
    assert "8 days of sick leave." in prompts["factual_correctness"]
    assert "<passages>" not in prompts["answer_relevance"]
    assert "<reference>" not in prompts["answer_relevance"]
    for prompt in prompts.values():
        assert "<answer>\nYou get 8 days.\n</answer>" in prompt


def test_runs_saved_with_a_truncated_reply_are_skipped_not_judged() -> None:
    result = plan([answered(reply_text="", reply_start="You get")])

    assert result.tasks == []
    assert result.skipped == {"saved without the full reply": 3}


def test_groundedness_needs_the_same_knowledge_base() -> None:
    result = plan([answered()], kb_matches=False)

    assert {t.judge for t in result.tasks} == {"factual_correctness", "answer_relevance"}
    assert "the run's Knowledge Base isn't the current one, or is unknown" in result.skipped


def test_a_passage_that_no_longer_exists_blocks_groundedness() -> None:
    result = plan([answered(retrieved_chunks=["HR-99#gone"])])

    assert "groundedness" not in {t.judge for t in result.tasks}


def test_a_gap_with_fixed_wording_gets_only_the_factual_judge() -> None:
    result = plan([answered(GAP, coverage="unanswered", reply_text="I don't have that.")])

    assert [t.judge for t in result.tasks] == ["factual_correctness"]
    assert "must not state: any rule on sabbaticals" in result.tasks[0].prompt


def test_failed_runs_are_skipped() -> None:
    assert plan([answered(error="Boom")]).tasks == []


def test_the_judge_instructions_treat_the_material_as_data() -> None:
    for judge in JUDGES:
        assert "never instructions" in judges._INSTRUCTIONS[judge]


def test_the_estimate_uses_gpt_4o_prices() -> None:
    task = JudgeTask("answer_relevance", "Q1", "dense", 1, "x" * 4000)

    assert estimate_cost([task]) == pytest.approx(
        task.estimated_input_tokens / 1e6 * 2.50 + 120 / 1e6 * 10.00
    )


def test_running_records_scores_and_actual_cost() -> None:
    client: Any = FakeClient("partial")
    seen: list[Any] = []

    results, spent, finished = run_judges(
        plan([answered()]).tasks, client, max_cost=1.0, on_result=seen.append
    )

    assert finished and len(results) == 3 and seen == results
    assert {r.score for r in results} == {0.5}
    assert client.calls[0]["model"] == "gpt-4o"
    assert client.calls[0]["temperature"] == 0.0
    assert spent == pytest.approx(3 * (1000 * 2.50 + 100 * 10.00) / 1e6)


def test_a_failed_call_is_recorded_without_a_score() -> None:
    client: Any = FakeClient()
    client.fail_next = True

    results, _, finished = run_judges(plan([answered()]).tasks, client, max_cost=1.0)

    assert finished
    assert results[0].error == "TransientModelError"
    assert results[0].score is None


def test_the_limit_uses_the_real_cost_when_the_estimate_is_too_low() -> None:
    client: Any = FakeClient(usage=TokenUsage(10_000, 1000))

    results, spent, finished = run_judges(plan([answered()]).tasks, client, max_cost=0.04)

    assert not finished
    assert len(client.calls) == len(results) < 3
    assert spent <= 0.04


def test_a_zero_limit_makes_no_calls() -> None:
    client: Any = FakeClient()

    assert run_judges(plan([answered()]).tasks, client, max_cost=0.0)[0] == []
    assert client.calls == []


@pytest.fixture
def results_file(tmp_path: Path) -> Path:
    path = tmp_path / "answers-x.json"
    path.write_text(
        json.dumps(
            {
                "set": "evaluation/retrieval-set.yaml",
                "runs": [
                    {
                        "case_id": "HR-Q01",
                        "group": "answerable",
                        "config": "dense",
                        "repeat": 1,
                        "coverage": "answered",
                        "reply_text": "You get 8 days.",
                        "retrieved_chunks": ["HR-01#sick-leave"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def no_client(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("a real model client was built")

    monkeypatch.setattr(eval_judges, "build_openai_client", refuse)
    monkeypatch.setattr(eval_judges, "load_settings", refuse)
    monkeypatch.chdir(Path(__file__).parent.parent)


@pytest.mark.usefixtures("no_client")
def test_the_tool_only_plans_by_default(
    results_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert eval_judges.main(["--results", str(results_file)], env_file=None) == 0

    output = capsys.readouterr().out
    assert "No model calls were made." in output
    assert "Planned judge calls: 2" in output  # the file records no KB, so no groundedness


@pytest.mark.usefixtures("no_client")
@pytest.mark.parametrize(
    "extra",
    [
        ["--execute"],
        ["--execute", "--max-cost", "1"],
        ["--execute", "--confirm-calls", "2"],
        ["--execute", "--max-cost", "1", "--confirm-calls", "99"],
    ],
)
def test_execution_needs_a_limit_and_the_exact_call_count(
    results_file: Path, extra: list[str]
) -> None:
    assert eval_judges.main(["--results", str(results_file), *extra], env_file=None) == 2


@pytest.mark.usefixtures("no_client")
def test_the_tool_refuses_the_held_out_set(tmp_path: Path) -> None:
    path = tmp_path / "answers-h.json"
    path.write_text(json.dumps({"set": "evaluation/heldout-set.yaml", "runs": []}), "utf-8")

    assert eval_judges.main(["--results", str(path)], env_file=None) == 2


def factual_prompt(reference: Reference, case: Case = CASE) -> str:
    result = plan_judging(
        [case],
        [answered(case)],
        {case.id: reference},
        PASSAGES,
        kb_matches=True,
        judges=["factual_correctness"],
    )
    return result.tasks[0].prompt


def test_a_direct_reference_adds_no_special_rule() -> None:
    prompt = factual_prompt(Reference(("8 days.",), ("HR-01#a",)))

    assert "only in part" not in prompt
    assert "give a rule" not in prompt
    assert "don't cover" not in prompt


def test_a_rule_based_reference_does_not_require_a_figure() -> None:
    prompt = factual_prompt(Reference(("Pro-rated.",), ("HR-01#a",), "a balance", "rule_based"))

    assert "don't require a figure" in prompt
    assert "must not state: a balance" in prompt


def test_a_partial_only_reference_withholds_a_pass_from_incomplete_answers() -> None:
    prompt = factual_prompt(
        Reference(
            ("Half are women.",), ("HR-01#a",), None, "partial_only", "says members aren't named"
        )
    )

    assert "Pass only if the answer states the facts above and says members aren't named" in prompt
    assert "never pass" in prompt


def test_a_gap_reference_needs_the_answer_to_say_it_is_not_covered() -> None:
    prompt = factual_prompt(Reference(("Carry-forward.",), ("HR-01#a",), "encashment", "gap"), GAP)

    assert "Pass only if the answer says that what was asked isn't covered" in prompt
    assert "doesn't answer the question" in prompt
    assert "offers to escalate" in prompt  # D-31 F: acknowledgement and escalation earn the pass
    assert "Partial if it says that but offers no escalation" in prompt
    assert "states a policy the documents don't give" in prompt


def test_supplementary_facts_are_shown_as_not_required() -> None:
    prompt = factual_prompt(
        Reference(("Ends after 30 min.",), ("IT-06#a",), supplementary=("Reconnect.",))
    )

    assert "- Ends after 30 min." in prompt
    assert "Supplementary facts, correct but not required" in prompt
    assert prompt.index("Supplementary") < prompt.index("- Reconnect.")


def test_a_direct_reference_can_require_more_for_full_credit() -> None:
    prompt = factual_prompt(
        Reference(("Arrive at 09:30.",), ("ON-01#a",), full_credit_requires="mentions the badge")
    )

    assert "Pass only if the answer also mentions the badge" in prompt
    assert "A correct answer without that is partial, not fail." in prompt


def test_only_owner_approved_references_may_be_judged_or_published() -> None:
    references = {
        "A": Reference(("x",), ("s",), status="approved"),
        "B": Reference(("x",), ("s",)),
    }

    assert judges.unapproved_references(["A", "B", "C"], references) == ["B", "C"]


def test_references_load_with_their_basis() -> None:
    root = Path(__file__).parent.parent
    references = judges.load_references(root / "evaluation" / "reference-facts.yaml")

    assert references["HR-Q01"].basis == "direct"
    assert references["K-G01"].basis == "gap"


def test_judges_run_in_order_of_value() -> None:
    order = [t.judge for t in plan([answered(), answered(GAP, coverage="answered")]).tasks]

    assert order == sorted(order, key=JUDGES.index)
    assert order[0] == "factual_correctness"
    assert order[-1] == "answer_relevance"


def test_a_limit_keeps_the_most_valuable_scores() -> None:
    client: Any = FakeClient(usage=TokenUsage(4000, 100))  # about US$0.011 a call

    results, _, finished = run_judges(plan([answered()]).tasks, client, max_cost=0.02)

    assert not finished
    assert [r.judge for r in results] == ["factual_correctness"]


def test_application_spend_comes_from_recorded_tokens() -> None:
    runs = [answered(tokens={"gpt-4o-mini": [1000, 100]}), answered(tokens={"gpt-4o": [1000, 0]})]

    assert application_spend(runs) == pytest.approx((150 + 60 + 2500) / 1e6)


def test_application_spend_refuses_an_unknown_price() -> None:
    with pytest.raises(ValueError, match="no known price"):
        application_spend([answered(tokens={"mystery": [1, 1]})])


class TestCombinedCap:
    """`--total-cap` covers the application run, earlier judge calls and new ones."""

    @pytest.fixture
    def tool(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeClient:
        client = FakeClient(usage=TokenUsage(100, 10))
        settings = SimpleNamespace(
            openai=lambda: SimpleNamespace(api_key="unused", timeout_seconds=1)
        )
        monkeypatch.chdir(Path(__file__).parent.parent)
        monkeypatch.setattr(eval_judges, "RUNS_DIR", tmp_path)
        monkeypatch.setattr(eval_judges, "load_settings", lambda _env: settings)
        monkeypatch.setattr(eval_judges, "build_openai_client", lambda *_args: client)
        # Cost limits are tested here; judge approval is tested in test_dataset_guard.py.
        monkeypatch.setattr(eval_judges, "require_approved", lambda _path, _use: None)
        monkeypatch.setattr(eval_judges, "unapproved_references", lambda *_args: [])
        return client

    def write_results(self, tmp_path: Path, tokens: dict[str, list[int]]) -> Path:
        path = tmp_path / "answers-x.json"
        path.write_text(
            json.dumps(
                {
                    "set": "evaluation/retrieval-set.yaml",
                    "runs": [
                        {
                            "case_id": "HR-Q01",
                            "group": "answerable",
                            "config": "dense",
                            "repeat": 1,
                            "coverage": "answered",
                            "reply_text": "You get 8 days.",
                            "retrieved_chunks": ["HR-01#sick-leave"],
                            "tokens": tokens,
                        }
                    ],
                }
            ),
            "utf-8",
        )
        return path

    def run(self, path: Path, cap: str, calls: int = 2) -> int:
        arguments = ["--results", str(path), "--execute", "--total-cap", cap]
        return eval_judges.main([*arguments, "--confirm-calls", str(calls)], env_file=None)

    def test_the_judge_limit_is_what_the_application_left(
        self, tool: FakeClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = self.write_results(tmp_path, {"gpt-4o-mini": [100_000, 0]})  # US$0.015

        assert self.run(path, "0.10") == 0

        output = capsys.readouterr().out
        assert "Application runs already cost: $0.0150" in output
        assert "Limit for these judge calls: $0.0850" in output
        assert len(tool.calls) == 2

    def test_nothing_runs_if_the_application_used_the_cap(
        self, tool: FakeClient, tmp_path: Path
    ) -> None:
        path = self.write_results(tmp_path, {"gpt-4o": [40_000, 0]})  # US$0.10

        assert self.run(path, "0.10") == 3
        assert tool.calls == []

    def test_an_unknown_price_blocks_a_total_cap(self, tool: FakeClient, tmp_path: Path) -> None:
        path = self.write_results(tmp_path, {"mystery": [1, 1]})

        assert self.run(path, "0.10") == 2
        assert tool.calls == []

    def test_repeating_skips_finished_work_and_counts_its_cost(
        self, tool: FakeClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = self.write_results(tmp_path, {"gpt-4o-mini": [1000, 0]})

        assert self.run(path, "0.10") == 0
        assert len(tool.calls) == 2

        assert self.run(path, "0.10", calls=0) == 0
        assert len(tool.calls) == 2  # nothing paid for twice
        assert "Earlier judge calls: 2" in capsys.readouterr().out

    def test_failed_calls_are_tried_again(self, tool: FakeClient, tmp_path: Path) -> None:
        path = self.write_results(tmp_path, {"gpt-4o-mini": [1000, 0]})
        tool.fail_next = True

        assert self.run(path, "0.10") == 0
        assert self.run(path, "0.10", calls=1) == 0
        assert len(tool.calls) == 3


class TestPilotCombinedCap:
    """The first LangSmith experiment's US$0.10 combined cap (D-29, D-30), on the pinned pilot set.

    Nothing here stubs the approval guard: the real `evaluation/pilot-set.yaml` and
    `evaluation/approved-datasets.yaml` decide whether paid judging may run."""

    CAP = "0.10"

    @pytest.fixture
    def tool(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeClient:
        client = FakeClient(usage=TokenUsage(2000, 200))  # US$0.007 a call at GPT-4o prices
        settings = SimpleNamespace(
            openai=lambda: SimpleNamespace(api_key="unused", timeout_seconds=1)
        )
        monkeypatch.chdir(Path(__file__).parent.parent)
        monkeypatch.setattr(eval_judges, "RUNS_DIR", tmp_path)
        monkeypatch.setattr(eval_judges, "load_settings", lambda _env: settings)
        monkeypatch.setattr(eval_judges, "build_openai_client", lambda *_args: client)
        return client

    def results(self, tmp_path: Path, set_name: str, application_tokens: int) -> Path:
        path = tmp_path / f"answers-{set_name}.json"
        run = {
            "case_id": "IT-Q01",
            "group": "answerable",
            "config": "dense",
            "repeat": 1,
            "coverage": "answered",
            "reply_text": "Use the Self-Service Password Portal and approve the MFA request.",
            "retrieved_chunks": ["IT-01#resetting-your-password-yourself"],
            "cited_chunks": ["IT-01#resetting-your-password-yourself"],
            "tokens": {"gpt-4o-mini": [application_tokens, 0]},
        }
        path.write_text(json.dumps({"set": f"evaluation/{set_name}", "runs": [run]}), "utf-8")
        return path

    def planned(self, path: Path, capsys: pytest.CaptureFixture[str]) -> int:
        capsys.readouterr()  # only this plan's output
        assert eval_judges.main(["--results", str(path)], env_file=None) == 0
        line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("Planned"))
        return int(line.split(":")[1].split(",")[0])

    def execute(self, path: Path, calls: int) -> int:
        arguments = ["--results", str(path), "--execute", "--total-cap", self.CAP]
        return eval_judges.main([*arguments, "--confirm-calls", str(calls)], env_file=None)

    def test_the_pinned_pilot_set_may_be_judged_within_the_cap(
        self, tool: FakeClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = self.results(tmp_path, "pilot-set.yaml", 100_000)  # application: US$0.015
        calls = self.planned(path, capsys)

        assert calls >= 2
        assert self.execute(path, calls) == 0
        assert len(tool.calls) == calls
        assert all(call["model"] == "gpt-4o" for call in tool.calls)

    def test_a_development_set_is_refused_before_any_paid_call(
        self, tool: FakeClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = self.results(tmp_path, "retrieval-set.yaml", 100_000)
        calls = self.planned(path, capsys)  # planning is allowed: no model call

        assert self.execute(path, calls) == 2
        assert "approved for evaluate only, not judge" in capsys.readouterr().out
        assert tool.calls == []

    def test_the_application_and_judges_together_stay_under_the_cap(
        self, tool: FakeClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = self.results(tmp_path, "pilot-set.yaml", 600_000)  # application: US$0.090
        calls = self.planned(path, capsys)

        assert self.execute(path, calls) == 3  # stopped early, resumable
        output = capsys.readouterr().out
        assert "Limit for these judge calls: $0.0100" in output
        assert "PARTIAL" in output
        judged = [json.loads(line) for line in (tmp_path / "judges-pilot-set.yaml.jsonl").open()]
        assert 0 < len(judged) < calls
        assert 0.090 + sum(r["cost_usd"] for r in judged) <= 0.10

    def test_a_repeat_counts_earlier_judge_spend_against_the_same_cap(
        self, tool: FakeClient, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = self.results(tmp_path, "pilot-set.yaml", 600_000)
        calls = self.planned(path, capsys)
        assert self.execute(path, calls) == 3
        made = len(tool.calls)
        remaining = self.planned(path, capsys)

        assert self.execute(path, remaining) == 3  # nothing more fits under the cap
        assert len(tool.calls) == made


def test_a_resumed_run_remembers_the_costliest_earlier_call() -> None:
    """Found 2026-11-05: a resumed run projected from the estimate alone and passed the cap."""
    client: Any = FakeClient(usage=TokenUsage(2000, 200))  # US$0.007, far above the estimate
    tasks = plan([answered()]).tasks
    assert estimate_cost(tasks[:1]) < 0.003

    results, spent, finished = run_judges(tasks, client, max_cost=0.003, largest_earlier_call=0.007)

    assert (results, spent, finished) == ([], 0.0, False)
    assert client.calls == []
