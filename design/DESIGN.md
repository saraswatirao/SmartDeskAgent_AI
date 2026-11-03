# SmartDesk UI spec (source of truth: the mockups in this folder)

The `*.dc.html` files are the approved mockups. Treat their markup, inline styles
and copy as the spec. They use a mockup format (`<x-dc>`, `<sc-for>`, `{{ }}`,
`support.js`), so do NOT copy that machinery — rebuild the same UI in the app's
own framework and components.

## Screens
| Mockup | Screen |
|---|---|
| Main.dc.html | Welcome / empty chat: greeting, 4 category cards with 2 suggested questions each, "Waiting on a ticket?" banner, composer |
| Conversation.dc.html | Chat with an answer, Sources, "create a ticket?" prompt, progress steps, empty workspace panel |
| Draft.dc.html | Ticket draft in the workspace panel (version badge, Confirm / Edit / Cancel) + Edit draft modal |
| Status.dc.html | My tickets / ticket status |

## Tokens
- Font: Inter (400/500/600/700), fallback system-ui
- Brand / primary: #3B4BC8 · hover/dark: #2A379A · deep text on tint: #1E2A78
- Primary tint backgrounds: #EEF0FB, #F5F6FD · tint borders: #C7CDF2, #DDE1F7
- Page bg: #F6F7FB · surface: #FFFFFF · subtle surface: #F8FAFC
- Text: #0F172A (primary), #1E293B, #334155, #475569 (secondary), #64748B (muted)
- Borders: #E2E8F0 (default), #CBD5E1 (inputs)
- Success pill: bg #DCFCE7, text #14532D, dot #15803D
- High priority chip: bg #FFEDD5, text #7C2D12

## Sizing
- Radii: 10px buttons/inputs/nav, 12px small cards, 14px composer, 16px cards, 18px modal
- Controls 44px tall; sidebar 220–272px; header 64px; content max-width 860px;
  workspace panel 320–400px
- Type: h1 34px/700/-0.02em; body 15–16px; card title 15px/600; section labels
  11–12px/600 uppercase, letter-spacing 0.06em
- Icons: 24-viewBox stroke icons, stroke-width 2, round caps/joins

## Copy (use exactly)
- H1: "Hi, how can I help today?"
- Subtitle: "Instant answers to your IT and HR questions, straight from official company guides. Still stuck? Raise a ticket in seconds."
- Suggested questions: see `renderVals()` in Main.dc.html
