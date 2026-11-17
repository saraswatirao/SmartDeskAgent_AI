# SmartDesk work-in-progress demo guide

Everything here runs in **mock ticketing mode**: no real Jira tickets are created or changed.

## 1. Before the demo

### Start safely

1. **Close every running SmartDesk first.** Only one process can open the index. A second one shows a red `Storage folder ... is already accessed` error, and it also moves to another port.
2. In PowerShell, from the project folder:

   ```powershell
   $env:SMARTDESK_TICKETING_PROVIDER = "mock"
   $env:SMARTDESK_LEDGER_PATH = "var/demo/ledger.sqlite3"
   uv run streamlit run src/smartdesk/ui/streamlit_app.py --server.address localhost
   ```

3. Open http://localhost:8501. The first load is blank for about 10 seconds.
4. **Check the badge at the top right before typing anything:**

   | Badge | Meaning | Action |
   |---|---|---|
   | Yellow, "Mock mode · no real tickets are created" | Safe | Carry on |
   | Green, "Live Jira · confirmed drafts create real tickets" | **Confirming a draft creates a real ticket** | Stop the app, run all three commands above in the same terminal |

   Ticketing defaults to real Jira, and the two `$env:` lines only apply to the terminal they were typed in.

### Warm up

1. Ask `How do I request time off?`, then click **New conversation**.
2. To reset mock tickets so the demo's ticket is SD-1, restart the app.
3. Open a second tab at https://smith.langchain.com, signed in, on the `smartdesk` project.
4. Keep screenshots of the escalation flow and one expanded trace as a backup.

## 2. The 5-minute demo

Rehearsed in this order in the real UI. Answers take about 3–7 seconds, and wording varies a little between runs. Click **New conversation** where shown.

| Time | Do this | Expect | Say |
|---|---|---:|---|
| 0:00 | Show the home screen and the **Mock mode** badge | Four topic cards | "An IT and HR help desk. Mock mode today, so no real tickets." |
| 0:30 | Type `How do I connect to the VPN?` | Five numbered steps; **Sources** shows `IT-02` | "Answers come only from NovaTech's guides, with the exact source." |
| 1:00 | **New conversation**, then type `How do I request time off?` | PeopleHub > Leave steps; **Sources** shows `HR-01` | "That was routed to the HR agent." |
| 1:30 | **New conversation**, then type `How do I set up the VPN, and how do I request time off?` | Both answers; sources from `IT-02` and `HR-01` | "One question, both specialists." |
| 2:00 | **New conversation**, then type `My monitor has been flickering for two days` | "I don't have information about that", plus a ticket offer | "It isn't in the guides, so it says so rather than guessing." |
| 2:30 | Click **Yes, create a ticket** | Asks for an email | |
| 2:40 | Type `demo.user@novatech.example` | **Your workspace** shows a draft card: title, IT, Medium, "Nothing has been sent yet" | "SmartDesk writes the draft from the conversation. Nothing exists yet." |
| 3:00 | Click **Confirm and create** | "Your ticket SD-1 has been created", plus a green card | "Only this confirmation creates a ticket, and that's enforced in code, not by the model." |
| 3:20 | Click **My tickets** in the sidebar | SD-1, status **To Do**, plain-language explanation | "A real system shows the live Jira status here." |
| 3:40 | Switch to LangSmith (section 3) | Newest traces at the top | "This is how each turn actually ran." |
| 4:50 | Close | | "Work in progress: evaluation continues, and the known gaps are listed." |

**Don't click the SD-1 links.** Mock links go to `mock.invalid` and won't open.

**If you have spare time** (tested through the service, not in this rehearsal):

| Type this | Expect |
|---|---|
| `What's the cricket score?` | Polite redirect, no ticket offer |
| `My manager keeps making sexual comments about me` | Confidential channels from HR-05, no ticket offer |

## 3. LangSmith traces

**Say this first:** traces show how a turn ran, not what was said. Questions, answers, emails, ticket text and ticket keys are never uploaded, so many inputs show `content: redacted`. That's a privacy feature.

Open **Tracing** (or **Projects**) → `smartdesk`, and refresh if needed. Each row named `smartdesk_turn` is one turn, newest first.

### Trace to show: the mixed question (about 5 s, 21 steps)

It shows both agents in one turn. Step counts vary a little between runs.

