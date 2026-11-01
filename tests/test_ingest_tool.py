"""The `ingest` command builds the index and reports what it indexed (ticket 14)."""

from pathlib import Path

import pytest

from smartdesk.llm.fake import HashingEmbedder
from smartdesk.tools import ingest

FIXTURES = Path(__file__).parent / "fixtures" / "kb"


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("SMARTDESK_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-do-not-print-0123456789")
    monkeypatch.setenv("SMARTDESK_CHAT_MODEL", "chat-model-id")
    monkeypatch.setenv("SMARTDESK_EMBEDDING_MODEL", "embedding-model-id")
    monkeypatch.setenv("SMARTDESK_KB_DIR", str(FIXTURES))
    monkeypatch.setenv("SMARTDESK_INDEX_DIR", str(tmp_path / "index"))
    monkeypatch.setattr(ingest, "build_embedder", lambda settings: HashingEmbedder())
    return tmp_path / "index"


def test_ingest_builds_the_index_and_summarises_it(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = ingest.main([], env_file=None)

    out = capsys.readouterr().out
    assert exit_code == 0
    assert (env / "manifest.json").is_file()
    assert "Indexed 2 approved documents as 9 chunks" in out
    assert "IT Support: 5" in out and "HR Policies: 4" in out


def test_ingest_can_run_a_test_query_after_building(
    env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = ingest.main(["--query", "reset my password"], env_file=None)

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "Passwords and MFA > Resetting your password" in out


def test_ingest_reports_validation_problems_and_builds_nothing(
    env: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "broken-kb"
    broken.mkdir()
    (broken / "bad.md").write_text("no front matter\n", encoding="utf-8")
    monkeypatch.setenv("SMARTDESK_KB_DIR", str(broken))

    exit_code = ingest.main([], env_file=None)

    assert exit_code == 1
    assert "missing YAML front matter" in capsys.readouterr().out
    assert not env.exists()


def test_a_failed_replacement_is_never_reported_as_success(
    env: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing_build(*args: object, **kwargs: object) -> None:
        raise ingest.IndexReplacementError(
            "Couldn't install the new index. The previous index was restored."
        )

    monkeypatch.setattr(ingest, "build_index", failing_build)

    exit_code = ingest.main([], env_file=None)

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "Index NOT updated" in out and "previous index was restored" in out
    assert "Indexed" not in out
