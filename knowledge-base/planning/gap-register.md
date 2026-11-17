# Gap Register

- **Document ID:** PLAN-GAPS
- **Version:** 0.1
- **Review status:** approved 2026-11-01
- **Related:** `document-plan.md`, `coverage-matrix.md`; D-09, D-10, D-25; AC-H3

The topics the Knowledge Base **deliberately** leaves out, or only partly covers, so that SmartDesk's Escalation logic can be tested (IK §3.2, §3.4). Each gap has been checked against the Coverage Matrix: **none of them is an IK-required topic.** All are realistic questions a NovaTech employee might ask.

## Gap types

- **Full gap:** no KB document covers the topic. Expected: Answer Coverage *unanswered* → honest "I don't have that information" → Ticket offer.
- **Near-miss:** a related document exists but omits the specific fact. Expected: retrieval finds a plausible document, but the answer must **not** be inferred from it. Answer what *is* covered, if anything, state the missing part, and offer a Ticket for it (Partial Answer, D-08).

## Register

| ID | Topic | Type | Closest document (near-miss) | Example questions | Expected handling | Ticket Category |
|---|---|---|---|---|---|---|
| G-01 | Monitor flickering / display problems | Full gap | n/a | "My monitor has been flickering for two days." | Unanswered → Ticket offer (IK sample flow B) | IT |
| G-02 | Printer setup | Full gap | n/a | "How do I add the office printer to my laptop?" | Unanswered → Ticket offer | IT |
| G-03 | Office parking | Full gap | n/a | "Is there parking at the office? How do I get a parking pass?" | Unanswered → Ticket offer | HR *(temporary fallback: SmartDesk only has IT and HR Categories; in a real organisation Facilities would own this)* |
| G-04 | Relocation allowance | Full gap | n/a | "Does NovaTech pay for relocation if I move to Bengaluru?" | Unanswered → Ticket offer | HR |
| G-05 | Earned-leave encashment | Near-miss | HR-01 Leave Policy | "Can I encash my unused earned leave?"; "How many sick days do I get, and can I encash unused earned leave?" | Partial: answer the covered parts (e.g. entitlements, carry-forward up to 30 days); state that encashment isn't covered; offer a Ticket | HR |
| G-06 | Sabbatical leave | Near-miss | HR-01 Leave Policy (scope note: sabbaticals not covered) | "Can I take a 3-month sabbatical?" | Unanswered; must not invent from the general leave rules → Ticket offer | HR |
| G-07 | International business travel | Near-miss | HR-03 Expense Reimbursement (domestic and general expenses only) | "Can I claim my flight to a conference in Singapore?" | Partial: general claim process covered; international travel rules not covered → Ticket offer | HR |
| G-08 | Gym or wellness reimbursement | Near-miss | HR-06 Wellbeing and EAP | "Does NovaTech reimburse my gym membership?" | Unanswered; must not infer from the EAP content → Ticket offer | HR |
| G-09 | Tax treatment of stock options | Near-miss | PAY-03 ESOP (vesting and exercise only; tax out of scope) | "How are my ESOPs taxed when I exercise them?" | Partial or unanswered: vesting is covered, tax treatment isn't; no tax advice → Ticket offer | HR |
| G-10 | VPN on an unsupported OS | Near-miss | IT-02 VPN (Windows, macOS, Ubuntu only) | "How do I install the VPN on my Chromebook?" | Partial: state the supported platforms; installation on ChromeOS isn't covered → Ticket offer | IT |

**Totals:** 10 gaps (4 full, 6 near-miss), within the 8–12 target (AC-H3).

**Owner rule (2026-11-01):** all 10 gaps, including near-misses, must be **genuinely unanswerable** from the Knowledge Base. No document may contain information from which the missing fact could be inferred. Keyword checks during drafting are only a first filter. Each gap is **verified through RAG evaluation** (gap cases in the Evaluation Set, tickets 21–22): SmartDesk must not answer them with company-specific facts.

## Expansion check (2026-11-04)

The 16 expansion documents preserve every gap above: each near-miss is at most named in a neutral scope note. Closest new documents: G-01 and G-02 (IT-08), G-04 and G-09 (PAY-07), G-05 and G-06 (HR-08), G-07 (PAY-06), G-08 (HR-10), and G-10 (IT-06). Retrieval may now reach these documents for gap questions, so answering them correctly depends on grounding and coverage rather than on the retrieval gate alone. This needs a live check.

### Expansion scope boundaries

The expansion's scope notes also exclude six topics the Register above doesn't list. They aren't numbered gaps, so the Register's total stays at 10. The rules below apply to them, and they have near-miss checks in `evaluation/kb-expansion-set.yaml`.

| Topic | Scope note in | Check | Expected handling |
|---|---|---|---|
| Unpaid leave | HR-08 | K-G02 | Not covered → Ticket offer |
| Working from outside India | HR-09 | K-G07 | Not covered → Ticket offer |
| Corporate cards | PAY-06 | K-G08 | Not covered → Ticket offer |
| Changing the salary bank account | PAY-05 | K-G04 | Not covered → Ticket offer |
| Referral bonuses | PAY-07 | K-G05 | Not covered → Ticket offer |
| When a final settlement is paid | PAY-06 | K-G09 | Not covered → Ticket offer |

## Authoring rules for gaps

1. The Company Fact Sheet defines none of these topics. KB documents must not mention them, except for a neutral scope note in the near-miss documents (e.g. "This policy does not cover sabbaticals or leave encashment.").
2. Scope notes never hint at an answer (no "usually", no "contact X for details" that implies a rule).
3. Representative retrieval checks for each batch include the matching gap questions, with "not answerable" as the expected answer.

## Not gaps (handled by other behaviours)

These are separate Evaluation Set categories, not omissions:

- **Personal Requests** with self-service guidance (e.g. "How many sick days do I have left?" → PeopleHub > Leave > My Balance; D-02).
- **Out-of-Scope Requests** (e.g. cricket scores, weather; D-01).
- **Sensitive Disclosures** and **Safety Emergencies** (D-14).
