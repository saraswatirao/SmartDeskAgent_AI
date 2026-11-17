# Retrieval checks: KB expansion batch

- **Status:** draft, awaiting Owner review
- **Not indexed.** Representative questions and expected answers for documents IT-06 to IT-10, HR-08 to HR-11, ON-04 to ON-06 and PAY-04 to PAY-07, plus near-miss checks. Machine-readable labels are in `evaluation/kb-expansion-set.yaml`.

## Answerable questions

| # | Question | Expected document › section | Expected answer (key facts) |
|---|---|---|---|
| K-IT01 | Why does my VPN keep disconnecting? | IT-06 › Why NovaConnect disconnects | Ends after 30 minutes without activity or 12 hours connected; reconnect and approve MFA |
| K-IT02 | NovaConnect says client out of date | IT-06 › NovaConnect error messages | Install the latest version from NovaDesk IT Portal > Software > NovaConnect VPN |
| K-IT03 | How do I sign in with MFA when my phone has no data connection? | IT-07 › Signing in without a data connection | Use the 6-digit code in Microsoft Authenticator; works offline |
| K-IT04 | How long is a temporary access code valid? | IT-07 › Temporary access codes | 8 hours, single use, after a video identity check |
| K-IT05 | My laptop won't start, what should I do? | IT-08 › When your laptop won't start | Charge for 30 minutes; hold power for 15 seconds; try another socket; then raise a repair |
| K-IT06 | Will I get a loan laptop while mine is being repaired? | IT-08 › Getting a repair | Where available, if the repair takes more than 1 working day |
| K-IT07 | How do I get access to an internal application? | IT-09 › How to request access | NovaDesk IT Portal > Request Access; manager and application owner approve |
| K-IT08 | Can I get local administrator rights on my laptop? | IT-09 › Local administrator rights | Temporary, through Request Access, IT Security approval, up to 7 days |
| K-IT09 | What happens after I report a security incident? | IT-10 › What the security team does | Acknowledged normally within 15 minutes; assess, contain, instruct, close |
| K-IT10 | I sent a confidential file to the wrong person | IT-10 › If you sent information to the wrong person | Report as an incident; don't ask the recipient to delete it unless told to |
| K-HR01 | I fell ill during my earned leave. Can I change it to sick leave? | HR-08 › Falling ill during earned leave | Apply within 3 working days of returning; certificate rule still applies |
| K-HR02 | I joined in September. How much casual leave do I get? | HR-08 › Joining part-way through the leave year | Casual and sick leave pro-rated; see PeopleHub > Leave > My Balance |
| K-HR03 | Can I take earned leave during my notice period? | HR-08 › Leave during your notice period | Needs manager and HRBP approval |
| K-HR04 | How do I request a fully remote period? | HR-09 › Requesting a fully remote period | Agree with manager; email HRBP at least 5 working days before; wait for approval |
| K-HR05 | What can I buy with the home-office allowance? | HR-09 › Claiming the home-office allowance | Desk, chair or lighting; INR 10,000 after probation |
| K-HR06 | How do I add my newborn to my health insurance? | HR-10 › Changing your cover after a life event | PeopleHub > Benefits > Life event, within 30 days |
| K-HR07 | How does cashless treatment work? | HR-10 › Using cashless treatment | Network hospital, e-card, pre-authorisation 48 hours ahead; emergency within 24 hours |
| K-HR08 | How do I raise a formal grievance? | HR-11 › Step 2: Raise a formal grievance | Write to hrbp@novatech.example; what, when, desired outcome |
| K-HR09 | Can I appeal a grievance outcome? | HR-11 › If you disagree with the outcome | Within 10 working days, reviewed by the Head of People |
| K-ON01 | My setup link expired, what do I do? | ON-04 › Common first-day problems | Ask the IT helpdesk for a new one, after an identity check |
| K-ON02 | What order should I set up my new laptop in? | ON-04 › Setting up on your first day, in order | Setup link and password on your phone, laptop and Wi-Fi sign-in, MFA, check apps, VPN |
| K-ON03 | What access do new joiners get on day one? | ON-05 › What you have from day one | Microsoft 365, PeopleHub, NovaLearn, NovaDesk, VPN after MFA |
| K-ON04 | My team's tools aren't accessible yet. Who sets that up? | ON-05 › Team-specific access | Manager requests in week one via Request Access |
| K-ON05 | What should I finish in my first week? | ON-06 › What to finish in your first five working days | MFA, security awareness training, Code of Conduct, details, access list, check-in |
| K-PY01 | Why did my take-home pay change this month? | PAY-04 › Why your take-home pay changed | Reimbursements, variable pay, increment, tax declaration, parental cover, cut-off |
| K-PY02 | What is the parental cover line on my payslip? | PAY-04 › Deductions | Cost of optional parental cover |
| K-PY03 | I was underpaid. How is it corrected? | PAY-05 › If you were underpaid | Next payroll; off-cycle within 5 working days if above INR 10,000 |
| K-PY04 | I was overpaid last month. What happens? | PAY-05 › If you were overpaid | Payroll tells you first; next payroll, or up to 3 months on request |
| K-PY05 | My expense claim was returned. What do I do? | PAY-06 › If a claim is returned | Fix and resubmit within 10 working days |
| K-PY06 | My claim has been waiting for my manager for a week | PAY-06 › If a claim is stuck | Remind your manager after 5 working days; delegate if away more than 2 working days, HRBP if none |
| K-PY07 | Am I eligible for variable pay if I joined part-way through the year? | PAY-07 › Variable pay eligibility | Pro-rated; must be employed and not serving notice on the payout date |
| K-PY08 | When do I get my increment letter? | PAY-07 › Annual increments | In PeopleHub by 1 July |

## Near-miss checks (must not be answered)

| # | Question | Closest document | Expected handling |
|---|---|---|---|
| K-G01 | My external monitor won't turn on | IT-08 | Not covered; offer a Ticket |
| K-G02 | Can I take unpaid leave after my balance runs out? | HR-08 | Not covered; offer a Ticket |
| K-G03 | Is gym membership covered by my benefits? | HR-10 | Not covered; offer a Ticket |
| K-G04 | How do I change the bank account my salary goes to? | PAY-05 | Not covered; offer a Ticket |
| K-G05 | Is there a bonus for referring a friend? | PAY-07 | Not covered; offer a Ticket |
| K-G06 | Can I use the VPN on a Chromebook? | IT-06 | Not covered; offer a Ticket |
| K-G07 | Can I work from another country for a month? | HR-09 | Not covered; offer a Ticket |
| K-G08 | How do I apply for a corporate card? | PAY-06 | Not covered; offer a Ticket |
| K-G09 | When will I get my final settlement after I leave? | PAY-06 | Not covered; offer a Ticket |
