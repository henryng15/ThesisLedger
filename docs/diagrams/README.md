# Architecture diagrams

These diagrams describe the implemented default configuration, not a proposed
Claude-based RAG explanation. The diagrams are inspired by the source-and-SVG
workflow in [EpochFlow](https://github.com/henryng15/EpochFlow/tree/main/docs/diagrams).

- `system.d2` / `system.svg`: a high-level overview of the user, app, data,
  AI and SEC sources.
- `verification.d2` / `verification.svg`: the backend's API, queue, worker,
  claim extraction and verification paths.

Edit the D2 source and re-render both SVGs with D2 v0.9 or newer:

```sh
d2 --sketch --layout elk docs/diagrams/system.d2 docs/diagrams/system.svg
d2 --sketch --layout elk docs/diagrams/verification.d2 docs/diagrams/verification.svg
```

Rendering fetches the Simple Icons SVGs at the URLs in the source and embeds
them in the exported SVG. Logos identify technologies, not endorsements.
DeBERTa runs locally in the worker; Claude is used for claim extraction, not
for the final verdict. Confidence is not proof of evidentiary support.

Implementation details and limitations: `backend/apps/ledger/views.py`,
`backend/apps/ingestion/search.py`, `backend/apps/rag/verifier.py`, and
`docs/phase3-follow-up.md`. In particular, when analysis enqueue fails, the
current API falls back to mock analysis; this exceptional path is not shown in
the main flow and must not be mistaken for a real verification.
