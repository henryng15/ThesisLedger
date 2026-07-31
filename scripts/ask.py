"""Run one thesis end to end and print what happened, for live demos.

    python scripts/ask.py NVDA "NVIDIA data center revenue is growing rapidly."

Prints each stage with timing, so a cache hit (instant, no LLM) and a cold run
(claim extraction + per-claim classification) are visibly different.
"""

import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "http://localhost:8000/api"
# Asking the same question twice should not re-extract the same claims. The
# API has no "find thesis by text" endpoint, so the runner remembers what it
# already created — same effect as a user revisiting the page.
SEEN = Path(__file__).resolve().parent.parent / ".demo-theses.json"


def call(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        f"{API}{path}", data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=900) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()[:400]
        sys.exit(f"HTTP {exc.code} on {method} {path}\n{body}")


def stage(label):
    print(f"\n\033[1m{label}\033[0m")
    return time.time()


def done(start):
    print(f"  ({time.time() - start:.2f}s)")


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    ticker, text = sys.argv[1].upper(), sys.argv[2]

    companies = call("GET", "/companies/")["results"]
    company = next((c for c in companies if c["ticker"] == ticker), None)
    if company is None:
        sys.exit(f"No company {ticker}. Have: {[c['ticker'] for c in companies]}")

    print(f"\n\033[1mTHESIS\033[0m  {ticker} — {text}")

    t = stage("1. Create thesis")
    thesis = reuse_thesis(ticker, text)
    if thesis:
        print(f"  reusing {thesis['id']} — asked before")
    else:
        thesis = call("POST", "/theses/", {"company_id": company["id"], "text": text})
        remember(ticker, text, thesis["id"])
        print(f"  id {thesis['id']}")
    done(t)

    t = stage("2. Extract claims (LLM)")
    if thesis["claims"]:
        print("  already extracted — no LLM call")
        claims = thesis["claims"]
    else:
        call("POST", f"/theses/{thesis['id']}/claims:generate", {})
        claims = poll_claims(thesis["id"])
    for c in claims:
        print(f"  [{c['ordinal']}] {c['text']}")
    done(t)

    t = stage("3. Approve claims")
    call("POST", f"/theses/{thesis['id']}/claims:approve",
         {"claim_ids": [c["id"] for c in claims]})
    done(t)

    t = stage("4. Analyze against SEC filings")
    started = call("POST", f"/theses/{thesis['id']}/analyze", {})
    if started.get("cached"):
        print(f"  \033[32mCACHE HIT\033[0m — reusing job {started['job_id']}, no LLM call")
    else:
        print(f"  cache miss — job {started['job_id']} queued")
    job = poll_job(started["job_id"])
    done(t)

    print(f"\n\033[1mVERDICTS\033[0m ({job['status']})")
    for row in job.get("results", []):
        ev = row.get("evidence") or {}
        status = ev.get("status", "insufficient_evidence")
        colour = {"supported": "32", "contradicted": "31"}.get(status, "33")
        print(f"\n  \033[{colour}m{status.upper()}\033[0m  {row['claim']['text']}")
        print(f"    {ev.get('explanation', '')}")
        if ev.get("quote"):
            print(f"    quote: \"{ev['quote'][:170]}\"")
        src = ev.get("source")
        if src:
            print(f"    source: {src['filing_type']} {src['period_end']}")


def _key(ticker, text):
    return hashlib.sha256(f"{ticker}|{text}".encode()).hexdigest()[:16]


def reuse_thesis(ticker, text):
    """Return the thesis created for this exact question before, if it survives."""
    if not SEEN.exists():
        return None
    thesis_id = json.loads(SEEN.read_text()).get(_key(ticker, text))
    if not thesis_id:
        return None
    try:
        return call("GET", f"/theses/{thesis_id}/")
    except SystemExit:
        return None  # database was reset since


def remember(ticker, text, thesis_id):
    seen = json.loads(SEEN.read_text()) if SEEN.exists() else {}
    seen[_key(ticker, text)] = thesis_id
    SEEN.write_text(json.dumps(seen, indent=2))


def poll_claims(thesis_id, timeout=600):
    deadline = time.time() + timeout
    while time.time() < deadline:
        thesis = call("GET", f"/theses/{thesis_id}/")
        if thesis["claims"]:
            return thesis["claims"]
        time.sleep(2)
    sys.exit("Claim extraction timed out.")


def poll_job(job_id, timeout=900):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        job = call("GET", f"/jobs/{job_id}/")
        if job["status"] != last:
            print(f"  status: {job['status']}")
            last = job["status"]
        if job["status"] in {"done", "error"}:
            return job
        time.sleep(3)
    sys.exit("Analysis timed out.")


if __name__ == "__main__":
    main()
