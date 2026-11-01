"""Deterministic display rules (ticket 16): quoting, label clean-up and clarifying questions."""

from smartdesk.answering.presentation import clarifying_question, clean_answer, quoted_part
from smartdesk.kb.chunking import Chunk


def chunk(document_id: str, title: str, *section_path: str) -> Chunk:
    return Chunk(
        chunk_id=f"{document_id}#{len(section_path)}",
        document_id=document_id,
        title=title,
        section_path=section_path,
        domain="IT Support",
        category="IT",
        version="1.0",
        effective_date="2026-04-01",
        source_path="x.md",
        text="text",
        content_hash="0",
    )


# --- quoted_part: only whole words from the Employee's own message ----------------------------


def test_quotes_are_whole_word_phrases_from_the_message() -> None:
    assert quoted_part("ark", "Is there parking at the office?") is None
    assert quoted_part("is there parking", "Is there parking at the office?") == "Is there parking"


def test_quotes_may_span_punctuation_in_the_message() -> None:
    message = "How many sick days, and can I encash leave?"

    assert quoted_part("sick days and can I encash leave", message) == (
        "sick days, and can I encash leave"
    )


def test_very_short_or_invented_phrases_are_not_quoted() -> None:
    assert quoted_part("PTO", "What is PTO?") is None  # below the minimum phrase length
    assert quoted_part("HR pays 50%", "Can I encash leave?") is None


# --- clean_answer: remove label artifacts, keep genuine Knowledge Base terms ------------------


def test_label_artifacts_are_removed_in_any_common_form() -> None:
    answer = (
        "Use the portal (P1). Then sign in [p2, P3]. Approve MFA (P1; P2). Wait (P1\u2013P3). "
        "Read the FAQ (see P4). Done (sources: P1 and P2)."
    )

    assert clean_answer(answer, ["passage text"]) == (
        "Use the portal. Then sign in. Approve MFA. Wait. Read the FAQ. Done."
    )


def test_genuine_policy_terms_are_kept() -> None:
    passage = "Critical (P1) incidents are handled 24x7. Priority P1 means production is down."

    cleaned = clean_answer(
        "A Critical (P1) incident is handled 24x7 (P2). Priority P1 applies.", [passage]
    )

    assert cleaned == "A Critical (P1) incident is handled 24x7. Priority P1 applies."


# --- clarifying_question: built from passage metadata ----------------------------------------


def test_options_from_different_documents_make_one_clarifying_question() -> None:
    question = clarifying_question(
        [
            chunk("IT-01", "Passwords and MFA", "Setting up MFA"),
            chunk("IT-02", "VPN", "Connecting"),
        ],
        allow_single_document=False,
    )

    assert question is not None and question.count("?") == 1
    assert "Passwords and MFA (Setting up MFA)" in question and "VPN (Connecting)" in question


def test_options_within_one_document_need_the_overview_retry_first() -> None:
    options = [
        chunk("HR-01", "Leave Policy", "Sick leave"),
        chunk("HR-01", "Leave Policy", "Earned leave"),
    ]

    assert clarifying_question(options, allow_single_document=False) is None
    question = clarifying_question(options, allow_single_document=True)
    assert question == (
        "Your question could be about a few different topics in Leave Policy: "
        "Sick leave or Earned leave. Which one do you mean?"
    )


def test_options_that_collapse_to_one_are_not_a_real_choice() -> None:
    same = [chunk("A", "Same title", "Same section"), chunk("B", "Same title", "Same section")]

    assert clarifying_question(same, allow_single_document=False) is None


def test_faq_questions_and_empty_sections_never_add_question_marks_or_crash() -> None:
    question = clarifying_question(
        [chunk("IT-01", "Passwords", "FAQ", "Can I reuse a password?"), chunk("IT-02", "VPN")],
        allow_single_document=False,
    )

    assert question is not None and question.count("?") == 1