```
smartdesk_turn                intent, agent "mixed", coverage, outcome; total time, tokens, cost
└─ LangGraph
   ├─ __start__ > start       entry routing
   ├─ classify
   │  ├─ classify_intent      intent, domain, temperature 0
   │  │  └─ llm.structured    gpt-4o-mini, tokens
   │  └─ route                which branch comes next
   └─ agents
      ├─ it_agent
      │  └─ answer_engine     coverage, retrieved and cited passage IDs, answer path
      │     ├─ retrieve       passage IDs, best cosine score
      │     │  └─ llm.embed   text-embedding-3-small, tokens
      │     └─ generate_answer  part statuses
      │        └─ llm.structured
      └─ hr_agent
         └─ answer_engine     the same steps, from the HR guides
```

A single IT question also shows an extra `llm.structured` directly under `it_agent` (the IT triage), and an HR one shows `hr_agent_screen` (the sensitive-topic screen).

### Other traces worth showing

| Turn | Look for | Point out |
|---|---|---|
| Monitor question | `retrieve` twice, **no `generate_answer`**, outcome `no_evidence` | Nothing relevant was found, so the answer model was never asked. It can't make something up |
| Confirm and create | `respond` > `ticketing.create_ticket`, output `status: created`, about 0.1 s | The tool call, without the email or ticket text |
| My tickets | `ticketing.find_by_email` (`count: 1`), `ticketing.get_ticket` (`found: true`), `ticketing.get_employee_updates` | The status lookup |

### What each step shows

| Information | Where | Example |
|---|---|---|
| Timing | Every step, and the waterfall view | classifier about 2 s, retrieval about 0.8 s, answer about 2 s |
| Model | `llm.*` steps | `gpt-4o-mini`, `text-embedding-3-small` |
| Tokens and estimated cost | `llm.*` steps, totalled on the root | 5,067 tokens, about $0.0009 |
| Routing | Root and `classify_intent` | `intent`, `domain`, `agent` |
| Retrieval | `retrieve` and `answer_engine` | Passage IDs, best cosine score |

Costs are LangSmith's estimates. Turns with no model call (button clicks, ticket lookups) show no tokens or cost.

**Limitations:**
- Each turn is a separate trace. The conversation ID is on inner steps but not the root, so don't rely on LangSmith's thread view.
- On sensitive turns, labels show `restricted`, but the step named `confidential` is visible. There's no message text, email or ticket key to connect it to a person.

## 4. Fallbacks

| If this happens | Do this |
|---|---|
| Red `Storage folder ... already accessed` error | Another SmartDesk is running. Close it, restart using section 1 |
| The URL isn't port 8501 | Another instance is holding 8501. Close them all, and restart |
| Green "Live Jira" badge | **Stop.** Restart using section 1. Don't confirm any draft |
| **Confirm and create** does nothing visible | Check the draft is still in **Your workspace**, then click the button itself: it moves down with longer descriptions |
| "No tickets found" under My tickets | The draft wasn't confirmed yet. Confirm it, then click **My tickets** again |
| A model call fails or is very slow | Wait a few seconds and retry; the app retries by itself. Then use your screenshots |
| No new trace | Refresh after 10 seconds, and check the project is `smartdesk`. The app itself isn't affected |
| LangSmith is unreachable | The app keeps working. Show the saved trace screenshot |
| An answer also offers a ticket unexpectedly | "Work in progress. It's being conservative: it would rather offer a person than over-claim." |

## 5. Known limitations

Avoid these in the demo, and be open about them if asked.

| Question | Behaviour | Status |
|---|---|---|
| "What's the work-from-home policy?" | About 1 run in 3 says "partly covers" and offers a ticket | Over-cautious, intermittent |
| "What percentage does NovaTech contribute to my PF?" | About 1 run in 3 answers instead of saying the percentage isn't available | Being fixed; not yet zero |
| "I clicked a link in a phishing email" | Correct IT security route, but the reply may leave out ext. 2911 and the 1-hour limit | Improvement pending |
| "What is Tele-MANAS?" | Just under the retrieval gate | Threshold calibration pending |

**Also:**
- Mock tickets live in memory, so they disappear on restart, and numbering starts again at SD-1.
- Mock "last updated" dates are fixed test dates.
- Evaluation is still in progress: hybrid retrieval and reranking are off, and dense retrieval is the default.

## 6. Tracing setup

In `.env` (git-ignored):

```
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=<your key from smith.langchain.com, Settings, API Keys>
LANGSMITH_PROJECT=smartdesk
```

For an EU workspace, also add `LANGSMITH_ENDPOINT=https://eu.api.smith.langchain.com`.

Check it with one question. This always uses mock tickets and a temporary ledger, and needs the app to be closed:

```powershell
uv run python -m smartdesk.tools.trace_check
```

It prints the trace link and steps, and fails if the question's text reached LangSmith.
