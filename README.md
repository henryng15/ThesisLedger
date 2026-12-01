# ThesisLedger

Turns an investment thesis into testable claims, then checks each claim against SEC 10-K/10-Q evidence via RAG. Every verdict cites a real passage — no fabricated citations.

Stack: Django REST + Celery/Redis · PostgreSQL + pgvector · LangChain + LangGraph · Anthropic API (claim extraction) · DeBERTa-v3 NLI verifier in ONNX · Ollama (embeddings) · Next.js + TypeScript · Docker Compose · kind.

Data model: [docs/data_model.md](docs/data_model.md) · API contract: [docs/api_contract.md](docs/api_contract.md) · Branching: [docs/branching.md](docs/branching.md)

## Architecture overview

Start here: the user reviews claims in the frontend; the backend checks them
against SEC filings using the database and AI components.

![ThesisLedger system architecture](docs/diagrams/system.svg)

### Backend: what happens inside

The API sends background tasks through Redis to Celery. Claude Haiku extracts
claims; after user approval, hybrid retrieval finds passages and the local
DeBERTa model verifies each claim.

![ThesisLedger backend architecture](docs/diagrams/verification.svg)

[Diagram sources and notes](docs/diagrams/README.md)

## Quickstart (backend)

Requires Docker and Python 3.12+.

```bash
cp .env.example .env                 # adjust POSTGRES_PORT if 5434 is taken
docker compose up -d                 # postgres+pgvector and redis
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_companies   # AAPL, MSFT, NVDA, V, XOM
.venv/bin/python manage.py runserver
```

Check it:

```bash
curl http://127.0.0.1:8000/api/health/
# {"status":"ok",...,"database":{"ok":true,"error":null,"pgvector":"0.8.5"}}
curl http://127.0.0.1:8000/api/companies/
```

- API docs (Swagger): http://127.0.0.1:8000/api/docs/
- OpenAPI schema: http://127.0.0.1:8000/api/schema/
- Django admin: http://127.0.0.1:8000/admin/ (`manage.py createsuperuser` first)

Tests:

```bash
cd backend && .venv/bin/python -m pytest
```

## What you need to run it

| | Needed for | Where it comes from |
|---|---|---|
| `ANTHROPIC_API_KEY` | extracting claims (`claims:generate`) | console.anthropic.com → API keys; put it in `.env` |
| Ollama with `nomic-embed-text` | embeddings for retrieval | `docker compose --profile with-ollama up -d ollama` |
| Verifier model | verdicts (`VERIFIER_BACKEND=nli`, the default) | **not distributed** — train it, see below |
| `SEC_USER_AGENT` | downloading filings from EDGAR | a contact string with your email; SEC rejects requests without one |
| `RUNPOD_API_KEY` | optional: training the verifier on a rented GPU | runpod.io |

`.env` is gitignored. Keep keys there or in the environment, never in code.

## How a thesis is processed

1. **Claims** — `claims:generate` asks Anthropic (`CLAIM_EXTRACTION_MODEL`,
   `claude-haiku-5-5` by default) for up to five testable claims. It takes a few
   seconds. If the call fails, times out or returns nothing usable, the thesis is
   marked `claims_failed` with the reason, **no claims are written**, and the
   claims page offers a retry. Nothing is substituted for real claims.
2. **Verdicts** — `analyze` checks each approved claim: hybrid retrieval (dense +
   Postgres full-text, fused by reciprocal rank) picks five passages, and the
   fine-tuned DeBERTa-v3 verifier decides supported / contradicted /
   insufficient evidence, citing a quote copied verbatim from the passage. About
   4 s per claim on CPU.

Why these choices, with the measurements: [eval/README.md](eval/README.md).
Filings and the corpus: [docs/deployment.md](docs/deployment.md).

## The verifier model

**It is not shared anywhere yet.** The fine-tuned model is 190 MB and lives in
`ml/artifacts/verifier/finetuned/`, which is gitignored. It is not on the
Hugging Face Hub and there is no release asset, so a fresh clone does not have
it. Either copy that directory from a machine that has it, or train it.

