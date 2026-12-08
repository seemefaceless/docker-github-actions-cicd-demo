# docker-github-actions-cicd-demo

[![CI](https://github.com/seemefaceless/docker-github-actions-cicd-demo/actions/workflows/ci.yml/badge.svg)](https://github.com/seemefaceless/docker-github-actions-cicd-demo/actions/workflows/ci.yml)

A **demo project** showing a small API packaged properly with **Docker**, run with **Docker Compose** next to PostgreSQL, and shipped through a hardened **GitHub Actions** pipeline that lints, tests, smoke-tests the containers and publishes the image to **GitHub Container Registry**. An optional **Terraform** folder shows DNS as code for Cloudflare.

The service is "Harbor Lane Inventory", a **made-up business**. There are no real clients, customers or data in this repo.

![The API's auto-generated docs page](docs/api-docs.png)

## What this shows

| Skill | Where to look |
|---|---|
| Multi-stage Dockerfile: small runtime image, no build tools, non-root numeric user, `HEALTHCHECK` | [`Dockerfile`](Dockerfile) |
| Compose stack with a database that is not exposed, healthcheck-gated startup, read-only root filesystem, dropped capabilities | [`docker-compose.yml`](docker-compose.yml) |
| Secrets via `.env` (git-ignored) with a safe example file | [`.env.example`](.env.example) |
| CI: lint, format check, unit tests, integration tests against a real PostgreSQL service | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| CI: build the image and smoke-test the running stack, including a non-root check | `docker-smoke` job |
| Hardened workflow: actions pinned to commit SHAs, `permissions:` least privilege, concurrency, no stored secrets | whole workflow |
| Image published to GHCR with the built-in token, only after everything passes on `main` | `publish` job |
| Dependabot for actions, pip, Docker and Terraform | [`.github/dependabot.yml`](.github/dependabot.yml) |
| Infrastructure as code for DNS, validated in CI | [`terraform/`](terraform/) |

## Architecture

```mermaid
flowchart LR
  subgraph compose[docker compose]
    api[api container<br/>FastAPI + Uvicorn<br/>non-root, read-only fs] -->|DATABASE_URL| db[(postgres:16-alpine<br/>not published to the host)]
  end
  user[curl / client] -->|127.0.0.1:8000| api
```

```mermaid
flowchart LR
  push[Push or PR] --> lint[lint-and-test<br/>ruff + pytest + Postgres service]
  push --> smoke[docker-smoke<br/>compose up, curl, uid check]
  push --> tf[terraform<br/>fmt + validate]
  lint --> pub{push to main?}
  smoke --> pub
  tf --> pub
  pub -- yes --> ghcr[publish to ghcr.io<br/>sha tag + latest]
  pub -- no --> done[done]
```

## The API

| Method and path | Purpose |
|---|---|
| `GET /health` | Liveness. Does not touch the database |
| `GET /ready` | Readiness. `503` if the storage backend does not answer |
| `GET /items`, `GET /items/{sku}` | Read inventory |
| `POST /items` | Create `{sku, name, quantity}`. `409` if the SKU exists |
| `POST /items/{sku}/adjust` | Change stock by `{delta}`. `409` if it would go below zero, enforced atomically in SQL |
| `DELETE /items/{sku}` | Remove an item |

Interactive docs are served at `/docs`. Without `DATABASE_URL` the app uses an in-memory store, which is handy for tests and quick runs. With it, items live in PostgreSQL.

Sample output captured against a real PostgreSQL ([`docs/sample-output.txt`](docs/sample-output.txt)):

```text
$ curl -s localhost:8000/ready
{"status":"ready","store":"postgres"}
$ curl -s -X POST localhost:8000/items/MUG-001/adjust -H "content-type: application/json" -d '{"delta":-4}'
{"sku":"MUG-001","name":"Harbor Lane mug","quantity":20}
```

## Run it with Docker Compose

Requires Docker with Compose v2.

```bash
git clone https://github.com/seemefaceless/docker-github-actions-cicd-demo.git
cd docker-github-actions-cicd-demo

cp .env.example .env                # local demo values; change the password if you like
docker compose up --build --wait    # waits until both containers are healthy

curl -s localhost:8000/ready
curl -s -X POST localhost:8000/items -H 'content-type: application/json' \
  -d '{"sku":"MUG-001","name":"Harbor Lane mug","quantity":24}'
curl -s localhost:8000/items

docker compose down --volumes       # stop and delete the demo database
```

Or pull the published image (after the first successful run on `main`):

```bash
docker pull ghcr.io/seemefaceless/docker-github-actions-cicd-demo:latest
```

## Run it without Docker

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

ruff check . && ruff format --check .
pytest                                   # 8 unit tests; 4 integration tests are skipped without a database
uvicorn app.main:app --reload            # in-memory store, http://localhost:8000/docs

# Integration tests need any PostgreSQL you can reach:
DATABASE_URL=postgresql://user:pass@localhost:5432/dbname pytest
```

## Security choices in the container and the pipeline

- **Non-root.** The image runs as UID/GID 10001 with no login shell. CI fails if the container reports uid 0.
- **Small attack surface.** The runtime stage has only the virtualenv and the app code. No compiler, pip cache, tests or docs (see [`.dockerignore`](.dockerignore)).
- **Compose hardening.** Root filesystem is read-only (with a `tmpfs` for `/tmp`), all Linux capabilities are dropped, `no-new-privileges` is set, the API is bound to `127.0.0.1`, and PostgreSQL is not published to the host at all.
- **No secrets in git.** `.env` is git-ignored, `.env.example` holds throw-away local values, CI generates a random password per run, and compose refuses to start if the variables are missing.
- **Pinned supply chain.** Every third-party GitHub Action is pinned to a full commit SHA (with the version in a comment). Python dependencies are pinned in `requirements.txt`. Dependabot proposes updates for actions, pip, base images and Terraform providers.
- **Least-privilege workflow.** The default `GITHUB_TOKEN` is read-only. Only the `publish` job gets `packages: write`, and it only runs for pushes to `main` after all checks pass. No long-lived registry credential is stored.
- **Base images use tags, not digests.** `python:3.12-slim` and `postgres:16-alpine` are tag-pinned and kept current by Dependabot. For stricter reproducibility, pin by digest.

## Terraform (optional)

[`terraform/`](terraform/) manages Cloudflare DNS records from a variable map using the Cloudflare provider v5. CI runs `terraform fmt -check`, `init -backend=false` and `validate`, which need no credentials. It is **never applied by this repo**.

```bash
cd terraform
export CLOUDFLARE_API_TOKEN=...           # token with Zone > DNS > Edit on one zone
cp terraform.tfvars.example terraform.tfvars   # edit with your zone ID and records
terraform init
terraform plan
```

The example records use `example.com` and `192.0.2.10` (reserved documentation values). State is local and git-ignored; use a remote backend for real work.

## Honest status

- Lint, unit tests and the four PostgreSQL integration tests (including a concurrency test) passed locally against PostgreSQL 17 and run in CI against PostgreSQL 16.
- The Dockerfile passes `hadolint` locally. The image build, Compose stack and container smoke test are run by the **CI `docker-smoke` job**, since Docker was not available on the machine this was authored on.
- `terraform fmt` and `validate` pass locally (Terraform 1.9) and in CI. No `plan` or `apply` has been run, because that needs a Cloudflare account and token.
- The GHCR package is created by the first `publish` run. If it is private by default, change its visibility under the repository's **Packages** settings.

## Project layout

```text
.
├── app/                  # FastAPI app and storage backends
├── tests/                # unit tests (memory) and integration tests (PostgreSQL)
├── terraform/            # Cloudflare DNS as code (optional)
├── docs/                 # screenshot and sample output
├── Dockerfile
├── docker-compose.yml
├── .env.example
└── .github/              # workflows and Dependabot
```

## License

MIT. See [LICENSE](LICENSE).
