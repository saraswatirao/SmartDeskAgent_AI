<p align="center">
  <a href="../README.md">Overview</a> &nbsp; | &nbsp;
  <a href="architecture-and-configuration.md">Architecture &amp; Configuration</a> &nbsp; | &nbsp;
  <strong>Setup &amp; Deployment</strong> &nbsp; | &nbsp;
  <a href="evaluation.md">Evaluation</a>
</p>

---

<a id="setup-and-deployment"></a>

<p><strong>Setup &amp; Deployment</strong></p>

<a id="run-locally"></a>

<details>
<summary><strong>Run Locally</strong></summary>

Run SmartDesk directly on your computer using Python and uv.

### Prerequisites

- **Git**
- **Python 3.12** and **uv**
- An **OpenAI API key**
- **Jira Cloud credentials** for live ticketing

### 1. Clone and install

```bash
git clone https://github.com/saraswatirao/SmartDeskAgent_AI.git
cd SmartDeskAgent_AI
uv sync --locked
```

### 2. Configure the environment

Copy the configuration template:

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
```

**macOS/Linux:**

```bash
cp .env.example .env
```

Edit `.env` and set:

```dotenv
SMARTDESK_LLM_PROVIDER=openai
OPENAI_API_KEY=<your-openai-api-key>
SMARTDESK_CHAT_MODEL=gpt-4o-mini
SMARTDESK_EMBEDDING_MODEL=text-embedding-3-small
```

The copied template already selects the hybrid/BGE retrieval profile used by the deployment. Keep these values in `.env`:

```dotenv
SMARTDESK_RETRIEVAL_MODE=hybrid
SMARTDESK_SPARSE_BACKEND=qdrant
SMARTDESK_RERANK=true
SMARTDESK_RERANK_PROVIDER=bge
SMARTDESK_RETRIEVAL_PASSAGE_ORDER=rank
SMARTDESK_MODEL_CACHE_DIR=var/models
```

On first use, BM25 and BGE model files download and are cached in `var/models`. BGE reranking runs locally on CPU; query embeddings and answer generation use OpenAI. See [Hybrid Retrieval](architecture-and-configuration.md#hybrid-retrieval) for configuration details.

Choose one ticketing mode:

**Live Jira - creates and retrieves real tickets:**

```dotenv
SMARTDESK_TICKETING_PROVIDER=jira
SMARTDESK_JIRA_BASE_URL=https://your-site.atlassian.net
SMARTDESK_JIRA_EMAIL=<jira-service-account-email>
SMARTDESK_JIRA_API_TOKEN=<jira-api-token>
SMARTDESK_JIRA_PROJECT_KEY=<project-key>
```

Before starting in Jira mode, follow [Jira Setup for Local Evaluation](jira-setup.md) to configure the Task work type, required custom fields, priority names, account permissions, and support-update comments. Then inspect the connection:

```bash
uv run python -m smartdesk.tools.check_jira
```

This is a read-only check; review the listed Task fields as described in the guide. It does not create a ticket.

**Mock - try ticket workflows without Jira credentials:**

```dotenv
SMARTDESK_TICKETING_PROVIDER=mock
```

Mock tickets remain in memory and are cleared when the application restarts.

### 3. Build the knowledge-base index

```bash
uv run python -m smartdesk.tools.ingest
```

This processes the included documents, generates embeddings, and builds the local Qdrant index. Embedding calls incur OpenAI charges. Rebuild the index after changing documents, the embedding model, or chunking settings.

### 4. Create an employee account

```bash
uv run python -m smartdesk.tools.create_user --email demo@novatech.example
```

Enter a **10-16-character password** when prompted. This employee account is separate from the Jira service account.

### 5. Start SmartDesk

```bash
uv run streamlit run src/smartdesk/ui/streamlit_app.py --server.address localhost
```

Open **http://localhost:8501** and sign in with the employee account you created. Knowledge-base answers use your OpenAI account; confirmed ticket creation uses the ticketing mode selected above.

</details>

<a id="run-with-docker-compose"></a>

<details>
<summary><strong>Run with Docker Compose</strong></summary>

Run SmartDesk in a container without installing Python or uv on your computer.

### Prerequisites

- **Git**
- **Docker Desktop**, or Docker Engine with the Compose plugin
- An `.env` file configured with your own credentials, as described in [Run Locally](#2-configure-the-environment)

Use the same hybrid/BGE values shown above. Docker reads the same `.env` template and preserves downloaded models in the mounted `var/models` directory.

### 1. Clone the repository

Skip this step if you already cloned it.

```bash
git clone https://github.com/saraswatirao/SmartDeskAgent_AI.git
cd SmartDeskAgent_AI
```

### 2. Prepare persistent folders

**Windows PowerShell:**

```powershell
New-Item -ItemType Directory -Force var, eval-runs
```

**macOS/Linux:**

```bash
mkdir -p var eval-runs
```

These folders preserve application data and evaluation reports when the container is replaced. On Linux, ensure they are writable by the container user; see the [deployment guide](docker-deployment.md) for permissions.

### 3. Build the image

```bash
docker compose build smartdesk
```

### 4. Build the knowledge-base index

```bash
docker compose run --rm smartdesk python -m smartdesk.tools.ingest
```

This makes paid OpenAI embedding calls. Skip ingestion if you already have a compatible index in `var/index`.

Stop any locally running SmartDesk instance before using the same index through Docker.

### 5. Create an employee account

```bash
docker compose run --rm smartdesk python -m smartdesk.tools.create_user --email demo@novatech.example
```

Enter a **10-16-character password** when prompted. Skip this step if the account already exists in the mounted database.

### 6. Start SmartDesk

```bash
docker compose up -d smartdesk
docker compose ps
```

Open **http://localhost:8501** and sign in.

To view logs:

```bash
docker compose logs --tail=100 smartdesk
```

To stop the application:

```bash
docker compose down
```

Your index, accounts, saved conversations, and other persistent data remain in the mounted folders.

</details>

<a id="deploy-to-aws-ec2"></a>

<details>
<summary><strong>Deploy to AWS EC2</strong></summary>

SmartDesk can be deployed on **AWS EC2 using Docker Compose**, with persistent storage for the knowledge-base index, employee accounts, saved conversations, and application records.

See the [AWS Deployment Guide](docker-deployment.md) for server setup, configuration, building and running the container, SSH access, health checks, updates, and rollback.

The current deployment uses an SSH tunnel for access. A public HTTPS endpoint requires additional configuration.

</details>

<a id="usage"></a>

<details>
<summary><strong>Usage</strong></summary>

- **Ask a question:** enter an IT, HR, onboarding, or payroll question. Open a source to read the supporting company guidance.
- **Request support:** describe the issue, review and edit the ticket draft, then confirm submission. Nothing is sent before confirmation.
- **Track a ticket:** open **My tickets** and select **View** to see its status and support updates.
- **Continue a conversation:** open **Previous conversations** and select **Resume**.
- **Start fresh:** select **New conversation** to begin a separate chat.
- **Give feedback:** rate an answer using the thumbs buttons or select **Leave feedback** to add a comment.
- **Sign out:** end your login session. Saved conversations remain available for your next visit.

</details>

<a id="troubleshooting"></a>

<details>
<summary><strong>Troubleshooting</strong></summary>

| Symptom | Action |
| --- | --- |
| Qdrant storage folder is already accessed | Stop other SmartDesk/ingestion processes using that index. The live Retrieval tab shares the app's open index; a separate CLI evaluator may need exclusive access. |
| Missing, outdated, or incompatible index | Stop the app, rerun ingestion with the intended embedding/chunking settings, then restart. |
| First hybrid/BGE startup is slow | Allow the initial model download and BM25 encoding to complete. Cached model assets are reused on later runs. |
| Cannot sign in | Create an account with `smartdesk.tools.create_user`; check the configured auth database. No default credentials are shipped. |
| Jira startup or lookup fails | Check the base URL, API token, project key, and service-account permissions; run `smartdesk.tools.check_jira`. Jira mode does not fall back to mock. |
| LangSmith experiment link is missing | Configure the key and correct regional endpoint, then use the upload retry if shown. Application tracing and evaluation publishing are separate. |

</details>