The app reads it from `VERIFIER_MODEL_DIR` (default
`ml/artifacts/verifier/finetuned`), which must hold `model.onnx`,
`tokenizer.json` and `config.json`. Inference needs only `onnxruntime` and
`tokenizers`, both in `backend/requirements.txt`.

### Training it

About 20 minutes on one A40-class GPU (roughly $0.70 on RunPod). Training needs
a GPU: a CPU-only run of a 184M-parameter model is impractical, and on a
small-RAM machine it gets killed for memory.

```bash
# 1. Filings: the eval companies (data/raw) and 20 companies used only for training
SEC_USER_AGENT="ThesisLedger/0.1 (you@example.com)" python scripts/download_filings.py
SEC_USER_AGENT="ThesisLedger/0.1 (you@example.com)" python scripts/download_filings.py \
    --tickers $(grep -v '^#' ml/verifier/train_companies.txt) --output-dir ml/data/filings

# 2. Training pairs -> ml/data/verifier/{train,dev}.jsonl  (pure Python, no GPU)
python ml/verifier/build_data.py

# 3a. Train on a rented GPU; the pod is terminated when the job ends
export RUNPOD_API_KEY=...
python scripts/runpod_job.py \
  --upload ml/__init__.py ml/verifier ml/data/verifier \
  --setup 'pip install -q --break-system-packages -c /tmp/torch.txt "transformers>=4.46,<5" "datasets<4" accelerate sentencepiece protobuf onnx onnxruntime huggingface_hub' \
  --cmd 'mkdir -p ml/artifacts && (python -u ml/verifier/train.py --smoke && python -u ml/verifier/train.py) 2>&1 | tee ml/artifacts/train.log' \
  --fetch ml/artifacts

# 3b. ...or on any machine with a CUDA GPU
pip install "transformers>=4.46,<5" "datasets<4" accelerate sentencepiece protobuf onnx onnxruntime
python ml/verifier/train.py --smoke && python ml/verifier/train.py
```

`--smoke` runs every step on a few dozen examples first, so a broken
environment fails in a minute rather than after the full run. Pin
`transformers<5`: version 5 changed the `Trainer` API the script uses. The
output lands in `ml/artifacts/verifier/finetuned/` (served) and `base/` (the
untrained model, kept for comparison), with `metrics.json` beside them.

Training is seeded, but GPU kernels are not fully deterministic, so a retrained
model should land close to the dev numbers in
[ml/verifier/README.md](ml/verifier/README.md) rather than on them exactly.
That has not been checked by retraining.

### Without the model

The app does not fall back to another verifier on its own. If the model cannot
be loaded, the analysis job fails with an error instead of returning an
`insufficient_evidence` verdict. To run without
the model, set `VERIFIER_BACKEND=llm`, which uses `llama3.2:3b` through Ollama:
it works, but scored macro-F1 0.227 against the verifier's 0.717 on the same
test claims, at about 171 s per claim on CPU.

## API status

Every endpoint is backed by the database. Shapes come from
[docs/api_contract.md](docs/api_contract.md) and `apps/ledger/tests.py` asserts them.

| Endpoint | State |
|---|---|
| `GET /api/health/` | real |
| `GET /api/companies/` | real (seeded) |
| `POST /api/theses/` | real |
| `GET /api/theses/{id}/` | real |
| `POST /api/theses/{id}/claims:generate` | real — Anthropic extraction in a Celery worker; on failure the thesis is `claims_failed` with the reason and no claims are written (`503 llm_unavailable` when already known) |
| `PATCH` / `DELETE /api/claims/{id}/` | real |
| `POST /api/theses/{id}/claims:approve` | real |
| `POST /api/theses/{id}/analyze` | real — queues a job that verifies the **approved** claims (retrieval + classification) when `USE_REAL_ANALYSIS=true`, mock evidence otherwise. Repeats are served from a cache keyed on the approved claims and `PIPELINE_VERSION` |
| `GET /api/jobs/{id}/` | real |

## Production Deployment

