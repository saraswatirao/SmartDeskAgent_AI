# Docker Compose deployment on EC2

One container runs Streamlit, LangGraph, local Qdrant, SQLite, and CPU BGE inference.
Do not scale this service to multiple workers: the local index requires exclusive ownership.
This is a single-server deployment, not high availability. ECR and Kubernetes are not required.

## Prerequisites

Install Docker Engine and the Compose plugin using the
[official Ubuntu instructions](https://docs.docker.com/engine/install/ubuntu/) for the server's
Ubuntu release. Confirm `docker version` and `docker compose version` work. Commands below
assume your account can access Docker; otherwise use `sudo docker` consistently.

Publish these repository changes to GitHub, then on EC2:

```bash
cd ~/SmartDeskAgent_AI
git pull --ff-only
mkdir -p var eval-runs
chmod 600 .env
id -u
id -g
```

The existing `.env` stays on EC2 and is mounted read-only, never copied into the image.
Default container UID/GID is `1000:1000`, matching the usual Ubuntu account. If the IDs above
differ, export `SMARTDESK_UID` and `SMARTDESK_GID` with those values in the deployment shell.
Confirm the account owns and can write `var/` and `eval-runs/`. Do not use `chmod 777`.
The container must also be able to read the account-owned `.env` with mode 600.

Use the standard project-relative data locations. Compose overrides the app paths to `/app/var`.
If your direct setup uses custom locations, copy their data into the corresponding `var/`
locations while the app is stopped before switching. Do not mount the host `.venv`.

## Preserve the direct deployment

Keep `.venv`, `.env`, the index, databases, and model cache. Do not uninstall the direct setup.
Stop any directly running Streamlit process with Ctrl+C in its terminal, or stop its service
if one was configured. Stop ingestion/evaluation CLI processes using the same index too.

With all writers stopped, make a private backup:

```bash
tar -czf "$HOME/smartdesk-data-before-docker-$(date +%Y%m%d-%H%M%S).tar.gz" var eval-runs
```

Store backups outside Git. They may contain account hashes and private conversations.
The `.env` is separate: retain a secure copy. Never run direct and containerized apps against
the same Qdrant directory simultaneously, even if they use different network ports.

## Build and start

```bash
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps
docker compose logs --tail=100 smartdesk
curl --fail http://127.0.0.1:8501/_stcore/health
```

`config --quiet` validates without printing expanded configuration. The image installs
locked production dependencies on Python 3.12. No API calls, index ingestion, or model
downloads run during the image build. BM25/BGE assets can download on first application use.
The health check confirms the Streamlit server responds; it does not validate Jira, OpenAI,
or grounding. An unhealthy container is not automatically restarted just for being unhealthy;
the restart policy handles process exits and Docker daemon restarts unless manually stopped.

Existing `./var` is bind-mounted at `/app/var`: the ingested index, accounts, conversations,
ledger, feedback, evaluation databases, and model cache survive container replacement.
`./eval-runs` also persists file-based reports. No re-ingestion is needed if model, content,
and chunking settings match. Do not rebuild the index just to migrate to Docker.

## Open it from Windows for verification

By default, the port is bound only to EC2 loopback. In a second **local Windows PowerShell**
terminal, use your current EC2 public DNS and downloaded key:

```powershell
ssh -i "$HOME\Downloads\sara_keypair_smartdesk.pem" -L 18501:127.0.0.1:8501 ubuntu@YOUR-EC2-PUBLIC-DNS
```

Leave that connection open and visit `http://localhost:18501`. The SSH tunnel encrypts
traffic; no inbound 8501 rule is required. Local port 18501 avoids an existing local app's 8501.
For a shared deployment, add an HTTPS reverse proxy/load balancer with WebSocket support.
Keep Streamlit's XSRF/CORS protections enabled. If using a separate proxy container, configure
its network connection to the app; the loopback binding here is for a host proxy or SSH tunnel.

## Verify the migration

1. Sign in using an existing AWS account. If none exists, create one before starting:
   `docker compose run --rm smartdesk python -m smartdesk.tools.create_user --email YOUR-EMAIL`.
2. Ask a KB question and open its source. Confirm the hybrid/BGE settings load successfully.
3. Using the approved demo Jira project, review a draft and explicitly confirm creation;
   check the returned ticket ID in Jira.
4. Fetch its status, select among multiple tickets, and check an account with no tickets.
5. Confirm saved conversations and prior evaluation runs are still visible.
6. Run `docker compose down`, then `docker compose up -d`. Verify sign-in and saved history
   still work. This removes the container but retains the host data directories.

Only one-off tools that do not access the index (such as account creation and Jira checks)
should run beside the app. Stop the service before an ingestion CLI rebuild.
For ingestion: `docker compose stop smartdesk`, then
`docker compose run --rm smartdesk python -m smartdesk.tools.ingest`, then
`docker compose up -d`. Ingestion makes paid embedding calls.

## Updates and rollback

Before an update, stop writers and back up data. Tag the current image if it exists:

```bash
docker image tag smartdesk:local smartdesk:previous
docker compose stop smartdesk
git pull --ff-only
docker compose build
docker compose up -d
```

To roll back the image, stop the container, retag `smartdesk:previous` as `smartdesk:local`,
then run `docker compose up -d --no-build`. Database/index format changes can require a
matching backup; an image rollback alone cannot undo data migrations.

To return to direct execution, run `docker compose down`, then launch the original
`uv run streamlit run ...` command. Existing data is preserved; do not delete `var/`.
Back up persistent data separately: a container is not a backup and cannot survive an IK
lab reset that deletes the EC2 disk. No AWS resources are created by these files.
