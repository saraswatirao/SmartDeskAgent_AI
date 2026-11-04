"""Specialist agents (ticket 33) and the Safety and Confidentiality handling (ticket 18).

The LangGraph orchestrator routes a classified message to the IT Agent, the HR Agent, both (a
mixed question), or the fixed safety response. Each agent makes bounded decisions of its own
with one structured model call (triage or screening) plus domain-aware retrieval, and returns
an ordinary `TurnOutcome`. Ticket creation stays outside the agents: an agent can only start
the existing draft flow or make an Escalation Offer, and the confirmation gate, ledger and Jira
adapter are unchanged.
"""
