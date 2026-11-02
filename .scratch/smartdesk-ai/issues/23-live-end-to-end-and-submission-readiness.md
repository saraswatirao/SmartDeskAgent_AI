# 23: Live end-to-end verification and submission readiness

**Priority:** P0 · **Spec:** AC-J1, AC-L1 – AC-L4, AC-K1, D-27 deliverables · **Decisions:** D-16 (definition of done), D-18, D-27

**What to build:** All three mandatory IK workflows are demonstrated end to end in the UI against the live Jira site, with safety handling, the approved Knowledge Base and evaluation results in place. The repository is ready to submit: README, architecture diagram, KB files, evaluation report, and a demo checklist for recording.

**Blocked by:** 09, 18, 19, 20, 22 (which in turn require every P0 code ticket, the approved KB batches 10–13, and the Evaluation Set 21)

**Status:** ready-for-agent

- [ ] Live end-to-end run against real Jira: Knowledge Base answer with Citations; Unanswered Question → draft → confirmation → ticket key and link; Ticket Status Check with list, selection and Employee-Visible Updates
- [ ] Safety Emergency and Sensitive Disclosure behaviour verified manually in the UI
- [ ] All CI gates are green, including zero unauthorised Ticket creations
- [ ] README: setup with uv on Python 3.12, environment-variable list, how to populate the Knowledge Base, how to run, approach summary, known limitations, Jira setup guide for graders, clearly labelled mock mode, how AI tools were used, and example scenarios
- [ ] Architecture diagram of components and data flow
- [ ] Knowledge Base files, Gap Register and evaluation report are present; no secrets, `.env` or confidential IK material in the repository
- [ ] A demo checklist covering all three flows is ready for recording (formats per OQ-28)

## Comments

**2026-11-02, from ticket 04.** The README Jira setup guide must tell graders to create a project with a **Task** work type whose form has the custom fields **Employee Email** (single-line text), **Support Category** (dropdown with IT and HR) and **SmartDesk Reference** (single-line text), plus Priority; then run `uv run python -m smartdesk.tools.check_jira`. Use a placeholder site URL, never the Owner's.

