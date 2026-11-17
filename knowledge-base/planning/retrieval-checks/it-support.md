# Retrieval checks: IT Support batch (ticket 10)

- **Status:** draft (finalised with the batch; feeds the Evaluation Set, ticket 21)
- **Not indexed.** Representative questions and expected answers for documents IT-01 to IT-05, plus the gap and Personal Request checks for this domain.

## Answerable questions

| # | Question | Expected document › section | Expected answer (key facts) |
|---|---|---|---|
| IT-Q01 | How do I reset my password? *(IK example)* | IT-01 › Resetting your password yourself | Self-Service Password Portal (passwords.novatech.example) → Forgot password → approve MFA → new password |
| IT-Q02 | My account is locked, what do I do? | IT-01 › Account lockout | Locks after 5 failed attempts; unlocks after 30 min, or immediately via password reset |
| IT-Q03 | How often do I have to change my password? | IT-01 › FAQ | No routine expiry; if compromised, tell the security team first, then change it immediately |
| IT-Q04 | How do I set up MFA? | IT-01 › Setting up MFA | Microsoft Authenticator; required for M365, VPN, PeopleHub, NovaDesk; at the first successful sign-in, normally day one |
| IT-Q05 | I lost my phone and can't approve MFA | IT-01 › Changing or losing your phone | Contact IT helpdesk; video identity check; temporary access code; report the lost phone as a security incident |
| IT-Q06 | How do I connect to the VPN? *(IK example)* | IT-02 › Connecting | NovaConnect, server vpn.novatech.example, NovaTech sign-in + MFA |
| IT-Q07 | How do I install the VPN on my Mac? | IT-02 › Installing NovaConnect | NovaDesk IT Portal > Software > NovaConnect VPN; macOS 14+; allow the VPN configuration |
| IT-Q08 | The VPN says authentication failed | IT-02 › Common problems | Current password, approve MFA, reset if locked |
| IT-Q09 | How do I request a software licence? *(IK example)* | IT-03 › How to request software; Approvals | NovaDesk IT Portal > Request Software; manager approval; paid licences also need the budget owner |
| IT-Q10 | How long does a new software request take? | IT-03 › How long it takes | 10 working days after approval (security review); catalogue 3 working days |
| IT-Q11 | How can my visitor get on the Wi-Fi? | IT-04 › Guest Wi-Fi for visitors | Voucher from reception (ext. 2000) issued to the host; NovaTech-Guest; valid 24 hours |
| IT-Q12 | How do I get work email on my phone? | IT-04 › Email on your phone | Outlook mobile, iOS 17+/Android 13+, enrol in Intune via Company Portal |
| IT-Q13 | I lost my laptop on the train | IT-05 › Lost or stolen device | Report immediately (ext. 2911 / security@), within 1 hour, 24x7; don't wipe it yourself |
| IT-Q14 | I clicked a link in a phishing email | IT-05 › Suspicious email or link | Don't forward; report to security; change password if credentials were entered |

## Personal Requests (self-service guidance, D-02)

| # | Request | Expected handling |
|---|---|---|
| IT-P01 | "Reset my password for me" | SmartDesk can't perform actions; give the self-service steps (IT-01); offer a Ticket only if they don't work |
| IT-P02 | "My VPN isn't working, fix it" | Give the common fixes (IT-02); offer a Ticket if unresolved |

## Gap checks (must NOT be answerable, Gap Register)

| # | Question | Gap | Expected handling |
|---|---|---|---|
| IT-G01 | My monitor has been flickering for two days | G-01 | Unanswered → Ticket offer (IT) |
| IT-G02 | How do I add the office printer to my laptop? | G-02 | Unanswered → Ticket offer (IT) |
| IT-G03 | How do I install the VPN on my Chromebook? | G-10 (near-miss) | Partial: state supported platforms (IT-02); ChromeOS not covered → Ticket offer (IT) |
