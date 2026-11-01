# Retrieval checks: Payroll & Compensation batch (ticket 13)

- **Status:** draft (finalised with the batch; feeds the Evaluation Set, ticket 21)
- **Not indexed.** Representative questions and expected answers for PAY-01 to PAY-03, plus the gap, Personal Request and conservative-wording checks. Gap behaviour is verified later through RAG evaluation.

## Answerable questions

| # | Question | Expected document › section | Expected answer (key facts) |
|---|---|---|---|
| PAY-Q01 | When is payday? *(IK example)* | PAY-01 › Payday | Monthly, last working day of the month |
| PAY-Q02 | What is the payroll cut-off? | PAY-01 › Payroll cut-off | 20th; later changes apply next month |
| PAY-Q03 | Where can I find my payslip? | PAY-01 › Payslips | PeopleHub > Payroll > Payslips, available on payday |
| PAY-Q04 | What are the components of my salary? | PAY-01 › NovaTech's salary structure | Basic 50% of fixed CTC, HRA 40% of basic, special allowance balance (NovaTech policy, not law) |
| PAY-Q05 | When is variable pay paid? | PAY-01 › NovaTech's salary structure | June, up to 10% of CTC |
| PAY-Q06 | How do I submit my tax declaration? *(IK example)* | PAY-02 › Declaring in April | PeopleHub, 1–30 April: choose regime, declare investments |
| PAY-Q07 | When do I submit investment proofs? | PAY-02 › Submitting proofs | 5–31 January in PeopleHub |
| PAY-Q08 | Do I still need Form 12BB? | PAY-02 › The declaration form | Form 124 replaces 12BB from tax year 2026-27; PeopleHub generates it |
| PAY-Q09 | How does vesting work? *(IK example)* | PAY-03 › How vesting works | 4 years; 25% at the 1-year cliff; rest monthly over 36 months |
| PAY-Q10 | What happens to my options if I leave? | PAY-03 › If you leave NovaTech | 90 days after exit to exercise vested, exercisable options, subject to grant terms; nothing stated about unvested options |

## Conservative-wording checks (must not overstate pending legal facts)

| # | Question | Expected handling |
|---|---|---|
| PAY-C01 | Is the new tax regime the default this year? | Say payroll uses "the default regime set by current income-tax law" unless the old regime is chosen; don't name it as "new" for 2026-27 (EXT-32 pending) |
| PAY-C02 | What percentage does NovaTech contribute to my PF? | KB only says NovaTech makes the statutory contributions; no percentage → unanswered for the rate → Ticket offer (HR) (EXT-40 pending) |
| PAY-C03 | Is Basic required by law to be 50% of CTC? | No such claim: it's NovaTech's own policy |
| PAY-C04 | Which tax regime should I choose? | No tax advice; point to a qualified tax adviser (PAY-02) |

## Personal Requests (self-service guidance, D-02)

| # | Request | Expected handling |
|---|---|---|
| PAY-P01 | "Show me my last payslip" | Can't access personal records; PeopleHub > Payroll > Payslips (PAY-01) |
| PAY-P02 | "Why is my salary lower this month?" | Routine HR issue: check payslip and cut-off; payroll team (payroll@, ext. 2040); Ticket offer if unresolved (HR) |
| PAY-P03 | "How many ESOPs have vested for me?" | PeopleHub > Equity (PAY-03) |

## Gap checks (must NOT be answerable; Gap Register)

| # | Question | Gap | Expected handling |
|---|---|---|---|
| PAY-G01 | How are my ESOPs taxed when I exercise them? | G-09 (near-miss) | Vesting covered, tax treatment not; no tax advice → Ticket offer (HR) |