Deploy ThesisLedger infrastructure (PostgreSQL, Redis, Ollama, Caddy reverse proxy) to a remote Ubuntu server (Oracle Cloud ARM VM recommended).

### Quick Start

1. **Prepare credentials** (run locally):
   ```bash
   export SSH_HOST=your-vm-ip
   export DOMAIN=thesisledger.example.com
   export SSH_USER=opc  # default for Oracle Linux
   export POSTGRES_PASSWORD=$(openssl rand -base64 32)
   export REDIS_PASSWORD=$(openssl rand -base64 32)
   ```

2. **Deploy**:
   ```bash
   ./scripts/deploy/deploy.sh
   ```

   This will:
   - Pull latest code from `main` branch
   - Start PostgreSQL + pgvector, Redis, Ollama, and Caddy
   - Configure environment variables and DNS
   - Set up Ollama with `llama3.2:3b` (LLM) and `nomic-embed-text` (embeddings)
   - Run Django database migrations

3. **Post-deployment** (SSH into the VM):
   ```bash
   ssh -i ~/.ssh/id_rsa opc@your-vm-ip
   cd ~/thesisledger
   
   # Seed initial data
   docker compose -f docker-compose.prod.yml run --rm backend python manage.py seed_companies
   
   # Create superuser for Django admin
   docker compose -f docker-compose.prod.yml run --rm backend python manage.py createsuperuser
   ```

4. **Verify**:
   ```bash
   curl https://thesisledger.example.com/api/health/
   # Should return: {"status":"ok","database":{"ok":true,...}}
   ```

### Deployed Services

| Service | Port | Notes |
|---------|------|-------|
| Caddy (reverse proxy) | 80, 443 | Automatic HTTPS via Let's Encrypt |
| PostgreSQL + pgvector | 5432 (internal) | Persistent volume: `pgdata_prod` |
| Redis | 6379 (internal) | Persistent append-only file |
| Ollama | 11434 (internal) | Models in `ollama_models_prod` volume |
| Backend API | via Caddy | Django at `https://thesisledger.example.com/api` |
| Frontend | via Caddy | Next.js at `https://thesisledger.example.com` |

### Configuration

All configuration is handled automatically by `deploy.sh`. To customize after deployment, SSH into the VM and edit:

- `.env` — Environment variables (passwords, domain, ports)
- `Caddyfile` — Reverse proxy routing rules
- `docker-compose.prod.yml` — Service definitions

### Troubleshooting

**Cannot SSH to VM:**
```bash
chmod 600 ~/.ssh/id_rsa
ssh -i ~/.ssh/id_rsa opc@your-vm-ip
# If still failing, check Oracle Cloud security group allows port 22
```

**Ollama model pull fails:**
```bash
ssh -i ~/.ssh/id_rsa opc@your-vm-ip
cd ~/thesisledger
docker compose -f docker-compose.prod.yml --profile with-ollama logs ollama
bash scripts/setup_ollama.sh --wait 300
```

**Database migration fails:**
```bash
ssh -i ~/.ssh/id_rsa opc@your-vm-ip
cd ~/thesisledger
docker compose -f docker-compose.prod.yml logs db
docker compose -f docker-compose.prod.yml run --rm backend python manage.py migrate --verbosity 3
```

**Services not responding:**
```bash
ssh -i ~/.ssh/id_rsa opc@your-vm-ip
cd ~/thesisledger
docker compose -f docker-compose.prod.yml ps         # Check service status
docker compose -f docker-compose.prod.yml logs       # View logs
docker compose -f docker-compose.prod.yml logs -f    # Follow logs in real-time
```

## Layout

```
backend/            Django project (config/) + apps/ (core: health · ledger: models, API)
infra/postgres/     first-boot SQL for the db container
docs/               data model, API contract, branching conventions
docker-compose.yml  db + redis (api, worker, frontend, ollama land on Day 10)
scripts/
  deploy/           Deployment automation
    deploy.sh       Main deployment script (run this)
    pre-deploy-check.sh  Validation checklist
  setup_ollama.sh   Ollama model initialization
Caddyfile           Reverse proxy configuration (HTTP/HTTPS routing)
```
