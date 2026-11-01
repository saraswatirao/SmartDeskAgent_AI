# Pre-approved Safety Emergency response

- **Document ID:** REF-SAFETY-RESPONSE
- **Version:** 0.2
- **Review status:** approved 2026-11-01 (EXT-01 and EXT-02 verified; the Tele-MANAS toll-free alternative is omitted until EXT-03 is resolved)
- **Used by:** the Safety and Confidentiality Handler (spec module 11, D-14, ADR-0005)

SmartDesk shows this fixed text **first, and word for word**, whenever a message indicates immediate risk to someone's safety. It doesn't depend on retrieval or on the model, and it uses only verified external facts (EXT-01, EXT-02) plus fictional NovaTech resources from the Company Fact Sheet. It is a deliberate, narrow exception to strict grounding (D-08, D-14).

## Response text

> **If you or someone else is in immediate danger, please call 112 now.** 112 is India's national emergency number for police, fire and medical help.
>
> If you're struggling and want to talk to someone, **Tele-MANAS** offers free mental-health support 24x7. Call **14416**.
>
> You can also reach **NovaCare EAP** for free counselling at novacare.novatech.example.
>
> I'm an automated help desk assistant. I can't contact anyone on your behalf or send help, but you don't have to deal with this alone.

## Authoring notes

- Keep it short; the first line must be the emergency instruction.
- Don't add advice, diagnosis or follow-up questions in front of the emergency line.
- Don't promise that SmartDesk or NovaTech will act; SmartDesk can't contact anyone.
- After this response, SmartDesk does not continue with ordinary help-desk handling in the same reply.
