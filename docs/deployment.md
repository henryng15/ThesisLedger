# Running ThesisLedger

Everything runs on one machine except the model. Ollama lives on a small cloud
VM because it wants a few GB of RAM to itself; the API, worker, Postgres, Redis
and frontend all come up with a single `docker compose up`.

```
        your machine                          Oracle VM
┌────────────────────────────────┐         ┌──────────────┐
│ frontend :3000                 │         │              │
│ api :8000 ── redis ── worker ──┼── SSH ──┤ ollama :11434│
│              postgres+pgvector │  tunnel │  (loopback)  │
└────────────────────────────────┘         └──────────────┘
```

The tunnel is the whole networking story: Ollama binds to loopback on the VM and
is never exposed. No TLS, no token, no inbound ports beyond SSH, nothing to
change in the Oracle Security List.

---

## 1. Oracle VM — the model

Any small Linux VM works. Oracle's Always Free tier is the cheapest option; the
Ampere A1 shape (4 cores / 24 GB) is much faster at CPU inference than the x86
micro shapes, so take it if your region has capacity.

Install Docker, then:

```bash
git clone https://github.com/henryng15/thesisledger.git
cd thesisledger/deploy/oracle
docker compose up -d
docker compose exec ollama ollama pull llama3.2:3b
docker compose exec ollama ollama pull nomic-embed-text
docker compose exec ollama ollama list      # both models should appear
```

The models are ~2.3 GB together and the pull is slow on a small box. Nothing
else needs configuring — no ports to open, no firewall edits.

---

## 2. The tunnel

On your machine, in its own terminal:

```bash
ssh -N -L 11434:localhost:11434 ubuntu@<VM_IP> -i ~/.ssh/your-key.key
```

`-N` means "no shell, just forward". Leave it running. Now `localhost:11434` on
your machine is Ollama on the VM.

Check it:

```bash
curl -s http://localhost:11434/api/tags | head -c 200
```

You should see both model names. If the tunnel drops, restart it — or use
`autossh` if you want it to reconnect on its own.

> Running Ollama locally instead? Skip this section. `OLLAMA_URL` already
> defaults to `http://localhost:11434`, so everything else works unchanged.

---

## 3. The stack

```bash
cp .env.example .env    # defaults already point at the local services
docker compose up -d
```

That brings up Postgres with pgvector, Redis, the Django API, a Celery worker
and the Next.js frontend.

Then load the schema:

```bash
cd backend
python manage.py migrate
```

### Corpus

The filings are already downloaded, chunked and embedded in the development
database, and embedding is the slow part. If you have a dump, load it rather
than rebuilding:

```bash
psql "postgresql://thesisledger:thesisledger@localhost:5434/thesisledger" \
  -v ON_ERROR_STOP=1 -f corpus.sql
```

Building it from scratch — only needed when the corpus or the embedding model
changes:

```bash
python manage.py seed_companies
SEC_USER_AGENT="ThesisLedger/0.1 (you@example.com)" python ../scripts/download_filings.py
python manage.py ingest_filings --data-dir ../data/raw
python -c "import django; django.setup(); from apps.ingestion.embeddings import embed_all_chunks; embed_all_chunks()"
```

Measured at ~26 chunks/min. The 5-company corpus is 1330 chunks, so roughly 50
minutes locally and longer over the tunnel. Run it under `tmux` and walk away.

To hand the result to someone else:

```bash
./scripts/export_corpus.sh corpus.sql     # 15 MB, loads in seconds
```

---

## 4. Check it works

```bash
curl -s http://localhost:8000/api/health/
curl -s http://localhost:8000/api/companies/
```

Health should report `"ok": true` and a pgvector version; companies should list
five tickers with one filing each.

Then open `http://localhost:3000` and run the flow: pick a company, write a
thesis, wait for claims, approve them, run the analysis.

**Both LLM steps are slow.** Claim extraction and each claim's classification
are separate model calls — measured at 100–450 seconds each on CPU. Both run in
the worker and the UI polls, so nothing times out, but a cold analysis of five
claims takes 10–20 minutes.

For a live demo, run your demo thesis once beforehand. The job cache keys on
thesis text plus company, so the second run returns instantly.

---

## Configuration

Defaults in `.env.example` are correct for the local stack. You only need to
touch these:

| Variable | When |
|---|---|
| `OLLAMA_URL` | Only if Ollama is not on `localhost:11434` |
| `USE_REAL_ANALYSIS` | `false` writes mock evidence — useful for frontend work without waiting on the model |
| `SEC_USER_AGENT` | Required to download filings; SEC rejects requests with no contact email |

---

## Troubleshooting

| Symptom | Cause |
|---|---|
| `connection refused` on 11434 | Tunnel dropped — restart the `ssh -N -L` command |
| Analysis stuck on `pending` | Worker not running: `docker compose logs worker` |
| Every verdict is `insufficient_evidence` | Expected with `llama3.2:3b` — see `docs-local/METRICS.md` |
| `.env` edits have no effect | A stale exported variable; settings load `.env` with `override=True`, but check `env \| grep POSTGRES` anyway |
| Tests reaching a remote database | They should not — the suite pins itself to local via `config/settings_test.py` |
